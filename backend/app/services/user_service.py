"""User and employee directory management services."""

from sqlalchemy import or_

from backend.app.extensions import db
from backend.app.models.auth import Role, User, UserRole
from backend.app.utils.security import hash_password, record_audit_log, verify_password
from backend.app.utils.validation import ValidationError, clean_str, paginate_query, validate_email


def _derive_initials(full_name: str, email: str) -> str:
    parts = [p for p in full_name.strip().split() if p]
    if len(parts) >= 2:
        return (parts[0][0] + parts[1][0]).upper()
    if len(parts) == 1 and len(parts[0]) >= 2:
        return parts[0][:2].upper()
    return email[:2].upper()


def list_users(
    *,
    search: str = "",
    role_name: str = "",
    is_active: bool | None = None,
    page: int = 1,
    per_page: int = 20,
) -> tuple[list[dict], dict]:
    """Query users with optional search, role, active-state filters, and pagination."""
    query = User.query
    if search:
        pattern = f"%{search.strip()}%"
        query = query.filter(
            or_(
                User.email.ilike(pattern),
                User.full_name.ilike(pattern),
                User.job_title.ilike(pattern),
                User.organization_name.ilike(pattern),
            )
        )
    if is_active is not None:
        query = query.filter(User.is_active.is_(is_active))
    if role_name:
        query = query.join(UserRole, UserRole.user_id == User.id).join(Role, Role.id == UserRole.role_id).filter(
            Role.name == role_name.strip().lower()
        )
    query = query.order_by(User.id.asc())
    return paginate_query(query, page, per_page, lambda u: u.to_dict())


def get_user_or_404(user_id: int) -> User:
    user = db.session.get(User, user_id)
    if user is None:
        raise ValidationError("User not found", status=404)
    return user


def create_user_admin(data: dict, actor_id: int) -> User:
    """Create a user account by an administrator with explicit role assignments."""
    email = validate_email(data.get("email", ""))
    if User.query.filter_by(email=email).first() is not None:
        raise ValidationError("Email already registered", status=409)

    password = str(data.get("password") or "")
    if len(password) < 8:
        raise ValidationError("Password must be at least 8 characters long", status=422)

    full_name = clean_str(data.get("full_name"), 150) or email.split("@")[0].replace(".", " ").title()
    org = clean_str(data.get("organization_name"), 150) or "WareSoft"
    role_names = data.get("roles")
    if role_names is None:
        single_role = clean_str(data.get("role"), 64).lower() or "developer"
        role_names = [single_role]
    if not isinstance(role_names, list) or not role_names:
        raise ValidationError("At least one valid role is required", status=422)

    cleaned_roles = [str(r).strip().lower() for r in role_names if str(r).strip()]
    roles = Role.query.filter(Role.name.in_(cleaned_roles)).all()
    if len({r.name for r in roles}) != len(set(cleaned_roles)):
        unknown = sorted(set(cleaned_roles) - {r.name for r in roles})
        raise ValidationError("Unknown role(s) provided", status=422, details={"unknown_roles": unknown})

    job_title = clean_str(data.get("job_title"), 120) or roles[0].name.replace("_", " ").title()
    user = User(
        email=email,
        password_hash=hash_password(password),
        full_name=full_name,
        organization_name=org,
        job_title=job_title,
        avatar_initials=_derive_initials(full_name, email),
        is_active=bool(data.get("is_active", True)),
    )
    db.session.add(user)
    db.session.flush()

    for role in roles:
        db.session.add(UserRole(user_id=user.id, role_id=role.id, assigned_by=actor_id))

    record_audit_log(
        "user.created",
        "user",
        user.id,
        actor_id=actor_id,
        details={"email": email, "roles": [r.name for r in roles]},
    )
    db.session.commit()
    return user


def update_user_profile(user: User, data: dict, actor_id: int, *, allow_privileged: bool = False) -> User:
    """Update profile metadata, or privileged flags when invoked by an admin."""
    if "full_name" in data:
        full_name = clean_str(data.get("full_name"), 150)
        if not full_name:
            raise ValidationError("full_name cannot be empty", status=422)
        user.full_name = full_name
        user.avatar_initials = _derive_initials(full_name, user.email)

    if "organization_name" in data:
        user.organization_name = clean_str(data.get("organization_name"), 150)

    if "job_title" in data:
        user.job_title = clean_str(data.get("job_title"), 120) or user.job_title

    if "new_password" in data:
        if not allow_privileged:
            curr_pw = str(data.get("current_password") or "")
            if not curr_pw or not verify_password(curr_pw, user.password_hash):
                raise ValidationError("Valid current_password is required", status=401)
        new_pw = str(data.get("new_password") or "")
        if len(new_pw) < 8:
            raise ValidationError("New password must be at least 8 characters", status=422)
        user.password_hash = hash_password(new_pw)

    if allow_privileged:
        if "is_active" in data:
            if user.id == actor_id and data["is_active"] is False:
                raise ValidationError("Administrators cannot deactivate themselves", status=400)
            user.is_active = bool(data["is_active"])
        if "is_2fa_enabled" in data:
            user.is_2fa_enabled = bool(data["is_2fa_enabled"])

    record_audit_log("user.updated", "user", user.id, actor_id=actor_id, details={"privileged": allow_privileged})
    db.session.commit()
    return user


def deactivate_user(user_id: int, actor_id: int) -> User:
    """Soft-deactivate a user account so historical audit references remain intact."""
    user = get_user_or_404(user_id)
    if user.id == actor_id:
        raise ValidationError("Cannot deactivate your own active account", status=400)
    user.is_active = False
    record_audit_log("user.deactivated", "user", user.id, actor_id=actor_id)
    db.session.commit()
    return user


def assign_role_to_user(user_id: int, role_name: str, actor_id: int) -> User:
    """Attach a role to a user."""
    user = get_user_or_404(user_id)
    clean_name = clean_str(role_name, 64).lower()
    role = Role.query.filter_by(name=clean_name).first()
    if role is None:
        raise ValidationError(f"Role '{clean_name}' not found", status=404)

    existing = UserRole.query.filter_by(user_id=user.id, role_id=role.id).first()
    if existing is not None:
        raise ValidationError(f"User already holds role '{clean_name}'", status=409)

    db.session.add(UserRole(user_id=user.id, role_id=role.id, assigned_by=actor_id))
    record_audit_log("user.role_assigned", "user", user.id, actor_id=actor_id, details={"role": clean_name})
    db.session.commit()
    return user


def revoke_role_from_user(user_id: int, role_name: str, actor_id: int) -> User:
    """Remove a role assignment while guaranteeing every user retains at least one role."""
    user = get_user_or_404(user_id)
    clean_name = clean_str(role_name, 64).lower()
    role = Role.query.filter_by(name=clean_name).first()
    if role is None:
        raise ValidationError(f"Role '{clean_name}' not found", status=404)

    assignment = UserRole.query.filter_by(user_id=user.id, role_id=role.id).first()
    if assignment is None:
        raise ValidationError(f"User does not hold role '{clean_name}'", status=404)

    if len(user.user_roles) <= 1:
        raise ValidationError("Cannot revoke a user's last remaining role", status=400)

    db.session.delete(assignment)
    record_audit_log("user.role_revoked", "user", user.id, actor_id=actor_id, details={"role": clean_name})
    db.session.commit()
    return user
