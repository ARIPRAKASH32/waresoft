"""Authentication, registration, session sync, and password recovery services."""

from flask import g, has_app_context, session

from backend.app.extensions import db
from backend.app.models.auth import Role, User, UserRole
from backend.app.models.base import utcnow
from backend.app.utils.security import (
    hash_password,
    issue_access_token,
    issue_reset_token,
    record_audit_log,
    verify_password,
    verify_reset_token,
)
from backend.app.utils.validation import ValidationError, clean_str, validate_email

ALLOWED_SELF_REGISTER_ROLES = {"client", "developer", "qa_engineer", "project_manager", "devops"}


def _build_initials(full_name: str, email: str) -> str:
    parts = [p for p in full_name.strip().split() if p]
    if len(parts) >= 2:
        return (parts[0][0] + parts[1][0]).upper()
    if len(parts) == 1 and len(parts[0]) >= 2:
        return parts[0][:2].upper()
    return email[:2].upper()


def _get_or_create_role(role_name: str) -> Role:
    role = Role.query.filter_by(name=role_name).first()
    if role is None:
        role = Role(name=role_name, description=f"{role_name.replace('_', ' ').title()} role")
        db.session.add(role)
        db.session.flush()
    return role


def register_user(data: dict) -> tuple[User, str]:
    """Register a new WareSoft user account with scrypt hashing and default role."""
    email = validate_email(data.get("email", ""))
    password = data.get("password") or ""
    if len(password) < 8:
        raise ValidationError("Password must be at least 8 characters long", status=422)

    if User.query.filter_by(email=email).first():
        raise ValidationError("An account with this email already exists", status=409)

    full_name = clean_str(data.get("full_name") or data.get("name"), 150) or email.split("@")[0]
    org = clean_str(data.get("organization_name") or data.get("organization"), 150) or None
    requested_role = (data.get("role") or "client").strip().lower()
    if requested_role == "qa":
        requested_role = "qa_engineer"
    if requested_role not in ALLOWED_SELF_REGISTER_ROLES:
        requested_role = "client"

    job_title = clean_str(data.get("job_title"), 120) or requested_role.replace("_", " ").title()

    user = User(
        email=email,
        password_hash=hash_password(password),
        full_name=full_name,
        organization_name=org,
        job_title=job_title,
        avatar_initials=_build_initials(full_name, email),
        is_active=True,
    )
    db.session.add(user)
    db.session.flush()

    role = _get_or_create_role(requested_role)
    db.session.add(UserRole(user_id=user.id, role_id=role.id, assigned_by=user.id))
    record_audit_log(
        "auth.register",
        "user",
        user.id,
        actor_id=user.id,
        details={"email": email, "role": requested_role},
    )
    db.session.commit()

    token = issue_access_token(user.id, user.email, user.role_names)
    return user, token


def sync_session_user(user: User) -> None:
    """Populate Flask session payload compatible with Ari's Jinja2 workspace navbar."""
    primary_role = user.job_title or (user.role_names[0].replace("_", " ").title() if user.role_names else "Member")
    session["user_id"] = user.id
    session["user"] = {
        "id": user.id,
        "name": user.full_name,
        "email": user.email,
        "role": primary_role,
        "roles": user.role_names,
        "avatar": user.avatar_initials,
        "active_project": "WareSoft Core",
    }


def authenticate_user(email_raw: str, password: str) -> tuple[User, str]:
    """Authenticate an active user and issue JWT + Flask session state."""
    email = validate_email(email_raw)
    if not password:
        raise ValidationError("Password is required", status=400)

    user = User.query.filter_by(email=email).first()
    if user is None or not verify_password(password, user.password_hash):
        record_audit_log(
            "auth.login_failed",
            "user",
            user.id if user else None,
            actor_id=user.id if user else None,
            details={"email": email},
            commit=True,
        )
        raise ValidationError("Invalid email or password", status=401)

    if not user.is_active:
        raise ValidationError("Account is disabled", status=403)

    user.last_login_at = utcnow()
    record_audit_log("auth.login_success", "user", user.id, actor_id=user.id, details={"email": email})
    db.session.commit()

    sync_session_user(user)
    token = issue_access_token(user.id, user.email, user.role_names)
    return user, token


def clear_user_session(user_id: int | None = None) -> None:
    """Clear active user session keys and record logout audit event."""
    if user_id:
        record_audit_log("auth.logout", "user", user_id, actor_id=user_id, commit=True)
    session.pop("user_id", None)
    session.pop("user", None)
    if has_app_context():
        g.pop("current_user", None)


def initiate_password_reset(email_raw: str) -> str | None:
    """Generate a timed reset token if the account exists without leaking membership."""
    email = validate_email(email_raw)
    user = User.query.filter_by(email=email, is_active=True).first()
    if user is None:
        return None
    token = issue_reset_token(user.email)
    record_audit_log(
        "auth.password_reset_requested",
        "user",
        user.id,
        actor_id=user.id,
        commit=True,
    )
    return token


def complete_password_reset(token: str, new_password: str) -> User:
    """Verify timed recovery token and update user's password hash."""
    if len(new_password or "") < 8:
        raise ValidationError("New password must be at least 8 characters long", status=422)
    email = verify_reset_token(token)
    if not email:
        raise ValidationError("Invalid or expired password reset token", status=400)

    user = User.query.filter_by(email=email, is_active=True).first()
    if user is None:
        raise ValidationError("Account not found", status=404)

    user.password_hash = hash_password(new_password)
    record_audit_log("auth.password_reset_completed", "user", user.id, actor_id=user.id)
    db.session.commit()
    return user
