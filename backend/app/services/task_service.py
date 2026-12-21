"""Task management, Kanban column ordering, and sprint velocity synchronization services."""

from sqlalchemy import or_

from backend.app.extensions import db
from backend.app.models.auth import User
from backend.app.models.clients import Client
from backend.app.models.delivery import Milestone, Project, Sprint, Task, TaskAssignment
from backend.app.models.finance_alerts import Notification
from backend.app.services.client_service import is_client_scoped_only
from backend.app.services.project_service import resolve_project_or_404, sync_sprint_points
from backend.app.utils.security import record_audit_log
from backend.app.utils.validation import ValidationError, clean_str, normalize_enum, paginate_query

TASK_STATUSES = {"backlog", "in_progress", "code_review", "completed"}
TASK_PRIORITIES = {"low", "medium", "high", "critical"}
KANBAN_ORDER = ("backlog", "in_progress", "code_review", "completed")


def _next_task_code() -> str:
    last = Task.query.order_by(Task.id.desc()).first()
    num = 201 if last is None else 201 + last.id
    candidate = f"T-{num}"
    while Task.query.filter_by(code=candidate).first() is not None:
        num += 1
        candidate = f"T-{num}"
    return candidate


def resolve_task_or_404(ident: int | str, actor: User | None = None) -> Task:
    """Fetch task by numeric ID or T-XXX code and enforce client ownership."""
    raw = str(ident).strip()
    if raw.isdigit():
        task = db.session.get(Task, int(raw))
    else:
        task = Task.query.filter(Task.code.ilike(raw)).first()
    if task is None:
        raise ValidationError("Task not found", status=404)

    if actor is not None and is_client_scoped_only(actor):
        proj = db.session.get(Project, task.project_id)
        client_obj = db.session.get(Client, proj.client_id) if proj else None
        if client_obj is None or client_obj.user_id != actor.id:
            raise ValidationError("Access to another client's task is forbidden", status=403)
    return task


def _serialize_kanban_task(task: Task) -> dict:
    payload = task.to_dict()
    assignee_initials = []
    for assign in task.assignments:
        u = db.session.get(User, assign.user_id)
        if u is not None:
            assignee_initials.append(u.avatar_initials)
    payload["assignee"] = ", ".join(assignee_initials) if assignee_initials else "Unassigned"
    return payload


def list_tasks(
    actor: User,
    *,
    project_id: int | None = None,
    sprint_id: int | None = None,
    status: str = "",
    priority: str = "",
    assignee_id: int | None = None,
    search: str = "",
    page: int = 1,
    per_page: int = 50,
) -> tuple[list[dict], dict]:
    query = Task.query
    if is_client_scoped_only(actor):
        query = (
            query.join(Project, Project.id == Task.project_id)
            .join(Client, Client.id == Project.client_id)
            .filter(Client.user_id == actor.id)
        )
    if project_id is not None:
        query = query.filter(Task.project_id == project_id)
    if sprint_id is not None:
        query = query.filter(Task.sprint_id == sprint_id)
    if status:
        query = query.filter(Task.status == status.strip().lower())
    if priority:
        query = query.filter(Task.priority == priority.strip().lower())
    if assignee_id is not None:
        query = query.join(TaskAssignment, TaskAssignment.task_id == Task.id).filter(
            TaskAssignment.user_id == assignee_id
        )
    if search:
        pattern = f"%{search.strip()}%"
        query = query.filter(or_(Task.code.ilike(pattern), Task.title.ilike(pattern)))

    query = query.order_by(Task.position.asc(), Task.id.desc())
    return paginate_query(query, page, per_page, _serialize_kanban_task)


def get_kanban_columns(
    actor: User,
    *,
    project_id: int | None = None,
    sprint_id: int | None = None,
) -> dict[str, list[dict]]:
    """Build grouped Kanban column buckets sorted by explicit card position."""
    query = Task.query
    if is_client_scoped_only(actor):
        query = (
            query.join(Project, Project.id == Task.project_id)
            .join(Client, Client.id == Project.client_id)
            .filter(Client.user_id == actor.id)
        )
    if project_id is not None:
        query = query.filter(Task.project_id == project_id)
    if sprint_id is not None:
        query = query.filter(Task.sprint_id == sprint_id)

    rows = query.order_by(Task.position.asc(), Task.id.asc()).all()
    columns: dict[str, list[dict]] = {col: [] for col in KANBAN_ORDER}
    for task in rows:
        bucket = task.status if task.status in columns else "backlog"
        columns[bucket].append(_serialize_kanban_task(task))
    return columns


def create_task(data: dict, actor: User) -> Task:
    project_id = data.get("project_id")
    if project_id is None:
        raise ValidationError("project_id is required", status=422)
    proj = resolve_project_or_404(int(project_id), actor=None)

    title = clean_str(data.get("title"), 200)
    if not title:
        raise ValidationError("Task title is required", status=422)

    sprint = None
    if data.get("sprint_id") is not None:
        sprint = db.session.get(Sprint, int(data["sprint_id"]))
        if sprint is None or sprint.project_id != proj.id:
            raise ValidationError("sprint_id does not belong to the target project", status=422)

    milestone_id = data.get("milestone_id")
    if milestone_id is not None:
        ms = db.session.get(Milestone, int(milestone_id))
        if ms is None or ms.project_id != proj.id:
            raise ValidationError("milestone_id does not belong to the target project", status=422)
        milestone_id = ms.id

    story_points = int(data.get("story_points", data.get("points", 3)))
    if story_points < 1 or story_points > 100:
        raise ValidationError("story_points must be between 1 and 100", status=422)

    status = normalize_enum(data.get("status"), TASK_STATUSES, "status", default="backlog")
    priority = normalize_enum(data.get("priority"), TASK_PRIORITIES, "priority", default="medium")
    position = int(data.get("position", 0))

    task = Task(
        code=_next_task_code(),
        project_id=proj.id,
        sprint_id=sprint.id if sprint else None,
        milestone_id=milestone_id,
        reporter_id=actor.id,
        title=title,
        description=str(data.get("description") or "").strip(),
        status=status,
        priority=priority,
        story_points=story_points,
        position=position,
    )
    db.session.add(task)
    db.session.flush()

    if sprint is not None:
        sync_sprint_points(sprint)

    record_audit_log(
        "task.created",
        "task",
        task.id,
        actor_id=actor.id,
        details={"code": task.code, "project_id": proj.id, "status": status},
    )
    db.session.commit()
    return task


def update_task(ident: int | str, data: dict, actor: User) -> Task:
    task = resolve_task_or_404(ident, actor=None)
    old_sprint_id = task.sprint_id

    if "title" in data:
        title = clean_str(data.get("title"), 200)
        if not title:
            raise ValidationError("title cannot be empty", status=422)
        task.title = title
    if "description" in data:
        task.description = str(data.get("description") or "").strip()
    if "status" in data:
        task.status = normalize_enum(data.get("status"), TASK_STATUSES, "status", default=task.status)
    if "priority" in data:
        task.priority = normalize_enum(data.get("priority"), TASK_PRIORITIES, "priority", default=task.priority)
    if "story_points" in data or "points" in data:
        pts = int(data.get("story_points", data.get("points", task.story_points)))
        if pts < 1 or pts > 100:
            raise ValidationError("story_points must be between 1 and 100", status=422)
        task.story_points = pts
    if "position" in data:
        task.position = int(data["position"])
    if "sprint_id" in data:
        if data["sprint_id"] is None:
            task.sprint_id = None
        else:
            sp = db.session.get(Sprint, int(data["sprint_id"]))
            if sp is None or sp.project_id != task.project_id:
                raise ValidationError("sprint_id does not belong to this task's project", status=422)
            task.sprint_id = sp.id
    if "milestone_id" in data:
        if data["milestone_id"] is None:
            task.milestone_id = None
        else:
            ms = db.session.get(Milestone, int(data["milestone_id"]))
            if ms is None or ms.project_id != task.project_id:
                raise ValidationError("milestone_id does not belong to this task's project", status=422)
            task.milestone_id = ms.id

    db.session.flush()
    for sp_id in {old_sprint_id, task.sprint_id} - {None}:
        sp = db.session.get(Sprint, sp_id)
        if sp is not None:
            sync_sprint_points(sp)

    record_audit_log("task.updated", "task", task.id, actor_id=actor.id, details={"status": task.status})
    db.session.commit()
    return task


def delete_task(ident: int | str, actor: User) -> str:
    task = resolve_task_or_404(ident, actor=None)
    code = task.code
    task_id = task.id
    sprint_id = task.sprint_id
    db.session.delete(task)
    db.session.flush()
    if sprint_id is not None:
        sp = db.session.get(Sprint, sprint_id)
        if sp is not None:
            sync_sprint_points(sp)
    record_audit_log("task.deleted", "task", task_id, actor_id=actor.id, details={"code": code})
    db.session.commit()
    return code


def list_task_assignments(ident: int | str, actor: User) -> list[dict]:
    task = resolve_task_or_404(ident, actor=actor)
    rows = TaskAssignment.query.filter_by(task_id=task.id).order_by(TaskAssignment.id.asc()).all()
    results = []
    for row in rows:
        item = row.to_dict()
        user = db.session.get(User, row.user_id)
        if user is not None:
            item["assignee_name"] = user.full_name
            item["assignee_email"] = user.email
            item["avatar_initials"] = user.avatar_initials
        results.append(item)
    return results


def assign_task_user(ident: int | str, user_id: int, actor: User) -> TaskAssignment:
    task = resolve_task_or_404(ident, actor=None)
    user = User.query.filter_by(id=int(user_id), is_active=True).first()
    if user is None:
        raise ValidationError("Target active user not found", status=404)

    existing = TaskAssignment.query.filter_by(task_id=task.id, user_id=user.id).first()
    if existing is not None:
        raise ValidationError(f"User {user.email} is already assigned to {task.code}", status=409)

    assignment = TaskAssignment(task_id=task.id, user_id=user.id, assigned_by=actor.id)
    db.session.add(assignment)
    db.session.flush()

    db.session.add(
        Notification(
            user_id=user.id,
            category="task_assignment",
            title=f"Assigned {task.code}: {task.title}",
            message=f"{actor.full_name} assigned task {task.code} to you.",
            link_url=f"/projects/{task.project_id}/kanban",
        )
    )
    record_audit_log(
        "task.assigned",
        "task",
        task.id,
        actor_id=actor.id,
        details={"task_code": task.code, "assignee_id": user.id},
    )
    db.session.commit()
    return assignment


def unassign_task_user(ident: int | str, user_id: int, actor: User) -> None:
    task = resolve_task_or_404(ident, actor=None)
    assignment = TaskAssignment.query.filter_by(task_id=task.id, user_id=int(user_id)).first()
    if assignment is None:
        raise ValidationError("Task assignment not found", status=404)
    db.session.delete(assignment)
    record_audit_log(
        "task.unassigned",
        "task",
        task.id,
        actor_id=actor.id,
        details={"task_code": task.code, "assignee_id": int(user_id)},
    )
    db.session.commit()
