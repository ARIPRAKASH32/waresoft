"""Authentication REST API routes and compatibility adapters."""

from flask import Blueprint, current_app, g, request, session

from backend.app.extensions import limiter
from backend.app.models.auth import User
from backend.app.services.auth_service import (
    authenticate_user,
    clear_user_session,
    complete_password_reset,
    initiate_password_reset,
    register_user,
)
from backend.app.utils.responses import err, ok
from backend.app.utils.security import decode_access_token, get_or_create_csrf_token
from backend.app.utils.validation import ValidationError, get_json_body, require_fields

auth_bp = Blueprint("auth_api", __name__)


def resolve_authenticated_user() -> User | None:
    """Extract currently authenticated User from Bearer JWT or Flask session."""
    cached = getattr(request, "_authenticated_user", None)
    if cached is not None:
        return cached

    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()
        claims = decode_access_token(token)
        if claims and claims.get("sub"):
            user = User.query.filter_by(id=int(claims["sub"]), is_active=True).first()
            if user:
                request._authenticated_user = user
                g.current_user = user
                return user

    uid = session.get("user_id")
    if uid:
        user = User.query.filter_by(id=int(uid), is_active=True).first()
        if user:
            request._authenticated_user = user
            g.current_user = user
            return user
    return None


@auth_bp.post("/api/v1/auth/register")
@limiter.limit("10 per minute")
def api_register():
    try:
        data = get_json_body()
        require_fields(data, ["email", "password"])
        user, token = register_user(data)
        return ok({"user": user.to_dict(), "token": token}, message="Account registered.", status=201)
    except ValidationError as exc:
        return err("VALIDATION_ERROR" if exc.status != 409 else "CONFLICT", exc.message, exc.status, exc.details)


@auth_bp.post("/api/v1/auth/login")
@limiter.limit("20 per minute")
def api_v1_login():
    try:
        data = get_json_body()
        require_fields(data, ["email", "password"])
        user, token = authenticate_user(data["email"], data["password"])
        return ok(
            {"user": user.to_dict(), "token": token},
            message="Authentication successful.",
            redirect="/projects",
            status=200,
        )
    except ValidationError as exc:
        code = "UNAUTHORIZED" if exc.status == 401 else "FORBIDDEN" if exc.status == 403 else "BAD_REQUEST"
        return err(code, exc.message, exc.status, exc.details)


@auth_bp.post("/api/auth/login")
@limiter.limit("20 per minute")
def api_legacy_login():
    try:
        data = get_json_body()
        email = (data.get("email") or "").strip()
        password = data.get("password")
        if password is not None or not current_app.config.get("ALLOW_LEGACY_DEMO_LOGIN", False):
            require_fields(data, ["email", "password"])
            user, token = authenticate_user(data["email"], data["password"])
            return ok(
                {"user": user.to_dict(), "token": token},
                message="Authentication successful.",
                redirect="/projects",
                status=200,
            )
        if not email:
            return err("BAD_REQUEST", "Invalid credentials provided", 400)
        session["user"] = {
            "name": email.split("@")[0].capitalize(),
            "email": email,
            "role": "Engineering Lead",
            "avatar": email[0:2].upper(),
            "active_project": "WareSoft Core",
        }
        return ok({"email": email}, redirect="/projects", status=200)
    except ValidationError as exc:
        code = "UNAUTHORIZED" if exc.status == 401 else "FORBIDDEN" if exc.status == 403 else "BAD_REQUEST"
        return err(code, exc.message, exc.status, exc.details)


@auth_bp.get("/api/v1/auth/csrf-token")
def api_csrf_token():
    return ok({"csrf_token": get_or_create_csrf_token()})


@auth_bp.post("/api/v1/auth/logout")
@auth_bp.post("/api/auth/logout")
def api_logout():
    user = resolve_authenticated_user()
    clear_user_session(user.id if user else None)
    return ok({"logged_out": True}, redirect="/login", status=200)


@auth_bp.get("/api/v1/auth/me")
def api_me():
    user = resolve_authenticated_user()
    if user is None:
        return err("UNAUTHORIZED", "Authentication required", 401)
    return ok({"user": user.to_dict(), "permissions": sorted(user.permission_codes)})


@auth_bp.post("/api/v1/auth/forgot-password")
@limiter.limit("10 per minute")
def api_forgot_password():
    try:
        data = get_json_body()
        require_fields(data, ["email"])
        token = initiate_password_reset(data["email"])
        payload = {"accepted": True}
        if current_app.config.get("TESTING") and token:
            payload["reset_token"] = token
        return ok(payload, message="If that email exists, reset instructions have been sent.")
    except ValidationError as exc:
        return err("VALIDATION_ERROR", exc.message, exc.status, exc.details)


@auth_bp.post("/api/v1/auth/reset-password")
@limiter.limit("10 per minute")
def api_reset_password():
    try:
        data = get_json_body()
        require_fields(data, ["token", "new_password"])
        user = complete_password_reset(data["token"], data["new_password"])
        return ok({"user_id": user.id}, message="Password updated cleanly.")
    except ValidationError as exc:
        return err("VALIDATION_ERROR", exc.message, exc.status, exc.details)
