"""GitHub HMAC-SHA256 webhook verification, integration status, and event ingestion."""

import hashlib
import hmac
import re

from flask import current_app

from backend.app.extensions import db
from backend.app.models.auth import User
from backend.app.models.base import utcnow
from backend.app.models.delivery import Project, Task
from backend.app.models.engineering import Commit, PullRequest, Repository
from backend.app.services.project_service import resolve_project_or_404
from backend.app.utils.security import record_audit_log
from backend.app.utils.validation import ValidationError, clean_str

TASK_CODE_PATTERN = re.compile(r"\b(T-\d+)\b", re.IGNORECASE)


def get_github_integration_status() -> dict:
    """Return redacted GitHub integration readiness without ever exposing tokens or secrets."""
    token_set = bool(current_app.config.get("GITHUB_TOKEN"))
    webhook_set = bool(current_app.config.get("GITHUB_WEBHOOK_SECRET"))
    return {
        "provider": "github",
        "api_token_configured": token_set,
        "webhook_secret_configured": webhook_set,
        "linked_repositories": Repository.query.count(),
    }


def connect_repository(data: dict, actor: User) -> Repository:
    """Register or connect a GitHub repository to a delivery project."""
    project_id = data.get("project_id")
    if project_id is None:
        raise ValidationError("project_id is required", status=422)
    proj = resolve_project_or_404(int(project_id), actor=None)

    owner_repo = clean_str(data.get("owner_repo"), 180)
    if not owner_repo or "/" not in owner_repo:
        raise ValidationError("owner_repo must be formatted 'owner/repository'", status=422)

    if Repository.query.filter(Repository.owner_repo.ilike(owner_repo)).first() is not None:
        raise ValidationError(f"Repository '{owner_repo}' is already registered", status=409)

    secret_hash = None
    if data.get("webhook_secret"):
        secret_hash = hashlib.sha256(str(data["webhook_secret"]).encode("utf-8")).hexdigest()

    repo = Repository(
        project_id=proj.id,
        provider=clean_str(data.get("provider"), 32) or "github",
        owner_repo=owner_repo,
        default_branch=clean_str(data.get("default_branch"), 80) or "main",
        webhook_secret_hash=secret_hash,
        sync_status="active",
        last_synced_at=utcnow(),
    )
    db.session.add(repo)
    db.session.flush()
    record_audit_log(
        "github.repository_connected",
        "repository",
        repo.id,
        actor_id=actor.id,
        details={"owner_repo": owner_repo, "project_id": proj.id},
    )
    db.session.commit()
    return repo


def verify_github_signature(raw_body: bytes, signature_header: str) -> bool:
    """Constant-time verification of GitHub's X-Hub-Signature-256 HMAC header."""
    secret = current_app.config.get("GITHUB_WEBHOOK_SECRET") or ""
    if not secret or not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header.strip())


def _extract_linked_task_id(project_id: int, *texts: str) -> int | None:
    for text in texts:
        if not text:
            continue
        match = TASK_CODE_PATTERN.search(text)
        if match:
            task = Task.query.filter(Task.project_id == project_id, Task.code.ilike(match.group(1))).first()
            if task is not None:
                return task.id
    return None


def process_github_webhook(event_type: str, payload: dict, raw_body: bytes, signature_header: str) -> dict:
    """Verify HMAC signature and ingest GitHub ping, pull_request, or push webhook events."""
    if not verify_github_signature(raw_body, signature_header):
        raise ValidationError("Invalid or missing GitHub webhook HMAC signature", status=401)

    if event_type == "ping":
        return {"event": "ping", "pong": True, "zen": payload.get("zen", "ok")}

    repo_name = clean_str((payload.get("repository") or {}).get("full_name"), 180)
    if not repo_name:
        raise ValidationError("Webhook payload missing repository.full_name", status=422)

    repo = Repository.query.filter(Repository.owner_repo.ilike(repo_name)).first()
    if repo is None:
        raise ValidationError(f"Unregistered repository '{repo_name}'", status=404)

    summary: dict = {"event": event_type, "repository": repo.owner_repo}
    if event_type == "pull_request":
        pr_data = payload.get("pull_request") or {}
        pr_number = int(pr_data.get("number") or payload.get("number") or 0)
        if pr_number <= 0:
            raise ValidationError("Webhook pull_request payload missing PR number", status=422)

        branch = clean_str(((pr_data.get("head") or {}).get("ref")) or "unknown", 160)
        title = clean_str(pr_data.get("title") or f"PR #{pr_number}", 220)
        author = clean_str(((pr_data.get("user") or {}).get("login")) or "github-bot", 80)
        is_merged = bool(pr_data.get("merged")) or (payload.get("action") == "closed" and pr_data.get("merged_at"))
        state = "merged" if is_merged else clean_str(pr_data.get("state") or "open", 24).lower()

        pr = PullRequest.query.filter_by(repository_id=repo.id, pr_number=pr_number).first()
        task_id = _extract_linked_task_id(repo.project_id, branch, title)
        if pr is None:
            pr = PullRequest(
                repository_id=repo.id,
                task_id=task_id,
                pr_number=pr_number,
                title=title,
                branch_name=branch,
                author_handle=author,
                additions=int(pr_data.get("additions") or 0),
                deletions=int(pr_data.get("deletions") or 0),
                status=state,
                merged_at=utcnow() if is_merged else None,
            )
            db.session.add(pr)
        else:
            pr.title = title
            pr.status = state
            if task_id is not None:
                pr.task_id = task_id
            if is_merged and pr.merged_at is None:
                pr.merged_at = utcnow()
        summary["pr_number"] = pr_number
        summary["status"] = state
        summary["linked_task_id"] = pr.task_id

    elif event_type == "push":
        commits_added = 0
        for c_data in payload.get("commits") or []:
            sha = clean_str(c_data.get("id") or c_data.get("sha"), 64)
            if not sha or Commit.query.filter_by(sha=sha).first() is not None:
                continue
            author_name = clean_str(((c_data.get("author") or {}).get("name")) or "developer", 120)
            msg = clean_str(c_data.get("message") or "", 255)
            db.session.add(
                Commit(
                    repository_id=repo.id,
                    sha=sha,
                    author_name=author_name,
                    message=msg,
                )
            )
            commits_added += 1
        summary["commits_ingested"] = commits_added

    repo.last_synced_at = utcnow()
    record_audit_log("github.webhook_processed", "repository", repo.id, details=summary)
    db.session.commit()
    return summary
