"""Release versions and deployment pipeline REST API routes."""

from flask import Blueprint, g, request

from backend.app.services.deployment_service import (
    create_release,
    list_deployments,
    list_releases,
    resolve_deployment_or_404,
    trigger_deployment,
    update_deployment,
)
from backend.app.utils.decorators import require_permissions
from backend.app.utils.responses import err, ok
from backend.app.utils.validation import ValidationError, get_json_body, parse_pagination, require_fields

deployments_bp = Blueprint("deployments_api", __name__)


def _dep_err(exc: ValidationError):
    code_map = {403: "FORBIDDEN", 404: "NOT_FOUND", 409: "CONFLICT", 422: "VALIDATION_ERROR"}
    return err(code_map.get(exc.status, "BAD_REQUEST"), exc.message, exc.status, exc.details)


@deployments_bp.get("/api/v1/releases")
@require_permissions("deployments:read")
def api_list_releases():
    page, per_page = parse_pagination()
    pid_raw = request.args.get("project_id")
    items, meta = list_releases(
        project_id=int(pid_raw) if pid_raw and pid_raw.isdigit() else None,
        status=request.args.get("status", ""),
        page=page,
        per_page=per_page,
    )
    return ok({"releases": items}, meta=meta)


@deployments_bp.post("/api/v1/releases")
@require_permissions("deployments:manage")
def api_create_release():
    try:
        data = get_json_body()
        require_fields(data, ["project_id", "version_tag", "commit_sha"])
        rel = create_release(data, g.current_user)
        return ok({"release": rel.to_dict()}, message=f"Release {rel.version_tag} registered.", status=201)
    except ValidationError as exc:
        return _dep_err(exc)


@deployments_bp.get("/api/v1/deployments")
@require_permissions("deployments:read")
def api_list_deployments():
    page, per_page = parse_pagination()
    pid_raw = request.args.get("project_id")
    items, meta = list_deployments(
        project_id=int(pid_raw) if pid_raw and pid_raw.isdigit() else None,
        environment=request.args.get("environment", ""),
        status=request.args.get("status", ""),
        page=page,
        per_page=per_page,
    )
    return ok({"deployments": items}, meta=meta)


@deployments_bp.post("/api/v1/deployments")
@require_permissions("deployments:trigger")
def api_trigger_deployment():
    try:
        data = get_json_body()
        require_fields(data, ["project_id"])
        dep = trigger_deployment(data, g.current_user)
        return ok(
            {"deployment": dep.to_dict()},
            deployment_id=dep.deploy_code,
            environment=dep.environment,
            status=201,
            message=f"Build triggered for {dep.environment} from commit {dep.commit_sha}.",
        )
    except ValidationError as exc:
        return _dep_err(exc)


@deployments_bp.get("/api/v1/deployments/<string:ident>")
@require_permissions("deployments:read")
def api_get_deployment(ident: str):
    try:
        dep = resolve_deployment_or_404(ident)
        return ok({"deployment": dep.to_dict()})
    except ValidationError as exc:
        return _dep_err(exc)


@deployments_bp.patch("/api/v1/deployments/<string:ident>")
@require_permissions("deployments:manage")
def api_patch_deployment(ident: str):
    try:
        data = get_json_body()
        dep = update_deployment(ident, data, g.current_user)
        return ok({"deployment": dep.to_dict()}, message="Deployment updated.")
    except ValidationError as exc:
        return _dep_err(exc)


@deployments_bp.post("/api/v1/deployments/<string:ident>/rollback")
@require_permissions("deployments:manage")
def api_rollback_deployment(ident: str):
    try:
        dep = update_deployment(ident, {}, g.current_user, force_rollback=True)
        return ok({"deployment": dep.to_dict()}, message=f"Deployment {dep.deploy_code} rolled back.")
    except ValidationError as exc:
        return _dep_err(exc)
