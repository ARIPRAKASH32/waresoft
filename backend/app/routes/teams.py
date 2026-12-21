"""Engineering squad and team capacity REST API routes."""

from flask import Blueprint, g, request

from backend.app.services.team_service import (
    add_team_member,
    create_team,
    get_team_or_404,
    list_teams,
    remove_team_member,
    serialize_team,
    update_team,
)
from backend.app.utils.decorators import require_permissions
from backend.app.utils.responses import err, ok
from backend.app.utils.validation import ValidationError, get_json_body, parse_pagination, require_fields

teams_bp = Blueprint("teams_api", __name__)


def _tm_err(exc: ValidationError):
    code_map = {403: "FORBIDDEN", 404: "NOT_FOUND", 409: "CONFLICT", 422: "VALIDATION_ERROR"}
    return err(code_map.get(exc.status, "BAD_REQUEST"), exc.message, exc.status, exc.details)


@teams_bp.get("/api/v1/teams")
@require_permissions("teams:read")
def api_list_teams():
    page, per_page = parse_pagination()
    items, meta = list_teams(search=request.args.get("q", ""), page=page, per_page=per_page)
    return ok({"teams": items}, meta=meta)


@teams_bp.post("/api/v1/teams")
@require_permissions("teams:manage")
def api_create_team():
    try:
        data = get_json_body()
        require_fields(data, ["name"])
        team = create_team(data, g.current_user)
        return ok({"team": serialize_team(team)}, message="Team created.", status=201)
    except ValidationError as exc:
        return _tm_err(exc)


@teams_bp.get("/api/v1/teams/<int:team_id>")
@require_permissions("teams:read")
def api_get_team(team_id: int):
    try:
        team = get_team_or_404(team_id)
        return ok({"team": serialize_team(team)})
    except ValidationError as exc:
        return _tm_err(exc)


@teams_bp.patch("/api/v1/teams/<int:team_id>")
@require_permissions("teams:manage")
def api_patch_team(team_id: int):
    try:
        data = get_json_body()
        team = update_team(team_id, data, g.current_user)
        return ok({"team": serialize_team(team)}, message="Team updated.")
    except ValidationError as exc:
        return _tm_err(exc)


@teams_bp.post("/api/v1/teams/<int:team_id>/members")
@require_permissions("teams:manage")
def api_add_team_member(team_id: int):
    try:
        data = get_json_body()
        require_fields(data, ["user_id"])
        member = add_team_member(team_id, data, g.current_user)
        return ok({"member": member.to_dict()}, message="Member added to team.", status=201)
    except ValidationError as exc:
        return _tm_err(exc)


@teams_bp.delete("/api/v1/teams/<int:team_id>/members/<int:user_id>")
@require_permissions("teams:manage")
def api_remove_team_member(team_id: int, user_id: int):
    try:
        remove_team_member(team_id, user_id, g.current_user)
        return ok({"removed_user_id": user_id}, message="Member removed from team.")
    except ValidationError as exc:
        return _tm_err(exc)
