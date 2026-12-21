"""SLA compliance reporting and breach sweep REST API routes."""

from flask import Blueprint, g, request

from backend.app.services.sla_service import (
    compute_sla_metrics,
    get_ticket_sla_detail,
    refresh_sla_breaches,
)
from backend.app.utils.decorators import require_permissions
from backend.app.utils.responses import err, ok
from backend.app.utils.validation import ValidationError

sla_bp = Blueprint("sla_api", __name__)


@sla_bp.get("/api/v1/sla/metrics")
@require_permissions("sla:read")
def api_sla_metrics():
    pid_raw = request.args.get("project_id")
    project_id = int(pid_raw) if pid_raw and pid_raw.isdigit() else None
    metrics = compute_sla_metrics(g.current_user, project_id=project_id)
    return ok({"sla": metrics})


@sla_bp.post("/api/v1/sla/evaluate")
@require_permissions("tickets:write")
def api_evaluate_sla_breaches():
    newly_breached = refresh_sla_breaches(actor_id=g.current_user.id)
    metrics = compute_sla_metrics(g.current_user)
    return ok(
        {"newly_breached": newly_breached, "sla": metrics},
        message="SLA breach evaluation complete.",
    )


@sla_bp.get("/api/v1/tickets/<string:ident>/sla")
@require_permissions("sla:read")
def api_ticket_sla_detail(ident: str):
    try:
        detail = get_ticket_sla_detail(ident, g.current_user)
        return ok({"sla": detail})
    except ValidationError as exc:
        code = "FORBIDDEN" if exc.status == 403 else "NOT_FOUND"
        return err(code, exc.message, exc.status, exc.details)
