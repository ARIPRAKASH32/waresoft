"""Role-based access control (RBAC) catalog, seeding, and permission management."""

from backend.app.extensions import db
from backend.app.models.auth import Permission, Role, User
from backend.app.utils.security import record_audit_log
from backend.app.utils.validation import ValidationError, clean_str

ROLE_DESCRIPTIONS: dict[str, str] = {
    "admin": "Full platform administrator with unrestricted system and security controls.",
    "project_manager": "Delivery lead managing clients, requirements, commercial approvals, sprints, and teams.",
    "developer": "Software engineer executing sprint tasks, pull requests, and bug fixes.",
    "qa_engineer": "Quality assurance specialist owning test plans, verification runs, and defect triage.",
    "devops": "Release and infrastructure engineer managing repositories, CI/CD, and deployments.",
    "client": "External customer stakeholder reviewing proposals, requirements, tickets, and invoices.",
    "finance": "Financial controller overseeing quotations, invoicing, and payment settlements.",
}

PERMISSION_CATALOG: list[tuple[str, str, str, str]] = [
    ("rbac:read", "rbac", "read", "View roles and permission catalog"),
    ("rbac:manage", "rbac", "manage", "Create roles and assign permissions"),
    ("users:read", "users", "read", "View platform users"),
    ("users:manage", "users", "manage", "Create, update, deactivate users and assign user roles"),
    ("clients:read", "clients", "read", "View client accounts"),
    ("clients:write", "clients", "write", "Create and update client accounts and MSA signatures"),
    ("requirements:read", "requirements", "read", "View client requirements"),
    ("requirements:write", "requirements", "write", "Create and update client requirements"),
    ("requirements:delete", "requirements", "delete", "Delete or archive requirements"),
    ("documents:read", "documents", "read", "View and download requirement documents"),
    ("documents:write", "documents", "write", "Upload requirement documents"),
    ("documents:delete", "documents", "delete", "Delete requirement documents"),
    ("quotations:read", "quotations", "read", "View commercial quotations"),
    ("quotations:write", "quotations", "write", "Create and edit quotation line items"),
    ("quotations:approve", "quotations", "approve", "Approve or finalize commercial quotations"),
    ("proposals:read", "proposals", "read", "View project proposals"),
    ("proposals:write", "proposals", "write", "Create and edit project proposals"),
    ("proposals:approve", "proposals", "approve", "Approve or reject proposals"),
    ("projects:read", "projects", "read", "View projects and project members"),
    ("projects:write", "projects", "write", "Update project metadata and status"),
    ("projects:manage", "projects", "manage", "Create, archive projects and manage memberships"),
    ("milestones:read", "milestones", "read", "View project milestones"),
    ("milestones:write", "milestones", "write", "Create, update, and complete milestones"),
    ("sprints:read", "sprints", "read", "View delivery sprints"),
    ("sprints:write", "sprints", "write", "Create and update sprint items"),
    ("sprints:manage", "sprints", "manage", "Start and complete sprints"),
    ("tasks:read", "tasks", "read", "View Kanban tasks"),
    ("tasks:write", "tasks", "write", "Create, move, and update tasks"),
    ("tasks:assign", "tasks", "assign", "Assign or unassign engineers on tasks"),
    ("teams:read", "teams", "read", "View delivery squads and capacity"),
    ("teams:manage", "teams", "manage", "Create teams and manage team membership"),
    ("github:read", "github", "read", "View GitHub integration status"),
    ("github:manage", "github", "manage", "Configure and trigger GitHub integration events"),
    ("repositories:read", "repositories", "read", "View linked repositories, PRs, and commits"),
    ("repositories:write", "repositories", "write", "Register and sync repositories, PRs, and commits"),
    ("bugs:read", "bugs", "read", "View bug reports"),
    ("bugs:write", "bugs", "write", "Log, triage, and resolve bugs"),
    ("test_cases:read", "test_cases", "read", "View QA test cases"),
    ("test_cases:write", "test_cases", "write", "Create, update, and execute QA test cases"),
    ("deployments:read", "deployments", "read", "View releases and deployment history"),
    ("deployments:trigger", "deployments", "trigger", "Trigger environment deployments"),
    ("deployments:manage", "deployments", "manage", "Manage releases and deployment rollbacks"),
    ("tickets:read", "tickets", "read", "View maintenance support tickets"),
    ("tickets:write", "tickets", "write", "Create and respond to support tickets"),
    ("tickets:internal", "tickets", "internal", "Read and post internal staff-only ticket comments"),
    ("sla:read", "sla", "read", "View SLA compliance metrics and breaches"),
    ("invoices:read", "invoices", "read", "View invoices and line items"),
    ("invoices:write", "invoices", "write", "Create and issue invoices"),
    ("payments:read", "payments", "read", "View recorded payment settlements"),
    ("payments:write", "payments", "write", "Record and reconcile payments"),
    ("notifications:read", "notifications", "read", "Read user notifications"),
    ("notifications:write", "notifications", "write", "Dispatch notifications"),
    ("analytics:read", "analytics", "read", "View delivery, SLA, and financial KPIs"),
    ("audit:read", "audit", "read", "View immutable security audit logs"),
]

ROLE_PERMISSION_MAP: dict[str, list[str]] = {
    "admin": [entry[0] for entry in PERMISSION_CATALOG],
    "project_manager": [
        "rbac:read",
        "users:read",
        "clients:read",
        "clients:write",
        "requirements:read",
        "requirements:write",
        "requirements:delete",
        "documents:read",
        "documents:write",
        "documents:delete",
        "quotations:read",
        "quotations:write",
        "quotations:approve",
        "proposals:read",
        "proposals:write",
        "proposals:approve",
        "projects:read",
        "projects:write",
        "projects:manage",
        "milestones:read",
        "milestones:write",
        "sprints:read",
        "sprints:write",
        "sprints:manage",
        "tasks:read",
        "tasks:write",
        "tasks:assign",
        "teams:read",
        "teams:manage",
        "github:read",
        "repositories:read",
        "bugs:read",
        "bugs:write",
        "test_cases:read",
        "deployments:read",
        "deployments:trigger",
        "tickets:read",
        "tickets:write",
        "tickets:internal",
        "sla:read",
        "invoices:read",
        "payments:read",
        "notifications:read",
        "notifications:write",
        "analytics:read",
        "audit:read",
    ],
    "developer": [
        "users:read",
        "clients:read",
        "requirements:read",
        "documents:read",
        "documents:write",
        "projects:read",
        "milestones:read",
        "sprints:read",
        "tasks:read",
        "tasks:write",
        "teams:read",
        "github:read",
        "repositories:read",
        "repositories:write",
        "bugs:read",
        "bugs:write",
        "test_cases:read",
        "deployments:read",
        "tickets:read",
        "tickets:write",
        "tickets:internal",
        "sla:read",
        "notifications:read",
        "analytics:read",
    ],
    "qa_engineer": [
        "users:read",
        "requirements:read",
        "documents:read",
        "projects:read",
        "milestones:read",
        "sprints:read",
        "tasks:read",
        "tasks:write",
        "teams:read",
        "repositories:read",
        "bugs:read",
        "bugs:write",
        "test_cases:read",
        "test_cases:write",
        "deployments:read",
        "tickets:read",
        "tickets:write",
        "tickets:internal",
        "sla:read",
        "notifications:read",
        "analytics:read",
    ],
    "devops": [
        "users:read",
        "projects:read",
        "milestones:read",
        "sprints:read",
        "tasks:read",
        "tasks:write",
        "teams:read",
        "github:read",
        "github:manage",
        "repositories:read",
        "repositories:write",
        "bugs:read",
        "deployments:read",
        "deployments:trigger",
        "deployments:manage",
        "tickets:read",
        "tickets:write",
        "tickets:internal",
        "sla:read",
        "notifications:read",
        "analytics:read",
    ],
    "client": [
        "clients:read",
        "clients:write",
        "requirements:read",
        "requirements:write",
        "documents:read",
        "documents:write",
        "quotations:read",
        "proposals:read",
        "proposals:approve",
        "projects:read",
        "milestones:read",
        "deployments:read",
        "tickets:read",
        "tickets:write",
        "sla:read",
        "invoices:read",
        "payments:read",
        "notifications:read",
    ],
    "finance": [
        "users:read",
        "clients:read",
        "quotations:read",
        "quotations:write",
        "quotations:approve",
        "proposals:read",
        "projects:read",
        "milestones:read",
        "invoices:read",
        "invoices:write",
        "payments:read",
        "payments:write",
        "notifications:read",
        "analytics:read",
    ],
}


def seed_rbac(commit: bool = True) -> dict:
    """Idempotently populate canonical permissions, roles, and role-permission bindings."""
    perm_by_code = {p.code: p for p in Permission.query.all()}
    created_perms = 0
    for code, resource, action, description in PERMISSION_CATALOG:
        if code not in perm_by_code:
            perm = Permission(code=code, resource=resource, action=action, description=description)
            db.session.add(perm)
            perm_by_code[code] = perm
            created_perms += 1
    db.session.flush()

    role_by_name = {r.name: r for r in Role.query.all()}
    created_roles = 0
    for role_name, perm_codes in ROLE_PERMISSION_MAP.items():
        role = role_by_name.get(role_name)
        if role is None:
            role = Role(name=role_name, description=ROLE_DESCRIPTIONS.get(role_name, ""))
            db.session.add(role)
            db.session.flush()
            role_by_name[role_name] = role
            created_roles += 1
        existing_codes = {p.code for p in role.permissions}
        for code in perm_codes:
            if code not in existing_codes and code in perm_by_code:
                role.permissions.append(perm_by_code[code])

    if commit:
        db.session.commit()
    return {
        "roles_total": len(role_by_name),
        "roles_created": created_roles,
        "permissions_total": len(perm_by_code),
        "permissions_created": created_perms,
    }


def user_has_permissions(user: User | None, required_perms: tuple[str, ...], *, require_all: bool = True) -> bool:
    """Check whether an authenticated user satisfies the required permission set."""
    if user is None or not user.is_active:
        return False
    if "admin" in user.role_names:
        return True
    if not required_perms:
        return True
    held = user.permission_codes
    if require_all:
        return all(code in held for code in required_perms)
    return any(code in held for code in required_perms)


def list_roles() -> list[dict]:
    """Return all roles ordered alphabetically with their bound permission codes."""
    roles = Role.query.order_by(Role.name.asc()).all()
    return [role.to_dict() for role in roles]


def list_permissions() -> list[dict]:
    """Return all defined permissions ordered by resource and action."""
    perms = Permission.query.order_by(Permission.resource.asc(), Permission.action.asc()).all()
    return [perm.to_dict() for perm in perms]


def create_role(data: dict, actor_id: int) -> Role:
    """Create a custom RBAC role and optionally bind initial permissions."""
    name = clean_str(data.get("name"), 64).lower().replace(" ", "_")
    if not name:
        raise ValidationError("Role name cannot be blank", status=422)
    if Role.query.filter_by(name=name).first() is not None:
        raise ValidationError(f"Role '{name}' already exists", status=409)

    description = clean_str(data.get("description"), 255)
    role = Role(name=name, description=description)
    db.session.add(role)
    db.session.flush()

    perm_codes = data.get("permissions") or []
    if perm_codes:
        _apply_permission_codes(role, perm_codes)

    record_audit_log(
        "rbac.role_created",
        "role",
        role.id,
        actor_id=actor_id,
        details={"name": role.name, "permissions": [p.code for p in role.permissions]},
    )
    db.session.commit()
    return role


def _apply_permission_codes(role: Role, permission_codes: list[str]) -> None:
    if not isinstance(permission_codes, list):
        raise ValidationError("'permissions' must be a list of permission codes", status=422)
    cleaned = [str(code).strip() for code in permission_codes if str(code).strip()]
    perms = Permission.query.filter(Permission.code.in_(cleaned)).all() if cleaned else []
    found_codes = {p.code for p in perms}
    unknown = sorted(set(cleaned) - found_codes)
    if unknown:
        raise ValidationError(
            "Unknown permission code(s) supplied",
            status=422,
            details={"unknown_permissions": unknown},
        )
    role.permissions = perms


def update_role_permissions(role_id: int, permission_codes: list[str], actor_id: int) -> Role:
    """Replace the permission set bound to an existing role."""
    role = db.session.get(Role, role_id)
    if role is None:
        raise ValidationError("Role not found", status=404)

    _apply_permission_codes(role, permission_codes)
    record_audit_log(
        "rbac.role_permissions_updated",
        "role",
        role.id,
        actor_id=actor_id,
        details={"role": role.name, "permissions": [p.code for p in role.permissions]},
    )
    db.session.commit()
    return role
