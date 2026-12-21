"""GitHub integration status, repository onboarding, and signed webhook routes."""

from flask import Blueprint, g, request

from backend.app.services.github_service import (
    connect_repository,
    get_github_integration_status,
    process_github_webhook,
)
from backend.app.utils.decorators import require_permissions
from backend.app.utils.responses import err, ok
from backend.app.utils.validation import ValidationError, get_json_body, require_fields

github_bp = Blueprint("github_api", __name__)


def _gh_err(exc: ValidationError):
    code_map = {401: "UNAUTHORIZED", 403: "FORBIDDEN", 404: "NOT_FOUND", 409: "CONFLICT", 422: "VALIDATION_ERROR"}
    return err(code_map.get(exc.status, "BAD_REQUEST"), exc.message, exc.status, exc.details)


@github_bp.get("/api/v1/github/status")
@require_permissions("github:read")
def api_github_status():
    return ok({"integration": get_github_integration_status()})


@github_bp.post("/api/v1/github/connect")
@require_permissions("github:manage")
def api_github_connect():
    try:
        data = get_json_body()
        require_fields(data, ["project_id", "owner_repo"])
        repo = connect_repository(data, g.current_user)
        return ok({"repository": repo.to_dict()}, message=f"Repository {repo.owner_repo} connected.", status=201)
    except ValidationError as exc:
        return _gh_err(exc)


@github_bp.post("/api/v1/github/webhook")
def api_github_webhook():
    try:
        raw_body = request.get_data(cache=True)
        payload = request.get_json(silent=True) or {}
        event_type = request.headers.get("X-GitHub-Event", "ping")
        sig = request.headers.get("X-Hub-Signature-256", "")
        result = process_github_webhook(event_type, payload, raw_body, sig)
        return ok(result, message="Webhook processed.")
    except ValidationError as exc:
        return _gh_err(exc)
