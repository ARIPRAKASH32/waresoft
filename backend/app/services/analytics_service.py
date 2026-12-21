"""Executive KPI aggregation, sprint velocity, financial reporting, and audit log queries."""

from sqlalchemy import func

from backend.app.extensions import db
from backend.app.models.auth import User
from backend.app.models.clients import Client, ClientRequirement
from backend.app.models.commercial import Proposal, Quotation
from backend.app.models.delivery import Project, Sprint, Task
from backend.app.models.engineering import Bug
from backend.app.models.finance_alerts import AuditLog, Invoice, Payment
from backend.app.models.operations import Deployment, SupportTicket
from backend.app.services.sla_service import compute_sla_metrics
from backend.app.utils.validation import paginate_query


def get_platform_overview(actor: User) -> dict:
    """Aggregate platform-wide operational, engineering, SLA, and financial KPIs."""
    sla = compute_sla_metrics(actor)
    billed_cents = int(
        db.session.query(func.coalesce(func.sum(Invoice.total_cents), 0))
        .filter(Invoice.status != "void")
        .scalar()
        or 0
    )
    collected_cents = int(
        db.session.query(func.coalesce(func.sum(Payment.amount_cents), 0))
        .filter(Payment.status == "succeeded")
        .scalar()
        or 0
    )

    return {
        "clients": {
            "total": Client.query.count(),
            "active": Client.query.filter_by(status="active").count(),
            "requirements_total": ClientRequirement.query.count(),
        },
        "delivery": {
            "projects_total": Project.query.count(),
            "projects_active": Project.query.filter_by(status="active").count(),
            "tasks_total": Task.query.count(),
            "tasks_completed": Task.query.filter_by(status="completed").count(),
        },
        "quality_and_ops": {
            "open_bugs": Bug.query.filter(Bug.status.notin_(["resolved", "verified", "closed"])).count(),
            "critical_bugs": Bug.query.filter(
                Bug.severity == "critical",
                Bug.status.notin_(["resolved", "verified", "closed"]),
            ).count(),
            "deployments_healthy": Deployment.query.filter_by(status="healthy").count(),
            "open_tickets": SupportTicket.query.filter(
                SupportTicket.status.notin_(["resolved", "closed"])
            ).count(),
            "sla_compliance_pct": sla["sla_compliance_pct"],
        },
        "finance": {
            "billed_cents": billed_cents,
            "collected_cents": collected_cents,
            "outstanding_cents": max(0, billed_cents - collected_cents),
        },
    }


def get_velocity_report(*, project_id: int | None = None) -> dict:
    """Compute sprint-over-sprint committed vs completed story point velocity."""
    query = Sprint.query
    if project_id is not None:
        query = query.filter(Sprint.project_id == project_id)
    sprints = query.order_by(Sprint.id.asc()).all()

    series = []
    completed_velocities = []
    for sp in sprints:
        tasks = Task.query.filter_by(sprint_id=sp.id).all()
        committed = sum(t.story_points for t in tasks) if tasks else sp.committed_points
        completed = (
            sum(t.story_points for t in tasks if t.status == "completed") if tasks else sp.completed_points
        )
        completion_pct = round((completed / committed) * 100, 1) if committed else 0.0
        if sp.status == "completed":
            completed_velocities.append(completed)
        series.append(
            {
                "sprint_id": sp.id,
                "project_id": sp.project_id,
                "name": sp.name,
                "status": sp.status,
                "committed_points": committed,
                "completed_points": completed,
                "completion_pct": completion_pct,
            }
        )

    avg_velocity = (
        round(sum(completed_velocities) / len(completed_velocities), 2) if completed_velocities else 0.0
    )
    return {"sprints": series, "average_completed_velocity": avg_velocity}


def get_finance_report(*, project_id: int | None = None, client_id: int | None = None) -> dict:
    """Aggregate commercial quotation pipeline alongside invoice & payment collection."""
    inv_query = Invoice.query.filter(Invoice.status != "void")
    if project_id is not None:
        inv_query = inv_query.filter(Invoice.project_id == project_id)
    if client_id is not None:
        inv_query = inv_query.filter(Invoice.client_id == client_id)

    invoices = inv_query.all()
    billed_cents = sum(inv.total_cents for inv in invoices)
    collected_cents = sum(inv.paid_cents for inv in invoices)

    qt_query = Quotation.query
    if client_id is not None:
        qt_query = qt_query.filter(Quotation.client_id == client_id)
    quotations = qt_query.all()

    by_status: dict[str, int] = {}
    for inv in invoices:
        by_status[inv.status] = by_status.get(inv.status, 0) + inv.total_cents

    return {
        "quotations_count": len(quotations),
        "quoted_total_cents": sum(q.total_cents for q in quotations),
        "approved_proposals_count": Proposal.query.filter_by(status="approved").count(),
        "invoices_count": len(invoices),
        "billed_cents": billed_cents,
        "collected_cents": collected_cents,
        "outstanding_cents": max(0, billed_cents - collected_cents),
        "by_invoice_status_cents": by_status,
    }


def list_audit_logs(
    *,
    action: str = "",
    resource_type: str = "",
    actor_id: int | None = None,
    page: int = 1,
    per_page: int = 30,
) -> tuple[list[dict], dict]:
    """Query immutable security audit records with optional filters and pagination."""
    query = AuditLog.query
    if action:
        query = query.filter(AuditLog.action.ilike(f"%{action.strip()}%"))
    if resource_type:
        query = query.filter(AuditLog.resource_type == resource_type.strip().lower())
    if actor_id is not None:
        query = query.filter(AuditLog.actor_id == actor_id)
    query = query.order_by(AuditLog.id.desc())
    return paginate_query(query, page, per_page, lambda log: log.to_dict())
