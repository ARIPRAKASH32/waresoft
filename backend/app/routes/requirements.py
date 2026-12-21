"""Client requirement intake REST API routes."""

from flask import Blueprint, g, request

from backend.app.services.requirement_service import (
    create_requirement,
    delete_requirement,
    list_requirements,
    resolve_requirement_or_404,
    update_requirement,
)
from backend.app.utils.decorators import require_permissions
from backend.app.utils.responses import err, ok
from backend.app.utils.validation import ValidationError, get_json_body, parse_pagination, require_fields

requirements_bp = Blueprint("requirements_api", __name__)


def _req_err(exc: ValidationError):
    code_map = {403: "FORBIDDEN", 404: "NOT_FOUND", 409: "CONFLICT", 422: "VALIDATION_ERROR"}
    return err(code_map.get(exc.status, "BAD_REQUEST"), exc.message, exc.status, exc.details)


@requirements_bp.get("/api/v1/requirements")
@require_permissions("requirements:read")
def api_list_requirements():
    page, per_page = parse_pagination()
    client_id_raw = request.args.get("client_id")
    client_id = int(client_id_raw) if client_id_raw and client_id_raw.isdigit() else None
    items, meta = list_requirements(
        g.current_user,
        search=request.args.get("q", ""),
        status=request.args.get("status", ""),
        priority=request.args.get("priority", ""),
        category=request.args.get("category", ""),
        client_id=client_id,
        page=page,
        per_page=per_page,
    )
    return ok({"requirements": items}, meta=meta)


@requirements_bp.post("/api/v1/requirements")
@require_permissions("requirements:write")
def api_create_requirement():
    try:
        data = get_json_body()
        require_fields(data, ["title", "overview"])
        req = create_requirement(data, g.current_user)
        return ok(
            {"requirement": req.to_dict()},
            message=f"Requirement {req.code} registered.",
            status=201,
        )
    except ValidationError as exc:
        return _req_err(exc)


@requirements_bp.get("/api/v1/requirements/<string:ident>")
@require_permissions("requirements:read")
def api_get_requirement(ident: str):
    try:
        req = resolve_requirement_or_404(ident, actor=g.current_user)
        return ok({"requirement": req.to_dict()})
    except ValidationError as exc:
        return _req_err(exc)


@requirements_bp.patch("/api/v1/requirements/<string:ident>")
@require_permissions("requirements:write")
def api_patch_requirement(ident: str):
    try:
        data = get_json_body()
        req = update_requirement(ident, data, g.current_user)
        return ok({"requirement": req.to_dict()}, message="Requirement updated.")
    except ValidationError as exc:
        return _req_err(exc)


@requirements_bp.delete("/api/v1/requirements/<string:ident>")
@require_permissions("requirements:delete")
def api_delete_requirement(ident: str):
    try:
        code = delete_requirement(ident, g.current_user)
        return ok({"deleted_code": code}, message=f"Requirement {code} deleted.")
    except ValidationError as exc:
        return _req_err(exc)
