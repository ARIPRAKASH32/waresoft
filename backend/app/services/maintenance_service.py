"""Maintenance support ticket workflow, SLA target initialization, and comment redaction."""

from datetime import timedelta

from sqlalchemy import or_

from backend.app.extensions import db
from backend.app.models.auth import User
from backend.app.models.base import utcnow
from backend.app.models.clients import Client
from backend.app.models.operations import SupportTicket, TicketComment
from backend.app.services.client_service import is_client_scoped_only
from backend.app.services.project_service import resolve_project_or_404
from backend.app.services.rbac_service import user_has_permissions
from backend.app.utils.security import record_audit_log
from backend.app.utils.validation import ValidationError, clean_str, normalize_enum, paginate_query

SLA_TARGET_HOURS = {"P1": 4, "P2": 8, "P3": 24}
TICKET_PRIORITIES = {"p1", "p2", "p3"}
TICKET_STATUSES = {"open", "triaged", "in_progress", "waiting_client", "resolved", "closed"}


def _next_ticket_code() -> str:
    last = SupportTicket.query.order_by(SupportTicket.id.desc()).first()
    num = 3001 if last is None else 3001 + last.id
    candidate = f"INC-{num}"
    while SupportTicket.query.filter_by(ticket_code=candidate).first() is not None:
        num += 1
        candidate = f"INC-{num}"
    return candidate


def resolve_ticket_or_404(ident: int | str, actor: User | None = None) -> SupportTicket:
    raw = str(ident).strip()
    ticket = (
        db.session.get(SupportTicket, int(raw))
        if raw.isdigit()
        else SupportTicket.query.filter(SupportTicket.ticket_code.ilike(raw)).first()
    )
    if ticket is None:
        raise ValidationError("Support ticket not found", status=404)

    if actor is not None and is_client_scoped_only(actor):
        client_obj = db.session.get(Client, ticket.client_id)
        if ticket.requester_id != actor.id and (client_obj is None or client_obj.user_id != actor.id):
            raise ValidationError("Access to another client's support ticket is forbidden", status=403)
    return ticket


def list_tickets(
    actor: User,
    *,
    project_id: int | None = None,
    status: str = "",
    priority: str = "",
    search: str = "",
    page: int = 1,
    per_page: int = 20,
) -> tuple[list[dict], dict]:
    query = SupportTicket.query
    if is_client_scoped_only(actor):
        query = query.join(Client, Client.id == SupportTicket.client_id).filter(
            or_(Client.user_id == actor.id, SupportTicket.requester_id == actor.id)
        )
    if project_id is not None:
        query = query.filter(SupportTicket.project_id == project_id)
    if status:
        query = query.filter(SupportTicket.status == status.strip().lower())
    if priority:
        query = query.filter(SupportTicket.priority == priority.strip().upper())
    if search:
        pattern = f"%{search.strip()}%"
        query = query.filter(or_(SupportTicket.ticket_code.ilike(pattern), SupportTicket.subject.ilike(pattern)))
    query = query.order_by(SupportTicket.id.desc())
    return paginate_query(query, page, per_page, lambda t: t.to_dict())


def create_ticket(data: dict, actor: User) -> SupportTicket:
    project_id = data.get("project_id")
    if project_id is None:
        raise ValidationError("project_id is required", status=422)
    proj = resolve_project_or_404(int(project_id), actor=actor)

    subject = clean_str(data.get("subject"), 200)
    description = str(data.get("description") or "").strip()
    if not subject or len(description) < 5:
        raise ValidationError("subject and description (min 5 chars) are required", status=422)

    prio_norm = normalize_enum(data.get("priority"), TICKET_PRIORITIES, "priority", default="p2").upper()
    target_hours = SLA_TARGET_HOURS[prio_norm]
    now = utcnow()

    ticket = SupportTicket(
        ticket_code=_next_ticket_code(),
        project_id=proj.id,
        client_id=proj.client_id,
        requester_id=actor.id,
        subject=subject,
        description=description,
        priority=prio_norm,
        sla_target_hours=target_hours,
        sla_due_at=now + timedelta(hours=target_hours),
        sla_breached=False,
        status="open",
    )
    db.session.add(ticket)
    db.session.flush()
    record_audit_log(
        "ticket.created",
        "support_ticket",
        ticket.id,
        actor_id=actor.id,
        details={"ticket_code": ticket.ticket_code, "priority": prio_norm, "sla_target_hours": target_hours},
    )
    db.session.commit()
    return ticket


def get_ticket_with_scoped_comments(ident: int | str, actor: User) -> dict:
    ticket = resolve_ticket_or_404(ident, actor=actor)
    can_view_internal = user_has_permissions(actor, ("tickets:internal",))
    comments = [
        c.to_dict()
        for c in TicketComment.query.filter_by(ticket_id=ticket.id).order_by(TicketComment.id.asc()).all()
        if can_view_internal or not c.is_internal
    ]
    payload = ticket.to_dict()
    payload["comments"] = comments
    return payload


def update_ticket(ident: int | str, data: dict, actor: User) -> SupportTicket:
    ticket = resolve_ticket_or_404(ident, actor=actor)
    if is_client_scoped_only(actor):
        if "status" in data and str(data["status"]).strip().lower() not in {"closed", "open"}:
            raise ValidationError("Clients can only close or reopen their support tickets", status=403)
    if "assignee_id" in data:
        if data["assignee_id"] is None:
            ticket.assignee_id = None
        else:
            if db.session.get(User, int(data["assignee_id"])) is None:
                raise ValidationError("Referenced assignee_id not found", status=404)
            ticket.assignee_id = int(data["assignee_id"])
    if "priority" in data and not is_client_scoped_only(actor):
        prio = normalize_enum(data.get("priority"), TICKET_PRIORITIES, "priority", default=ticket.priority.lower()).upper()
        ticket.priority = prio
        ticket.sla_target_hours = SLA_TARGET_HOURS[prio]
    if "status" in data:
        new_status = normalize_enum(data.get("status"), TICKET_STATUSES, "status", default=ticket.status)
        ticket.status = new_status
        now = utcnow()
        if new_status in {"resolved", "closed"} and ticket.resolved_at is None:
            ticket.resolved_at = now
            due = ticket.sla_due_at
            due_naive = due.replace(tzinfo=None) if due.tzinfo else due
            now_naive = now.replace(tzinfo=None) if now.tzinfo else now
            if now_naive > due_naive:
                ticket.sla_breached = True

    record_audit_log("ticket.updated", "support_ticket", ticket.id, actor_id=actor.id, details={"status": ticket.status})
    db.session.commit()
    return ticket


def add_ticket_comment(ident: int | str, data: dict, actor: User) -> TicketComment:
    ticket = resolve_ticket_or_404(ident, actor=actor)
    body = str(data.get("body") or "").strip()
    if not body:
        raise ValidationError("Comment body cannot be empty", status=422)

    is_internal = bool(data.get("is_internal", False))
    if is_internal and not user_has_permissions(actor, ("tickets:internal",)):
        raise ValidationError("Insufficient permission to post internal ticket notes", status=403)

    comment = TicketComment(
        ticket_id=ticket.id,
        author_id=actor.id,
        body=body,
        is_internal=is_internal,
    )
    db.session.add(comment)
    if not is_internal and not is_client_scoped_only(actor) and ticket.first_responded_at is None:
        ticket.first_responded_at = utcnow()

    record_audit_log(
        "ticket.comment_added",
        "support_ticket",
        ticket.id,
        actor_id=actor.id,
        details={"is_internal": is_internal},
    )
    db.session.commit()
    return comment
