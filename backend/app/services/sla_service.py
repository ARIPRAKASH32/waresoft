"""SLA deadline evaluation, breach sweep, and compliance analytics services."""

from datetime import datetime

from sqlalchemy import or_

from backend.app.extensions import db
from backend.app.models.auth import User
from backend.app.models.base import utcnow
from backend.app.models.clients import Client
from backend.app.models.operations import SupportTicket
from backend.app.services.client_service import is_client_scoped_only
from backend.app.services.maintenance_service import SLA_TARGET_HOURS, resolve_ticket_or_404
from backend.app.utils.security import record_audit_log


def _naive(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=None) if dt.tzinfo else dt


def evaluate_ticket_sla(ticket: SupportTicket, *, reference_time: datetime | None = None) -> dict:
    """Compute live SLA health, remaining time, response latency, and breach flag."""
    now = _naive(reference_time or utcnow())
    created = _naive(ticket.created_at) or now
    due = _naive(ticket.sla_due_at)
    responded = _naive(ticket.first_responded_at)
    resolved = _naive(ticket.resolved_at)

    is_closed = ticket.status in {"resolved", "closed"}
    if ticket.sla_breached:
        breached = True
    elif is_closed and resolved is not None:
        breached = resolved > due
    else:
        breached = now > due

    if is_closed:
        health_state = "breached" if breached else "met"
        remaining_seconds = 0
    elif breached:
        health_state = "breached"
        remaining_seconds = int((due - now).total_seconds())
    else:
        remaining_seconds = int((due - now).total_seconds())
        window_seconds = max(1, int(ticket.sla_target_hours or 1) * 3600)
        health_state = "at_risk" if remaining_seconds <= int(window_seconds * 0.25) else "on_track"

    first_response_mins = (
        round((responded - created).total_seconds() / 60.0, 2) if responded is not None else None
    )
    resolution_mins = (
        round((resolved - created).total_seconds() / 60.0, 2) if resolved is not None else None
    )

    return {
        "ticket_id": ticket.id,
        "ticket_code": ticket.ticket_code,
        "priority": ticket.priority,
        "sla_target_hours": ticket.sla_target_hours,
        "sla_due_at": ticket.sla_due_at.isoformat() if ticket.sla_due_at else None,
        "sla_breached": breached,
        "health_state": health_state,
        "remaining_seconds": remaining_seconds,
        "first_response_minutes": first_response_mins,
        "resolution_minutes": resolution_mins,
    }


def refresh_sla_breaches(*, reference_time: datetime | None = None, actor_id: int | None = None) -> int:
    """Persist sla_breached=True on unresolved tickets whose deadline has passed."""
    now = _naive(reference_time or utcnow())
    candidates = SupportTicket.query.filter(
        SupportTicket.sla_breached.is_(False),
        SupportTicket.status.notin_(["resolved", "closed"]),
    ).all()
    newly_breached = 0
    for ticket in candidates:
        due = _naive(ticket.sla_due_at)
        if due is not None and now > due:
            ticket.sla_breached = True
            newly_breached += 1
    if newly_breached > 0:
        record_audit_log(
            "sla.breaches_detected",
            "support_ticket",
            actor_id=actor_id,
            details={"newly_breached": newly_breached},
        )
    db.session.commit()
    return newly_breached


def compute_sla_metrics(
    actor: User,
    *,
    project_id: int | None = None,
    reference_time: datetime | None = None,
) -> dict:
    """Compute overall and per-priority SLA compliance metrics scoped to the actor."""
    query = SupportTicket.query
    if is_client_scoped_only(actor):
        query = query.join(Client, Client.id == SupportTicket.client_id).filter(
            or_(Client.user_id == actor.id, SupportTicket.requester_id == actor.id)
        )
    if project_id is not None:
        query = query.filter(SupportTicket.project_id == project_id)

    tickets = query.order_by(SupportTicket.sla_due_at.asc()).all()
    evaluations = [evaluate_ticket_sla(t, reference_time=reference_time) for t in tickets]

    total = len(tickets)
    breached_items = [e for e in evaluations if e["sla_breached"]]
    at_risk_items = [e for e in evaluations if e["health_state"] == "at_risk"]
    open_count = sum(1 for t in tickets if t.status not in {"resolved", "closed"})
    resolved_count = total - open_count

    compliance_pct = round(((total - len(breached_items)) / total) * 100.0, 2) if total else 100.0

    resp_mins = [e["first_response_minutes"] for e in evaluations if e["first_response_minutes"] is not None]
    res_mins = [e["resolution_minutes"] for e in evaluations if e["resolution_minutes"] is not None]

    by_priority: dict[str, dict] = {}
    for prio, hours in SLA_TARGET_HOURS.items():
        subset = [e for e in evaluations if e["priority"] == prio]
        by_priority[prio] = {
            "target_hours": hours,
            "total": len(subset),
            "breached": sum(1 for e in subset if e["sla_breached"]),
        }

    return {
        "total_tickets": total,
        "open_tickets": open_count,
        "resolved_tickets": resolved_count,
        "breached_count": len(breached_items),
        "at_risk_count": len(at_risk_items),
        "within_sla_count": total - len(breached_items),
        "sla_compliance_pct": compliance_pct,
        "avg_first_response_minutes": round(sum(resp_mins) / len(resp_mins), 2) if resp_mins else 0.0,
        "avg_resolution_minutes": round(sum(res_mins) / len(res_mins), 2) if res_mins else 0.0,
        "by_priority": by_priority,
        "breached_tickets": breached_items,
        "at_risk_tickets": at_risk_items,
    }


def get_ticket_sla_detail(ident: int | str, actor: User) -> dict:
    ticket = resolve_ticket_or_404(ident, actor=actor)
    return evaluate_ticket_sla(ticket)
