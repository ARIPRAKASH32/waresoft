"""Task lifecycle and Kanban board REST API routes."""

from flask import Blueprint, g, request

from backend.app.services.task_service import (
    _serialize_kanban_task,
    assign_task_user,
    create_task,
    delete_task,
    get_kanban_columns,
    list_task_assignments,
    list_tasks,
    resolve_task_or_404,
    unassign_task_user,
    update_task,
)
from backend.app.utils.decorators import require_permissions
from backend.app.utils.responses import err, ok
from backend.app.utils.validation import ValidationError, get_json_body, parse_pagination, require_fields

tasks_bp = Blueprint("tasks_api", __name__)


def _task_err(exc: ValidationError):
    code_map = {403: "FORBIDDEN", 404: "NOT_FOUND", 409: "CONFLICT", 422: "VALIDATION_ERROR"}
    return err(code_map.get(exc.status, "BAD_REQUEST"), exc.message, exc.status, exc.details)


@tasks_bp.get("/api/v1/tasks")
@require_permissions("tasks:read")
def api_list_tasks():
    page, per_page = parse_pagination(default_per_page=50)
    pid_raw = request.args.get("project_id")
    sid_raw = request.args.get("sprint_id")
    aid_raw = request.args.get("assignee_id")
    items, meta = list_tasks(
        g.current_user,
        project_id=int(pid_raw) if pid_raw and pid_raw.isdigit() else None,
        sprint_id=int(sid_raw) if sid_raw and sid_raw.isdigit() else None,
        status=request.args.get("status", ""),
        priority=request.args.get("priority", ""),
        assignee_id=int(aid_raw) if aid_raw and aid_raw.isdigit() else None,
        search=request.args.get("q", ""),
        page=page,
        per_page=per_page,
    )
    return ok({"tasks": items}, meta=meta)


@tasks_bp.get("/api/v1/tasks/kanban")
@require_permissions("tasks:read")
def api_tasks_kanban():
    pid_raw = request.args.get("project_id")
    sid_raw = request.args.get("sprint_id")
    columns = get_kanban_columns(
        g.current_user,
        project_id=int(pid_raw) if pid_raw and pid_raw.isdigit() else None,
        sprint_id=int(sid_raw) if sid_raw and sid_raw.isdigit() else None,
    )
    return ok({"columns": columns}, columns=columns)


@tasks_bp.post("/api/v1/tasks")
@require_permissions("tasks:write")
def api_create_task():
    try:
        data = get_json_body()
        require_fields(data, ["project_id", "title"])
        task = create_task(data, g.current_user)
        return ok({"task": _serialize_kanban_task(task)}, message=f"Task {task.code} created.", status=201)
    except ValidationError as exc:
        return _task_err(exc)


@tasks_bp.get("/api/v1/tasks/<string:ident>")
@require_permissions("tasks:read")
def api_get_task(ident: str):
    try:
        task = resolve_task_or_404(ident, actor=g.current_user)
        return ok({"task": _serialize_kanban_task(task)})
    except ValidationError as exc:
        return _task_err(exc)


@tasks_bp.patch("/api/v1/tasks/<string:ident>")
@require_permissions("tasks:write")
def api_patch_task(ident: str):
    try:
        data = get_json_body()
        task = update_task(ident, data, g.current_user)
        return ok({"task": _serialize_kanban_task(task)}, message="Task updated.")
    except ValidationError as exc:
        return _task_err(exc)


@tasks_bp.delete("/api/v1/tasks/<string:ident>")
@require_permissions("tasks:write")
def api_delete_task(ident: str):
    try:
        code = delete_task(ident, g.current_user)
        return ok({"deleted_code": code}, message=f"Task {code} deleted.")
    except ValidationError as exc:
        return _task_err(exc)


@tasks_bp.get("/api/v1/tasks/<string:ident>/assignments")
@require_permissions("tasks:read")
def api_list_task_assignments(ident: str):
    try:
        items = list_task_assignments(ident, g.current_user)
        return ok({"assignments": items}, meta={"total": len(items)})
    except ValidationError as exc:
        return _task_err(exc)


@tasks_bp.post("/api/v1/tasks/<string:ident>/assignments")
@require_permissions("tasks:assign")
def api_assign_task(ident: str):
    try:
        data = get_json_body()
        require_fields(data, ["user_id"])
        assignment = assign_task_user(ident, int(data["user_id"]), g.current_user)
        return ok({"assignment": assignment.to_dict()}, message="Task assignee added.", status=201)
    except ValidationError as exc:
        return _task_err(exc)


@tasks_bp.delete("/api/v1/tasks/<string:ident>/assignments/<int:user_id>")
@require_permissions("tasks:assign")
def api_unassign_task(ident: str, user_id: int):
    try:
        unassign_task_user(ident, user_id, g.current_user)
        return ok({"unassigned_user_id": user_id}, message="Task assignee removed.")
    except ValidationError as exc:
        return _task_err(exc)
