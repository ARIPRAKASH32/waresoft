"""User and employee management REST API routes."""

from flask import Blueprint, g, request

from backend.app.services.auth_service import sync_session_user
from backend.app.services.rbac_service import user_has_permissions
from backend.app.services.user_service import (
    assign_role_to_user,
    create_user_admin,
    deactivate_user,
    get_user_or_404,
    list_users,
    revoke_role_from_user,
    update_user_profile,
)
from backend.app.utils.decorators import require_auth, require_permissions
from backend.app.utils.responses import err, ok
from backend.app.utils.validation import ValidationError, get_json_body, parse_pagination, require_fields

users_bp = Blueprint("users_api", __name__)


def _handle_val_err(exc: ValidationError):
    code_map = {
        400: "BAD_REQUEST",
        401: "UNAUTHORIZED",
        403: "FORBIDDEN",
        404: "NOT_FOUND",
        409: "CONFLICT",
        422: "VALIDATION_ERROR",
    }
    return err(code_map.get(exc.status, "ERROR"), exc.message, exc.status, exc.details)


@users_bp.get("/api/v1/users")
@require_permissions("users:read")
def api_list_users():
    page, per_page = parse_pagination()
    search = request.args.get("q", "")
    role_name = request.args.get("role", "")
    active_raw = request.args.get("is_active")
    is_active = None
    if active_raw is not None:
        if active_raw.lower() in {"true", "1", "yes"}:
            is_active = True
        elif active_raw.lower() in {"false", "0", "no"}:
            is_active = False
    items, meta = list_users(
        search=search,
        role_name=role_name,
        is_active=is_active,
        page=page,
        per_page=per_page,
    )
    return ok({"users": items}, meta=meta)


@users_bp.post("/api/v1/users")
@require_permissions("users:manage")
def api_create_user():
    try:
        data = get_json_body()
        require_fields(data, ["email", "password"])
        user = create_user_admin(data, actor_id=g.current_user.id)
        return ok({"user": user.to_dict()}, message="User created.", status=201)
    except ValidationError as exc:
        return _handle_val_err(exc)


@users_bp.get("/api/v1/users/<int:user_id>")
@require_auth
def api_get_user(user_id: int):
    if g.current_user.id != user_id and not user_has_permissions(g.current_user, ("users:read",)):
        return err("FORBIDDEN", "Insufficient permissions to view user profile", 403)
    try:
        user = get_user_or_404(user_id)
        return ok({"user": user.to_dict()})
    except ValidationError as exc:
        return _handle_val_err(exc)


@users_bp.patch("/api/v1/users/me")
@require_auth
def api_update_self():
    try:
        from flask import session

        data = get_json_body()
        user = update_user_profile(g.current_user, data, actor_id=g.current_user.id, allow_privileged=False)
        if session.get("user_id") == user.id:
            sync_session_user(user)
        return ok({"user": user.to_dict()}, message="Profile updated.")
    except ValidationError as exc:
        return _handle_val_err(exc)


@users_bp.patch("/api/v1/users/<int:user_id>")
@require_permissions("users:manage")
def api_update_user(user_id: int):
    try:
        user = get_user_or_404(user_id)
        data = get_json_body()
        updated = update_user_profile(user, data, actor_id=g.current_user.id, allow_privileged=True)
        return ok({"user": updated.to_dict()}, message="User updated.")
    except ValidationError as exc:
        return _handle_val_err(exc)


@users_bp.delete("/api/v1/users/<int:user_id>")
@require_permissions("users:manage")
def api_delete_user(user_id: int):
    try:
        user = deactivate_user(user_id, actor_id=g.current_user.id)
        return ok({"user": user.to_dict()}, message="User deactivated.")
    except ValidationError as exc:
        return _handle_val_err(exc)


@users_bp.post("/api/v1/users/<int:user_id>/roles")
@require_permissions("users:manage")
def api_assign_user_role(user_id: int):
    try:
        data = get_json_body()
        require_fields(data, ["role"])
        user = assign_role_to_user(user_id, data["role"], actor_id=g.current_user.id)
        return ok({"user": user.to_dict()}, message="Role assigned.")
    except ValidationError as exc:
        return _handle_val_err(exc)


@users_bp.delete("/api/v1/users/<int:user_id>/roles/<string:role_name>")
@require_permissions("users:manage")
def api_revoke_user_role(user_id: int, role_name: str):
    try:
        user = revoke_role_from_user(user_id, role_name, actor_id=g.current_user.id)
        return ok({"user": user.to_dict()}, message="Role revoked.")
    except ValidationError as exc:
        return _handle_val_err(exc)
