"""Project portfolio lifecycle, search filtering, and membership allocation services."""

from datetime import date

from sqlalchemy import or_

from backend.app.extensions import db
from backend.app.models.auth import User
from backend.app.models.clients import Client
from backend.app.models.commercial import Proposal
from backend.app.models.delivery import Milestone, Project, ProjectMember, Sprint, Task, Team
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


MILESTONE_STATUSES = {"planned", "in_progress", "completed", "delayed"}


def _sync_project_progress_from_milestones(project: Project) -> int:
    """Recalculate parent Project.progress_pct from its milestones."""
    milestones = Milestone.query.filter_by(project_id=project.id).all()
    if not milestones:
        project.progress_pct = 0
        return 0
    avg = round(sum(m.progress_pct for m in milestones) / len(milestones))
    project.progress_pct = max(0, min(100, avg))
    return project.progress_pct


def list_milestones(ident: int | str, actor: User) -> list[dict]:
    proj = resolve_project_or_404(ident, actor=actor)
    rows = Milestone.query.filter_by(project_id=proj.id).order_by(Milestone.due_date.asc(), Milestone.id.asc()).all()
    return [m.to_dict() for m in rows]


def create_milestone(ident: int | str, data: dict, actor: User) -> tuple[Milestone, int]:
    proj = resolve_project_or_404(ident, actor=None)
    title = clean_str(data.get("title"), 180)
    if not title:
        raise ValidationError("Milestone title is required", status=422)

    due_date = _parse_iso_date(data.get("due_date"), "due_date")
    amount_cents = int(data.get("amount_cents", 0))
    if amount_cents < 0:
        raise ValidationError("amount_cents cannot be negative", status=422)

    status = normalize_enum(data.get("status"), MILESTONE_STATUSES, "status", default="planned")
    progress = int(data.get("progress_pct", 100 if status == "completed" else 0))
    if progress < 0 or progress > 100:
        raise ValidationError("progress_pct must be between 0 and 100", status=422)

    milestone = Milestone(
        project_id=proj.id,
        title=title,
        description=str(data.get("description") or "").strip(),
        due_date=due_date,
        amount_cents=amount_cents,
        progress_pct=100 if status == "completed" else progress,
        status=status,
    )
    db.session.add(milestone)
    db.session.flush()
    project_progress = _sync_project_progress_from_milestones(proj)
    record_audit_log(
        "milestone.created",
        "milestone",
        milestone.id,
        actor_id=actor.id,
        details={"project_id": proj.id, "title": title},
    )
    db.session.commit()
    return milestone, project_progress


def update_milestone(milestone_id: int, data: dict, actor: User, *, force_complete: bool = False) -> tuple[Milestone, int]:
    milestone = db.session.get(Milestone, milestone_id)
    if milestone is None:
        raise ValidationError("Milestone not found", status=404)
    proj = resolve_project_or_404(milestone.project_id, actor=None)

    if force_complete:
        milestone.status = "completed"
        milestone.progress_pct = 100
    else:
        if "title" in data:
            title = clean_str(data.get("title"), 180)
            if not title:
                raise ValidationError("title cannot be empty", status=422)
            milestone.title = title
        if "description" in data:
            milestone.description = str(data.get("description") or "").strip()
        if "due_date" in data:
            milestone.due_date = _parse_iso_date(data["due_date"], "due_date")
        if "amount_cents" in data:
            amt = int(data["amount_cents"])
            if amt < 0:
                raise ValidationError("amount_cents cannot be negative", status=422)
            milestone.amount_cents = amt
        if "status" in data:
            milestone.status = normalize_enum(data.get("status"), MILESTONE_STATUSES, "status", default=milestone.status)
        if "progress_pct" in data:
            pct = int(data["progress_pct"])
            if pct < 0 or pct > 100:
                raise ValidationError("progress_pct must be between 0 and 100", status=422)
            milestone.progress_pct = pct
        if milestone.status == "completed":
            milestone.progress_pct = 100

    project_progress = _sync_project_progress_from_milestones(proj)
    record_audit_log(
        "milestone.completed" if milestone.status == "completed" else "milestone.updated",
        "milestone",
        milestone.id,
        actor_id=actor.id,
        details={"project_progress_pct": project_progress},
    )
    db.session.commit()
    return milestone, project_progress


def delete_milestone(milestone_id: int, actor: User) -> int:
    milestone = db.session.get(Milestone, milestone_id)
    if milestone is None:
        raise ValidationError("Milestone not found", status=404)
    proj = resolve_project_or_404(milestone.project_id, actor=None)
    db.session.delete(milestone)
    db.session.flush()
    project_progress = _sync_project_progress_from_milestones(proj)
    record_audit_log("milestone.deleted", "milestone", milestone_id, actor_id=actor.id)
    db.session.commit()
    return project_progress


SPRINT_STATUSES = {"planned", "active", "completed"}


def sync_sprint_points(sprint: Sprint) -> Sprint:
    """Recompute committed and completed story points from sprint tasks."""
    tasks = Task.query.filter_by(sprint_id=sprint.id).all()
    sprint.committed_points = sum(t.story_points for t in tasks)
    sprint.completed_points = sum(t.story_points for t in tasks if t.status == "completed")
    return sprint


def list_sprints(ident: int | str, actor: User) -> list[dict]:
    proj = resolve_project_or_404(ident, actor=actor)
    rows = Sprint.query.filter_by(project_id=proj.id).order_by(Sprint.id.asc()).all()
    return [s.to_dict() for s in rows]


def create_sprint(ident: int | str, data: dict, actor: User) -> Sprint:
    proj = resolve_project_or_404(ident, actor=None)
    name = clean_str(data.get("name"), 80)
    if not name:
        raise ValidationError("Sprint name is required", status=422)

    start_dt = _parse_iso_date(data.get("start_date"), "start_date")
    end_dt = _parse_iso_date(data.get("end_date"), "end_date")
    if start_dt and end_dt and end_dt < start_dt:
        raise ValidationError("end_date cannot precede start_date", status=422)

    sprint = Sprint(
        project_id=proj.id,
        name=name,
        goal=clean_str(data.get("goal"), 255),
        start_date=start_dt,
        end_date=end_dt,
        status="planned",
    )
    db.session.add(sprint)
    db.session.flush()
    record_audit_log("sprint.created", "sprint", sprint.id, actor_id=actor.id, details={"project_id": proj.id, "name": name})
    db.session.commit()
    return sprint


def update_sprint(sprint_id: int, data: dict, actor: User) -> Sprint:
    sprint = db.session.get(Sprint, sprint_id)
    if sprint is None:
        raise ValidationError("Sprint not found", status=404)
    if "name" in data:
        name = clean_str(data.get("name"), 80)
        if not name:
            raise ValidationError("name cannot be empty", status=422)
        sprint.name = name
    if "goal" in data:
        sprint.goal = clean_str(data.get("goal"), 255)
    if "start_date" in data:
        sprint.start_date = _parse_iso_date(data["start_date"], "start_date")
    if "end_date" in data:
        sprint.end_date = _parse_iso_date(data["end_date"], "end_date")
    if sprint.start_date and sprint.end_date and sprint.end_date < sprint.start_date:
        raise ValidationError("end_date cannot precede start_date", status=422)

    record_audit_log("sprint.updated", "sprint", sprint.id, actor_id=actor.id)
    db.session.commit()
    return sprint


def start_sprint(sprint_id: int, actor: User) -> Sprint:
    sprint = db.session.get(Sprint, sprint_id)
    if sprint is None:
        raise ValidationError("Sprint not found", status=404)
    if sprint.status == "completed":
        raise ValidationError("Completed sprints cannot be restarted", status=409)

    existing_active = Sprint.query.filter(
        Sprint.project_id == sprint.project_id,
        Sprint.status == "active",
        Sprint.id != sprint.id,
    ).first()
    if existing_active is not None:
        raise ValidationError(
            f"Project already has an active sprint ({existing_active.name})",
            status=409,
        )

    sprint.status = "active"
    sync_sprint_points(sprint)
    record_audit_log("sprint.started", "sprint", sprint.id, actor_id=actor.id)
    db.session.commit()
    return sprint


def complete_sprint(sprint_id: int, data: dict, actor: User) -> tuple[Sprint, int]:
    sprint = db.session.get(Sprint, sprint_id)
    if sprint is None:
        raise ValidationError("Sprint not found", status=404)
    if sprint.status == "completed":
        raise ValidationError("Sprint is already completed", status=409)

    sync_sprint_points(sprint)
    rolled_over = 0
    if bool(data.get("move_incomplete_to_backlog", True)):
        incomplete = Task.query.filter(Task.sprint_id == sprint.id, Task.status != "completed").all()
        for t in incomplete:
            t.sprint_id = None
            t.status = "backlog"
            rolled_over += 1

    sprint.status = "completed"
    record_audit_log(
        "sprint.completed",
        "sprint",
        sprint.id,
        actor_id=actor.id,
        details={"completed_points": sprint.completed_points, "rolled_over_tasks": rolled_over},
    )
    db.session.commit()
    return sprint, rolled_over
