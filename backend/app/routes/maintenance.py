"""Maintenance support ticket and comment REST API routes."""

from flask import Blueprint, g, request

from backend.app.services.maintenance_service import (
    add_ticket_comment,
    create_ticket,
    get_ticket_with_scoped_comments,
    list_tickets,
    update_ticket,
)
from backend.app.utils.decorators import require_permissions
from backend.app.utils.responses import err, ok
from backend.app.utils.validation import ValidationError, get_json_body, parse_pagination, require_fields

maintenance_bp = Blueprint("maintenance_api", __name__)


def _mt_err(exc: ValidationError):
    code_map = {403: "FORBIDDEN", 404: "NOT_FOUND", 422: "VALIDATION_ERROR"}
    return err(code_map.get(exc.status, "BAD_REQUEST"), exc.message, exc.status, exc.details)


@maintenance_bp.get("/api/v1/tickets")
@require_permissions("tickets:read")
def api_list_tickets():
    page, per_page = parse_pagination()
    pid_raw = request.args.get("project_id")
    items, meta = list_tickets(
        g.current_user,
        project_id=int(pid_raw) if pid_raw and pid_raw.isdigit() else None,
        status=request.args.get("status", ""),
        priority=request.args.get("priority", ""),
        search=request.args.get("q", ""),
        page=page,
        per_page=per_page,
    )
    return ok({"tickets": items}, meta=meta)


@maintenance_bp.post("/api/v1/tickets")
@require_permissions("tickets:write")
def api_create_ticket():
    try:
        data = get_json_body()
        require_fields(data, ["project_id", "subject", "description"])
        ticket = create_ticket(data, g.current_user)
        return ok({"ticket": ticket.to_dict()}, message=f"Ticket {ticket.ticket_code} opened.", status=201)
    except ValidationError as exc:
        return _mt_err(exc)


@maintenance_bp.get("/api/v1/tickets/<string:ident>")
@require_permissions("tickets:read")
def api_get_ticket(ident: str):
    try:
        payload = get_ticket_with_scoped_comments(ident, g.current_user)
        return ok({"ticket": payload})
    except ValidationError as exc:
        return _mt_err(exc)


@maintenance_bp.patch("/api/v1/tickets/<string:ident>")
@require_permissions("tickets:write")
def api_patch_ticket(ident: str):
    try:
        data = get_json_body()
        ticket = update_ticket(ident, data, g.current_user)
        return ok({"ticket": ticket.to_dict()}, message="Ticket updated.")
    except ValidationError as exc:
        return _mt_err(exc)


@maintenance_bp.post("/api/v1/tickets/<string:ident>/comments")
@require_permissions("tickets:write")
def api_add_ticket_comment(ident: str):
    try:
        data = get_json_body()
        require_fields(data, ["body"])
        comment = add_ticket_comment(ident, data, g.current_user)
        return ok({"comment": comment.to_dict()}, message="Comment posted.", status=201)
    except ValidationError as exc:
        return _mt_err(exc)
