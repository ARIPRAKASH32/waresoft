"""Project portfolio and project membership REST API routes."""

from flask import Blueprint, g, request

from backend.app.services.project_service import (
    add_project_member,
    create_project,
    list_projects,
    remove_project_member,
    resolve_project_or_404,
    update_project,
)
from backend.app.utils.decorators import require_permissions
from backend.app.utils.responses import err, ok
from backend.app.utils.validation import ValidationError, get_json_body, parse_pagination, require_fields

projects_bp = Blueprint("projects_api", __name__)


def _proj_err(exc: ValidationError):
    code_map = {403: "FORBIDDEN", 404: "NOT_FOUND", 409: "CONFLICT", 422: "VALIDATION_ERROR"}
    return err(code_map.get(exc.status, "BAD_REQUEST"), exc.message, exc.status, exc.details)


@projects_bp.get("/api/v1/projects")
@require_permissions("projects:read")
def api_list_projects():
    page, per_page = parse_pagination()
    cid_raw = request.args.get("client_id")
    client_id = int(cid_raw) if cid_raw and cid_raw.isdigit() else None
    items, meta = list_projects(
        g.current_user,
        search=request.args.get("q", ""),
        status=request.args.get("status", ""),
        domain=request.args.get("domain", ""),
        client_id=client_id,
        page=page,
        per_page=per_page,
    )
    return ok({"projects": items}, meta=meta)


@projects_bp.post("/api/v1/projects")
@require_permissions("projects:manage")
def api_create_project():
    try:
        data = get_json_body()
        require_fields(data, ["name", "client_id"])
        project = create_project(data, g.current_user)
        return ok({"project": project.to_dict()}, message=f"Project {project.code} created.", status=201)
    except ValidationError as exc:
        return _proj_err(exc)


@projects_bp.get("/api/v1/projects/<string:ident>")
@require_permissions("projects:read")
def api_get_project(ident: str):
    try:
        project = resolve_project_or_404(ident, actor=g.current_user)
        payload = project.to_dict()
        payload["members"] = [m.to_dict() for m in project.members]
        return ok({"project": payload})
    except ValidationError as exc:
        return _proj_err(exc)


@projects_bp.patch("/api/v1/projects/<string:ident>")
@require_permissions("projects:write")
def api_patch_project(ident: str):
    try:
        data = get_json_body()
        project = update_project(ident, data, g.current_user)
        return ok({"project": project.to_dict()}, message="Project updated.")
    except ValidationError as exc:
        return _proj_err(exc)


@projects_bp.get("/api/v1/projects/<string:ident>/members")
@require_permissions("projects:read")
def api_list_project_members(ident: str):
    try:
        project = resolve_project_or_404(ident, actor=g.current_user)
        members = [m.to_dict() for m in project.members]
        return ok({"members": members}, meta={"total": len(members)})
    except ValidationError as exc:
        return _proj_err(exc)


@projects_bp.post("/api/v1/projects/<string:ident>/members")
@require_permissions("projects:manage")
def api_add_project_member(ident: str):
    try:
        data = get_json_body()
        require_fields(data, ["user_id"])
        member = add_project_member(ident, data, g.current_user)
        return ok({"member": member.to_dict()}, message="Member added to project.", status=201)
    except ValidationError as exc:
        return _proj_err(exc)


@projects_bp.delete("/api/v1/projects/<string:ident>/members/<int:user_id>")
@require_permissions("projects:manage")
def api_remove_project_member(ident: str, user_id: int):
    try:
        remove_project_member(ident, user_id, g.current_user)
        return ok({"removed_user_id": user_id}, message="Member removed from project.")
    except ValidationError as exc:
        return _proj_err(exc)
