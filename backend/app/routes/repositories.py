"""Repository, pull request, and commit tracking REST API routes."""

from flask import Blueprint, g, request

from backend.app.services.github_service import (
    connect_repository,
    create_or_update_pull_request,
    get_repository_or_404,
    list_commits,
    list_pull_requests,
    list_repositories,
    record_commit,
    sync_repository,
    update_pull_request_status,
)
from backend.app.utils.decorators import require_permissions
from backend.app.utils.responses import err, ok
from backend.app.utils.validation import ValidationError, get_json_body, parse_pagination, require_fields

repositories_bp = Blueprint("repositories_api", __name__)


def _repo_err(exc: ValidationError):
    code_map = {403: "FORBIDDEN", 404: "NOT_FOUND", 409: "CONFLICT", 422: "VALIDATION_ERROR"}
    return err(code_map.get(exc.status, "BAD_REQUEST"), exc.message, exc.status, exc.details)


@repositories_bp.get("/api/v1/repositories")
@require_permissions("repositories:read")
def api_list_repositories():
    page, per_page = parse_pagination()
    pid_raw = request.args.get("project_id")
    items, meta = list_repositories(
        project_id=int(pid_raw) if pid_raw and pid_raw.isdigit() else None,
        search=request.args.get("q", ""),
        page=page,
        per_page=per_page,
    )
    return ok({"repositories": items}, meta=meta)


@repositories_bp.post("/api/v1/repositories")
@require_permissions("repositories:write")
def api_create_repository():
    try:
        data = get_json_body()
        require_fields(data, ["project_id", "owner_repo"])
        repo = connect_repository(data, g.current_user)
        return ok({"repository": repo.to_dict()}, message="Repository created.", status=201)
    except ValidationError as exc:
        return _repo_err(exc)


@repositories_bp.get("/api/v1/repositories/<int:repo_id>")
@require_permissions("repositories:read")
def api_get_repository(repo_id: int):
    try:
        repo = get_repository_or_404(repo_id)
        return ok({"repository": repo.to_dict()})
    except ValidationError as exc:
        return _repo_err(exc)


@repositories_bp.post("/api/v1/repositories/<int:repo_id>/sync")
@require_permissions("repositories:write")
def api_sync_repository(repo_id: int):
    try:
        summary = sync_repository(repo_id, g.current_user)
        return ok(summary, message="Repository synced.")
    except ValidationError as exc:
        return _repo_err(exc)


@repositories_bp.get("/api/v1/repositories/<int:repo_id>/pull-requests")
@require_permissions("repositories:read")
def api_list_pull_requests(repo_id: int):
    try:
        page, per_page = parse_pagination()
        tid_raw = request.args.get("task_id")
        items, meta = list_pull_requests(
            repo_id,
            status=request.args.get("status", ""),
            task_id=int(tid_raw) if tid_raw and tid_raw.isdigit() else None,
            page=page,
            per_page=per_page,
        )
        return ok({"pull_requests": items}, meta=meta)
    except ValidationError as exc:
        return _repo_err(exc)


@repositories_bp.post("/api/v1/repositories/<int:repo_id>/pull-requests")
@require_permissions("repositories:write")
def api_create_pull_request(repo_id: int):
    try:
        data = get_json_body()
        require_fields(data, ["pr_number", "title", "branch_name"])
        pr = create_or_update_pull_request(repo_id, data, g.current_user)
        return ok({"pull_request": pr.to_dict()}, message=f"PR #{pr.pr_number} recorded.", status=201)
    except ValidationError as exc:
        return _repo_err(exc)


@repositories_bp.patch("/api/v1/pull-requests/<int:pr_id>")
@require_permissions("repositories:write")
def api_patch_pull_request(pr_id: int):
    try:
        data = get_json_body()
        pr = update_pull_request_status(pr_id, data, g.current_user)
        return ok({"pull_request": pr.to_dict()}, message="Pull request updated.")
    except ValidationError as exc:
        return _repo_err(exc)


@repositories_bp.get("/api/v1/repositories/<int:repo_id>/commits")
@require_permissions("repositories:read")
def api_list_commits(repo_id: int):
    try:
        page, per_page = parse_pagination()
        items, meta = list_commits(
            repo_id,
            author=request.args.get("author", ""),
            page=page,
            per_page=per_page,
        )
        return ok({"commits": items}, meta=meta)
    except ValidationError as exc:
        return _repo_err(exc)


@repositories_bp.post("/api/v1/repositories/<int:repo_id>/commits")
@require_permissions("repositories:write")
def api_create_commit(repo_id: int):
    try:
        data = get_json_body()
        require_fields(data, ["sha", "message"])
        commit = record_commit(repo_id, data, g.current_user)
        return ok({"commit": commit.to_dict()}, message="Commit recorded.", status=201)
    except ValidationError as exc:
        return _repo_err(exc)
