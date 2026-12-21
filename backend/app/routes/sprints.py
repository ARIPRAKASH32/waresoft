"""Sprint planning, lifecycle activation, and completion metrics REST API routes."""

from flask import Blueprint, g

from backend.app.services.project_service import (
    complete_sprint,
    create_sprint,
    list_sprints,
    start_sprint,
    update_sprint,
)
from backend.app.utils.decorators import require_permissions
from backend.app.utils.responses import err, ok
from backend.app.utils.validation import ValidationError, get_json_body, require_fields

sprints_bp = Blueprint("sprints_api", __name__)


def _sp_err(exc: ValidationError):
    code_map = {403: "FORBIDDEN", 404: "NOT_FOUND", 409: "CONFLICT", 422: "VALIDATION_ERROR"}
    return err(code_map.get(exc.status, "BAD_REQUEST"), exc.message, exc.status, exc.details)


@sprints_bp.get("/api/v1/projects/<string:ident>/sprints")
@require_permissions("sprints:read")
def api_list_sprints(ident: str):
    try:
        items = list_sprints(ident, g.current_user)
        return ok({"sprints": items}, meta={"total": len(items)})
    except ValidationError as exc:
        return _sp_err(exc)


@sprints_bp.post("/api/v1/projects/<string:ident>/sprints")
@require_permissions("sprints:write")
def api_create_sprint(ident: str):
    try:
        data = get_json_body()
        require_fields(data, ["name"])
        sprint = create_sprint(ident, data, g.current_user)
        return ok({"sprint": sprint.to_dict()}, message="Sprint created.", status=201)
    except ValidationError as exc:
        return _sp_err(exc)


@sprints_bp.patch("/api/v1/sprints/<int:sprint_id>")
@require_permissions("sprints:write")
def api_patch_sprint(sprint_id: int):
    try:
        data = get_json_body()
        sprint = update_sprint(sprint_id, data, g.current_user)
        return ok({"sprint": sprint.to_dict()}, message="Sprint updated.")
    except ValidationError as exc:
        return _sp_err(exc)


@sprints_bp.post("/api/v1/sprints/<int:sprint_id>/start")
@require_permissions("sprints:manage")
def api_start_sprint(sprint_id: int):
    try:
        sprint = start_sprint(sprint_id, g.current_user)
        return ok({"sprint": sprint.to_dict()}, message=f"{sprint.name} started.")
    except ValidationError as exc:
        return _sp_err(exc)


@sprints_bp.post("/api/v1/sprints/<int:sprint_id>/complete")
@require_permissions("sprints:manage")
def api_complete_sprint(sprint_id: int):
    try:
        data = get_json_body(required=False)
        sprint, rolled_over = complete_sprint(sprint_id, data, g.current_user)
        return ok(
            {"sprint": sprint.to_dict(), "rolled_over_tasks": rolled_over},
            message=f"{sprint.name} completed.",
        )
    except ValidationError as exc:
        return _sp_err(exc)
