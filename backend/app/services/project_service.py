"""Project portfolio lifecycle, search filtering, and membership allocation services."""

from datetime import date

from sqlalchemy import or_

from backend.app.extensions import db
from backend.app.models.auth import User
from backend.app.models.clients import Client
from backend.app.models.commercial import Proposal
from backend.app.models.delivery import Project, ProjectMember, Team
from backend.app.services.client_service import is_client_scoped_only
from backend.app.utils.security import record_audit_log
from backend.app.utils.validation import ValidationError, clean_str, normalize_enum, paginate_query

PROJECT_DOMAINS = {"fintech", "saas", "ai", "healthcare", "ecommerce", "cloud", "other"}
PROJECT_STATUSES = {"planning", "active", "on_hold", "completed", "archived"}


def _next_project_code() -> str:
    last = Project.query.order_by(Project.id.desc()).first()
    num = 101 if last is None else 101 + last.id
    candidate = f"PRJ-{num}"
    while Project.query.filter_by(code=candidate).first() is not None:
        num += 1
        candidate = f"PRJ-{num}"
    return candidate


def _parse_iso_date(raw, field_name: str) -> date | None:
    if raw is None or raw == "":
        return None
    try:
        return date.fromisoformat(str(raw))
    except ValueError as exc:
        raise ValidationError(f"{field_name} must be formatted YYYY-MM-DD", status=422) from exc


def resolve_project_or_404(ident: int | str, actor: User | None = None) -> Project:
    """Fetch project by numeric ID or PRJ-XXX code and enforce client ownership."""
    raw = str(ident).strip()
    if raw.isdigit():
        proj = db.session.get(Project, int(raw))
    else:
        proj = Project.query.filter(Project.code.ilike(raw)).first()
    if proj is None:
        raise ValidationError("Project not found", status=404)

    if actor is not None and is_client_scoped_only(actor):
        client_obj = db.session.get(Client, proj.client_id)
        if client_obj is None or client_obj.user_id != actor.id:
            raise ValidationError("Access to another client's project is forbidden", status=403)
    return proj


def list_projects(
    actor: User,
    *,
    search: str = "",
    status: str = "",
    domain: str = "",
    client_id: int | None = None,
    page: int = 1,
    per_page: int = 20,
) -> tuple[list[dict], dict]:
    """List delivery projects with domain, status, client, search filters, and pagination."""
    query = Project.query
    if is_client_scoped_only(actor):
        query = query.join(Client, Client.id == Project.client_id).filter(Client.user_id == actor.id)
    if search:
        pattern = f"%{search.strip()}%"
        query = query.filter(
            or_(
                Project.code.ilike(pattern),
                Project.name.ilike(pattern),
                Project.tech_stack.ilike(pattern),
            )
        )
    if status:
        query = query.filter(Project.status == status.strip().lower())
    if domain:
        query = query.filter(Project.domain == domain.strip().lower())
    if client_id is not None:
        query = query.filter(Project.client_id == client_id)
    query = query.order_by(Project.id.desc())
    return paginate_query(query, page, per_page, lambda p: p.to_dict())


def create_project(data: dict, actor: User) -> Project:
    """Create a delivery project record with validated client, budget, and dates."""
    name = clean_str(data.get("name"), 180)
    if not name:
        raise ValidationError("Project name is required", status=422)

    client_id = data.get("client_id")
    if client_id is None:
        raise ValidationError("client_id is required", status=422)
    client_obj = db.session.get(Client, int(client_id))
    if client_obj is None:
        raise ValidationError("Referenced client_id does not exist", status=404)

    proposal_id = data.get("proposal_id")
    if proposal_id is not None:
        if db.session.get(Proposal, int(proposal_id)) is None:
            raise ValidationError("Referenced proposal_id does not exist", status=404)
        proposal_id = int(proposal_id)

    lead_id = data.get("lead_id")
    if lead_id is not None:
        if db.session.get(User, int(lead_id)) is None:
            raise ValidationError("Referenced lead_id does not exist", status=404)
        lead_id = int(lead_id)

    team_id = data.get("team_id")
    if team_id is not None:
        if db.session.get(Team, int(team_id)) is None:
            raise ValidationError("Referenced team_id does not exist", status=404)
        team_id = int(team_id)

    start_dt = _parse_iso_date(data.get("start_date"), "start_date")
    end_dt = _parse_iso_date(data.get("target_end_date"), "target_end_date")
    if start_dt and end_dt and end_dt < start_dt:
        raise ValidationError("target_end_date cannot precede start_date", status=422)

    budget_cents = int(data.get("budget_cents", 0))
    if budget_cents < 0:
        raise ValidationError("budget_cents cannot be negative", status=422)

    domain = normalize_enum(data.get("domain"), PROJECT_DOMAINS, "domain", default="saas")
    status = normalize_enum(data.get("status"), PROJECT_STATUSES, "status", default="active")
    tech_stack = clean_str(data.get("tech_stack"), 160) or "Flask + MySQL"
    description = str(data.get("description") or "").strip()

    project = Project(
        code=_next_project_code(),
        name=name,
        client_id=client_obj.id,
        proposal_id=proposal_id,
        lead_id=lead_id,
        team_id=team_id,
        domain=domain,
        tech_stack=tech_stack,
        description=description,
        budget_cents=budget_cents,
        progress_pct=max(0, min(100, int(data.get("progress_pct", 0)))),
        status=status,
        start_date=start_dt,
        target_end_date=end_dt,
    )
    db.session.add(project)
    db.session.flush()

    if lead_id is not None:
        db.session.add(ProjectMember(project_id=project.id, user_id=lead_id, project_role="Lead", allocation_pct=100))

    record_audit_log(
        "project.created",
        "project",
        project.id,
        actor_id=actor.id,
        details={"code": project.code, "client_id": project.client_id},
    )
    db.session.commit()
    return project


def update_project(ident: int | str, data: dict, actor: User) -> Project:
    proj = resolve_project_or_404(ident, actor=None)
    if "name" in data:
        name = clean_str(data.get("name"), 180)
        if not name:
            raise ValidationError("name cannot be blank", status=422)
        proj.name = name
    if "domain" in data:
        proj.domain = normalize_enum(data.get("domain"), PROJECT_DOMAINS, "domain", default=proj.domain)
    if "status" in data:
        proj.status = normalize_enum(data.get("status"), PROJECT_STATUSES, "status", default=proj.status)
    if "tech_stack" in data:
        proj.tech_stack = clean_str(data.get("tech_stack"), 160) or proj.tech_stack
    if "description" in data:
        proj.description = str(data.get("description") or "").strip()
    if "budget_cents" in data:
        budget = int(data["budget_cents"])
        if budget < 0:
            raise ValidationError("budget_cents cannot be negative", status=422)
        proj.budget_cents = budget
    if "progress_pct" in data:
        pct = int(data["progress_pct"])
        if pct < 0 or pct > 100:
            raise ValidationError("progress_pct must be between 0 and 100", status=422)
        proj.progress_pct = pct
    if "start_date" in data:
        proj.start_date = _parse_iso_date(data["start_date"], "start_date")
    if "target_end_date" in data:
        proj.target_end_date = _parse_iso_date(data["target_end_date"], "target_end_date")
    if proj.start_date and proj.target_end_date and proj.target_end_date < proj.start_date:
        raise ValidationError("target_end_date cannot precede start_date", status=422)

    record_audit_log("project.updated", "project", proj.id, actor_id=actor.id, details={"status": proj.status})
    db.session.commit()
    return proj


def add_project_member(ident: int | str, data: dict, actor: User) -> ProjectMember:
    proj = resolve_project_or_404(ident, actor=None)
    user_id = int(data["user_id"])
    user = db.session.get(User, user_id)
    if user is None:
        raise ValidationError("Referenced user not found", status=404)

    existing = ProjectMember.query.filter_by(project_id=proj.id, user_id=user_id).first()
    if existing is not None:
        raise ValidationError("User is already a member of this project", status=409)

    alloc = int(data.get("allocation_pct", 100))
    if alloc < 1 or alloc > 100:
        raise ValidationError("allocation_pct must be between 1 and 100", status=422)

    member = ProjectMember(
        project_id=proj.id,
        user_id=user_id,
        project_role=clean_str(data.get("project_role"), 80) or "Contributor",
        allocation_pct=alloc,
    )
    db.session.add(member)
    db.session.flush()
    record_audit_log(
        "project.member_added",
        "project",
        proj.id,
        actor_id=actor.id,
        details={"member_user_id": user_id, "allocation_pct": alloc},
    )
    db.session.commit()
    return member


def remove_project_member(ident: int | str, user_id: int, actor: User) -> None:
    proj = resolve_project_or_404(ident, actor=None)
    member = ProjectMember.query.filter_by(project_id=proj.id, user_id=user_id).first()
    if member is None:
        raise ValidationError("Project membership record not found", status=404)
    db.session.delete(member)
    record_audit_log(
        "project.member_removed",
        "project",
        proj.id,
        actor_id=actor.id,
        details={"member_user_id": user_id},
    )
    db.session.commit()
