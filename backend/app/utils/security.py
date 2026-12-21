"""Password hashing, JWT session tokens, reset tokens, and audit log helpers."""

from datetime import datetime, timedelta, timezone
import hmac
import json
import secrets

from flask import current_app, has_request_context, request, session
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
import jwt
from werkzeug.security import check_password_hash, generate_password_hash

from backend.app.extensions import db
from backend.app.models.finance_alerts import AuditLog


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using scrypt with per-password random salt."""
    return generate_password_hash(plain_password, method="scrypt")


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Timing-safe password verification."""
    if not plain_password or not password_hash:
        return False
    return check_password_hash(password_hash, plain_password)


def issue_access_token(
    user_id: int,
    email: str,
    roles: list[str],
    ttl_seconds: int = 86400,
) -> str:
    """Issue a signed HS256 JWT access token."""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "email": email,
        "roles": roles,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=ttl_seconds)).timestamp()),
    }
    secret = current_app.config["SECRET_KEY"]
    return jwt.encode(payload, secret, algorithm="HS256")


def decode_access_token(token: str) -> dict | None:
    """Decode and verify an HS256 JWT access token; return None if invalid/expired."""
    if not token:
        return None
    try:
        secret = current_app.config["SECRET_KEY"]
        return jwt.decode(token, secret, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None


def issue_reset_token(email: str) -> str:
    """Create a timed password reset token scoped to the reset salt."""
    serializer = URLSafeTimedSerializer(current_app.config["SECRET_KEY"])
    return serializer.dumps(email.lower().strip(), salt="waresoft-password-reset")


def verify_reset_token(token: str, max_age_seconds: int = 3600) -> str | None:
    """Verify timed password reset token and return email or None."""
    if not token:
        return None
    serializer = URLSafeTimedSerializer(current_app.config["SECRET_KEY"])
    try:
        return serializer.loads(token, salt="waresoft-password-reset", max_age=max_age_seconds)
    except (BadSignature, SignatureExpired):
        return None


def record_audit_log(
    action: str,
    resource_type: str,
    resource_id: str | int | None = None,
    *,
    actor_id: int | None = None,
    details: dict | None = None,
    commit: bool = False,
) -> AuditLog:
    """Append an immutable entry to audit_logs."""
    ip_addr = None
    user_agent = None
    if has_request_context():
        ip_addr = request.remote_addr
        user_agent = (request.headers.get("User-Agent") or "")[:255]

    entry = AuditLog(
        actor_id=actor_id,
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id is not None else None,
        ip_address=ip_addr,
        user_agent=user_agent,
        payload_json=json.dumps(details or {}, default=str),
    )
    db.session.add(entry)
    if commit:
        db.session.commit()
    return entry


def get_or_create_csrf_token() -> str:
    """Return the active session CSRF token, generating one cryptographically if absent."""
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
    return token


def verify_csrf_token(supplied_token: str | None) -> bool:
    """Constant-time verification of submitted CSRF token against session state."""
    expected = session.get("csrf_token")
    if not expected or not supplied_token:
        return False
    return hmac.compare_digest(str(expected), str(supplied_token).strip())
