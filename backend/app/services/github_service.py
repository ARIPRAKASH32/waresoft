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
from backend.app.utils.validation import ValidationError, clean_str, normalize_enum, paginate_query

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


PR_STATUSES = {"open", "merged", "closed"}


def get_repository_or_404(repo_id: int) -> Repository:
    repo = db.session.get(Repository, repo_id)
    if repo is None:
        raise ValidationError("Repository not found", status=404)
    return repo


def list_repositories(
    *,
    project_id: int | None = None,
    search: str = "",
    page: int = 1,
    per_page: int = 20,
) -> tuple[list[dict], dict]:
    query = Repository.query
    if project_id is not None:
        query = query.filter(Repository.project_id == project_id)
    if search:
        query = query.filter(Repository.owner_repo.ilike(f"%{search.strip()}%"))
    query = query.order_by(Repository.id.desc())
    return paginate_query(query, page, per_page, lambda r: r.to_dict())


def sync_repository(repo_id: int, actor: User) -> dict:
    repo = get_repository_or_404(repo_id)
    repo.sync_status = "active"
    repo.last_synced_at = utcnow()
    record_audit_log("repository.synced", "repository", repo.id, actor_id=actor.id)
    db.session.commit()
    return {
        "repository": repo.to_dict(),
        "open_pull_requests": PullRequest.query.filter_by(repository_id=repo.id, status="open").count(),
        "total_commits": Commit.query.filter_by(repository_id=repo.id).count(),
    }


def list_pull_requests(
    repo_id: int,
    *,
    status: str = "",
    task_id: int | None = None,
    page: int = 1,
    per_page: int = 20,
) -> tuple[list[dict], dict]:
    get_repository_or_404(repo_id)
    query = PullRequest.query.filter_by(repository_id=repo_id)
    if status:
        query = query.filter(PullRequest.status == status.strip().lower())
    if task_id is not None:
        query = query.filter(PullRequest.task_id == task_id)
    query = query.order_by(PullRequest.pr_number.desc())
    return paginate_query(query, page, per_page, lambda p: p.to_dict())


def create_or_update_pull_request(repo_id: int, data: dict, actor: User) -> PullRequest:
    repo = get_repository_or_404(repo_id)
    pr_number = int(data.get("pr_number") or 0)
    if pr_number <= 0:
        raise ValidationError("Positive pr_number is required", status=422)

    title = clean_str(data.get("title"), 220)
    branch_name = clean_str(data.get("branch_name"), 160)
    if not title or not branch_name:
        raise ValidationError("title and branch_name are required", status=422)

    task_id = data.get("task_id")
    if task_id is not None:
        task = db.session.get(Task, int(task_id))
        if task is None or task.project_id != repo.project_id:
            raise ValidationError("task_id must belong to the repository's project", status=422)
        task_id = task.id
    else:
        task_id = _extract_linked_task_id(repo.project_id, branch_name, title)

    status = normalize_enum(data.get("status"), PR_STATUSES, "status", default="open")
    pr = PullRequest.query.filter_by(repository_id=repo.id, pr_number=pr_number).first()
    if pr is not None:
        raise ValidationError(f"Pull request #{pr_number} already exists on {repo.owner_repo}", status=409)

    pr = PullRequest(
        repository_id=repo.id,
        task_id=task_id,
        pr_number=pr_number,
        title=title,
        branch_name=branch_name,
        author_handle=clean_str(data.get("author_handle"), 80) or actor.email.split("@")[0],
        additions=max(0, int(data.get("additions", 0))),
        deletions=max(0, int(data.get("deletions", 0))),
        status=status,
        merged_at=utcnow() if status == "merged" else None,
    )
    db.session.add(pr)
    db.session.flush()
    record_audit_log("pull_request.recorded", "pull_request", pr.id, actor_id=actor.id)
    db.session.commit()
    return pr


def update_pull_request_status(pr_id: int, data: dict, actor: User) -> PullRequest:
    pr = db.session.get(PullRequest, pr_id)
    if pr is None:
        raise ValidationError("Pull request not found", status=404)
    if "status" in data:
        pr.status = normalize_enum(data.get("status"), PR_STATUSES, "status", default=pr.status)
        if pr.status == "merged" and pr.merged_at is None:
            pr.merged_at = utcnow()
    if "title" in data:
        title = clean_str(data.get("title"), 220)
        if not title:
            raise ValidationError("title cannot be blank", status=422)
        pr.title = title
    record_audit_log("pull_request.updated", "pull_request", pr.id, actor_id=actor.id, details={"status": pr.status})
    db.session.commit()
    return pr


def list_commits(repo_id: int, *, author: str = "", page: int = 1, per_page: int = 20) -> tuple[list[dict], dict]:
    get_repository_or_404(repo_id)
    query = Commit.query.filter_by(repository_id=repo_id)
    if author:
        query = query.filter(Commit.author_name.ilike(f"%{author.strip()}%"))
    query = query.order_by(Commit.id.desc())
    return paginate_query(query, page, per_page, lambda c: c.to_dict())


def record_commit(repo_id: int, data: dict, actor: User) -> Commit:
    repo = get_repository_or_404(repo_id)
    sha = clean_str(data.get("sha"), 64)
    message = clean_str(data.get("message"), 255)
    if not sha or not message:
        raise ValidationError("sha and message are required", status=422)
    if Commit.query.filter_by(sha=sha).first() is not None:
        raise ValidationError(f"Commit '{sha}' already recorded", status=409)

    pr_id = data.get("pull_request_id")
    if pr_id is not None:
        pr = PullRequest.query.filter_by(id=int(pr_id), repository_id=repo.id).first()
        if pr is None:
            raise ValidationError("pull_request_id does not belong to this repository", status=422)
        pr_id = pr.id

    commit = Commit(
        repository_id=repo.id,
        pull_request_id=pr_id,
        sha=sha,
        author_name=clean_str(data.get("author_name"), 120) or actor.full_name,
        message=message,
    )
    db.session.add(commit)
    db.session.flush()
    record_audit_log("commit.recorded", "commit", commit.id, actor_id=actor.id, details={"sha": sha})
    db.session.commit()
    return commit
