"""RBAC role and permission administration routes."""

from flask import Blueprint, g

from backend.app.services.rbac_service import (
    create_role,
    list_permissions,
    list_roles,
    update_role_permissions,
)
from backend.app.utils.decorators import require_permissions
from backend.app.utils.responses import err, ok
from backend.app.utils.validation import ValidationError, get_json_body, require_fields

rbac_bp = Blueprint("rbac_api", __name__)


@rbac_bp.get("/api/v1/roles")
@require_permissions("rbac:read")
def api_list_roles():
    roles = list_roles()
    return ok({"roles": roles}, meta={"total": len(roles)})


@rbac_bp.post("/api/v1/roles")
@require_permissions("rbac:manage")
def api_create_role():
    try:
        data = get_json_body()
        require_fields(data, ["name"])
        role = create_role(data, actor_id=g.current_user.id)
        return ok({"role": role.to_dict()}, message="Role created.", status=201)
    except ValidationError as exc:
        code = "CONFLICT" if exc.status == 409 else "VALIDATION_ERROR"
        return err(code, exc.message, exc.status, exc.details)


@rbac_bp.get("/api/v1/permissions")
@require_permissions("rbac:read")
def api_list_permissions():
    permissions = list_permissions()
    return ok({"permissions": permissions}, meta={"total": len(permissions)})


@rbac_bp.put("/api/v1/roles/<int:role_id>/permissions")
@require_permissions("rbac:manage")
def api_update_role_permissions(role_id: int):
    try:
        data = get_json_body()
        if "permissions" not in data:
            raise ValidationError("Missing required field 'permissions'", status=422)
        role = update_role_permissions(role_id, data["permissions"], actor_id=g.current_user.id)
        return ok({"role": role.to_dict()}, message="Role permissions updated.")
    except ValidationError as exc:
        code = "NOT_FOUND" if exc.status == 404 else "VALIDATION_ERROR"
        return err(code, exc.message, exc.status, exc.details)
