"""Authentication and RBAC authorization decorators for Flask endpoints."""

from functools import wraps

from flask import g

from backend.app.routes.auth import resolve_authenticated_user
from backend.app.services.rbac_service import user_has_permissions
from backend.app.utils.responses import err
from backend.app.utils.security import record_audit_log


def require_auth(fn):
    """Require an active authenticated user via Bearer JWT or Flask session."""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = resolve_authenticated_user()
        if user is None:
            return err("UNAUTHORIZED", "Authentication required", 401)
        g.current_user = user
        return fn(*args, **kwargs)

    return wrapper


def require_permissions(*permissions: str, require_all: bool = True):
    """Enforce backend-side RBAC permission checks on a route handler."""

    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = resolve_authenticated_user()
            if user is None:
                return err("UNAUTHORIZED", "Authentication required", 401)
            g.current_user = user
            if not user_has_permissions(user, permissions, require_all=require_all):
                record_audit_log(
                    "rbac.access_denied",
                    "endpoint",
                    details={
                        "required": list(permissions),
                        "user_roles": user.role_names,
                    },
                    actor_id=user.id,
                    commit=True,
                )
                return err(
                    "FORBIDDEN",
                    "Insufficient role permissions for this operation",
                    403,
                    details={"required_permissions": list(permissions)},
                )
            return fn(*args, **kwargs)

        return wrapper

    return decorator


def require_roles(*roles: str):
    """Require that the authenticated user holds at least one listed role (or admin)."""

    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = resolve_authenticated_user()
            if user is None:
                return err("UNAUTHORIZED", "Authentication required", 401)
            g.current_user = user
            user_roles = set(user.role_names)
            if "admin" not in user_roles and not (user_roles & set(roles)):
                return err(
                    "FORBIDDEN",
                    "Role access restricted",
                    403,
                    details={"allowed_roles": list(roles)},
                )
            return fn(*args, **kwargs)

        return wrapper

    return decorator
