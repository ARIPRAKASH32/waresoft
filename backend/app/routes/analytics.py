"""Executive analytics, sprint velocity, financial reporting, and audit log API routes."""

from flask import Blueprint, g, request

from backend.app.services.analytics_service import (
    get_finance_report,
    get_platform_overview,
    get_velocity_report,
    list_audit_logs,
)
from backend.app.utils.decorators import require_permissions
from backend.app.utils.responses import ok
from backend.app.utils.validation import parse_pagination

analytics_bp = Blueprint("analytics_api", __name__)


@analytics_bp.get("/api/v1/analytics/overview")
@require_permissions("analytics:read")
def api_analytics_overview():
    return ok({"overview": get_platform_overview(g.current_user)})


@analytics_bp.get("/api/v1/analytics/velocity")
@require_permissions("analytics:read")
def api_analytics_velocity():
    pid_raw = request.args.get("project_id")
    project_id = int(pid_raw) if pid_raw and pid_raw.isdigit() else None
    return ok({"velocity": get_velocity_report(project_id=project_id)})


@analytics_bp.get("/api/v1/analytics/finance")
@require_permissions("analytics:read", "invoices:read")
def api_analytics_finance():
    pid_raw = request.args.get("project_id")
    cid_raw = request.args.get("client_id")
    return ok(
        {
            "finance": get_finance_report(
                project_id=int(pid_raw) if pid_raw and pid_raw.isdigit() else None,
                client_id=int(cid_raw) if cid_raw and cid_raw.isdigit() else None,
            )
        }
    )


@analytics_bp.get("/api/v1/audit-logs")
@require_permissions("audit:read")
def api_audit_logs():
    page, per_page = parse_pagination(default_per_page=30)
    actor_raw = request.args.get("actor_id")
    items, meta = list_audit_logs(
        action=request.args.get("action", ""),
        resource_type=request.args.get("resource_type", ""),
        actor_id=int(actor_raw) if actor_raw and actor_raw.isdigit() else None,
        page=page,
        per_page=per_page,
    )
    return ok({"audit_logs": items}, meta=meta)
