"""Project milestone REST API routes with automated project progress roll-up."""

from flask import Blueprint, g

from backend.app.services.project_service import (
    create_milestone,
    delete_milestone,
    list_milestones,
    update_milestone,
)
from backend.app.utils.decorators import require_permissions
from backend.app.utils.responses import err, ok
from backend.app.utils.validation import ValidationError, get_json_body, require_fields

milestones_bp = Blueprint("milestones_api", __name__)


def _ms_err(exc: ValidationError):
    code_map = {403: "FORBIDDEN", 404: "NOT_FOUND", 422: "VALIDATION_ERROR"}
    return err(code_map.get(exc.status, "BAD_REQUEST"), exc.message, exc.status, exc.details)


@milestones_bp.get("/api/v1/projects/<string:ident>/milestones")
@require_permissions("milestones:read")
def api_list_milestones(ident: str):
    try:
        items = list_milestones(ident, g.current_user)
        return ok({"milestones": items}, meta={"total": len(items)})
    except ValidationError as exc:
        return _ms_err(exc)


@milestones_bp.post("/api/v1/projects/<string:ident>/milestones")
@require_permissions("milestones:write")
def api_create_milestone(ident: str):
    try:
        data = get_json_body()
        require_fields(data, ["title"])
        milestone, project_progress = create_milestone(ident, data, g.current_user)
        return ok(
            {"milestone": milestone.to_dict(), "project_progress_pct": project_progress},
            message="Milestone created.",
            status=201,
        )
    except ValidationError as exc:
        return _ms_err(exc)


@milestones_bp.patch("/api/v1/milestones/<int:milestone_id>")
@require_permissions("milestones:write")
def api_patch_milestone(milestone_id: int):
    try:
        data = get_json_body()
        milestone, project_progress = update_milestone(milestone_id, data, g.current_user)
        return ok({"milestone": milestone.to_dict(), "project_progress_pct": project_progress}, message="Milestone updated.")
    except ValidationError as exc:
        return _ms_err(exc)


@milestones_bp.post("/api/v1/milestones/<int:milestone_id>/complete")
@require_permissions("milestones:write")
def api_complete_milestone(milestone_id: int):
    try:
        milestone, project_progress = update_milestone(milestone_id, {}, g.current_user, force_complete=True)
        return ok({"milestone": milestone.to_dict(), "project_progress_pct": project_progress}, message="Milestone completed.")
    except ValidationError as exc:
        return _ms_err(exc)


@milestones_bp.delete("/api/v1/milestones/<int:milestone_id>")
@require_permissions("milestones:write")
def api_delete_milestone(milestone_id: int):
    try:
        project_progress = delete_milestone(milestone_id, g.current_user)
        return ok({"deleted_id": milestone_id, "project_progress_pct": project_progress}, message="Milestone deleted.")
    except ValidationError as exc:
        return _ms_err(exc)
