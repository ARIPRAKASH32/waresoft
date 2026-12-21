"""Invoice generation, server-side line-item math, and idempotent payment reconciliation."""

from datetime import date, timedelta

from sqlalchemy import or_

from backend.app.extensions import db
from backend.app.models.auth import User
from backend.app.models.base import utcnow
from backend.app.models.clients import Client
from backend.app.models.delivery import Milestone
from backend.app.models.finance_alerts import Invoice, InvoiceItem, Notification, Payment
from backend.app.services.client_service import is_client_scoped_only
from backend.app.services.project_service import resolve_project_or_404
from backend.app.utils.security import record_audit_log
from backend.app.utils.validation import ValidationError, clean_str, normalize_enum, paginate_query

INVOICE_STATUSES = {"draft", "issued", "partial", "paid", "overdue", "void"}
PAYMENT_METHODS = {"bank_transfer", "card", "ach", "wire", "upi"}


def _next_invoice_number() -> str:
    last = Invoice.query.order_by(Invoice.id.desc()).first()
    num = 2041 if last is None else 2041 + last.id
    candidate = f"INV-{num}"
    while Invoice.query.filter_by(invoice_number=candidate).first() is not None:
        num += 1
        candidate = f"INV-{num}"
    return candidate


def _next_payment_ref() -> str:
    last = Payment.query.order_by(Payment.id.desc()).first()
    num = 9001 if last is None else 9001 + last.id
    candidate = f"PAY-{num}"
    while Payment.query.filter_by(payment_ref=candidate).first() is not None:
        num += 1
        candidate = f"PAY-{num}"
    return candidate


def resolve_invoice_or_404(ident: int | str, actor: User | None = None) -> Invoice:
    raw = str(ident).strip()
    inv = (
        db.session.get(Invoice, int(raw))
        if raw.isdigit()
        else Invoice.query.filter(Invoice.invoice_number.ilike(raw)).first()
    )
    if inv is None:
        raise ValidationError("Invoice not found", status=404)

    if actor is not None and is_client_scoped_only(actor):
        client_obj = db.session.get(Client, inv.client_id)
        if client_obj is None or client_obj.user_id != actor.id:
            raise ValidationError("Access to another client's invoice is forbidden", status=403)
    return inv


def list_invoices(
    actor: User,
    *,
    project_id: int | None = None,
    client_id: int | None = None,
    status: str = "",
    search: str = "",
    page: int = 1,
    per_page: int = 20,
) -> tuple[list[dict], dict]:
    query = Invoice.query
    if is_client_scoped_only(actor):
        query = query.join(Client, Client.id == Invoice.client_id).filter(Client.user_id == actor.id)
    if project_id is not None:
        query = query.filter(Invoice.project_id == project_id)
    if client_id is not None:
        query = query.filter(Invoice.client_id == client_id)
    if status:
        query = query.filter(Invoice.status == status.strip().lower())
    if search:
        query = query.filter(or_(Invoice.invoice_number.ilike(f"%{search.strip()}%")))
    query = query.order_by(Invoice.id.desc())
    return paginate_query(query, page, per_page, lambda inv: inv.to_dict())


def create_invoice(data: dict, actor: User) -> Invoice:
    project_id = data.get("project_id")
    if project_id is None:
        raise ValidationError("project_id is required", status=422)
    proj = resolve_project_or_404(int(project_id), actor=None)

    milestone_id = data.get("milestone_id")
    if milestone_id is not None:
        ms = db.session.get(Milestone, int(milestone_id))
        if ms is None or ms.project_id != proj.id:
            raise ValidationError("milestone_id does not belong to target project", status=422)
        milestone_id = ms.id

    today = date.today()
    try:
        issue_dt = date.fromisoformat(str(data["issue_date"])) if data.get("issue_date") else today
        due_dt = (
            date.fromisoformat(str(data["due_date"])) if data.get("due_date") else issue_dt + timedelta(days=30)
        )
    except ValueError as exc:
        raise ValidationError("issue_date and due_date must be YYYY-MM-DD", status=422) from exc

    if due_dt < issue_dt:
        raise ValidationError("due_date cannot precede issue_date", status=422)

    raw_items = data.get("items") or []
    if not isinstance(raw_items, list) or not raw_items:
        raise ValidationError("Invoice must contain at least one line item", status=422)

    tax_rate_bps = int(data.get("tax_rate_bps", 0))
    if tax_rate_bps < 0 or tax_rate_bps > 5000:
        raise ValidationError("tax_rate_bps must be between 0 and 5000", status=422)

    inv = Invoice(
        invoice_number=_next_invoice_number(),
        project_id=proj.id,
        client_id=proj.client_id,
        milestone_id=milestone_id,
        issue_date=issue_dt,
        due_date=due_dt,
        status=normalize_enum(data.get("status"), INVOICE_STATUSES, "status", default="issued"),
    )
    db.session.add(inv)
    db.session.flush()

    subtotal = 0
    for raw in raw_items:
        desc = clean_str(raw.get("description"), 220)
        if not desc:
            raise ValidationError("Invoice item description is required", status=422)
        qty = int(raw.get("quantity", 1))
        unit_price_cents = int(raw.get("unit_price_cents", 0))
        if qty <= 0 or unit_price_cents < 0:
            raise ValidationError("quantity must be positive and unit_price_cents non-negative", status=422)
        line_total = qty * unit_price_cents
        subtotal += line_total
        inv.items.append(
            InvoiceItem(
                description=desc,
                quantity=qty,
                unit_price_cents=unit_price_cents,
                line_total_cents=line_total,
            )
        )

    inv.subtotal_cents = subtotal
    inv.tax_cents = (subtotal * tax_rate_bps) // 10000
    inv.total_cents = inv.subtotal_cents + inv.tax_cents

    record_audit_log(
        "invoice.created",
        "invoice",
        inv.id,
        actor_id=actor.id,
        details={"invoice_number": inv.invoice_number, "total_cents": inv.total_cents},
    )
    db.session.commit()
    return inv


def update_invoice(ident: int | str, data: dict, actor: User) -> Invoice:
    inv = resolve_invoice_or_404(ident, actor=None)
    if "status" in data:
        inv.status = normalize_enum(data.get("status"), INVOICE_STATUSES, "status", default=inv.status)
    if "due_date" in data:
        try:
            due_dt = date.fromisoformat(str(data["due_date"]))
        except ValueError as exc:
            raise ValidationError("due_date must be YYYY-MM-DD", status=422) from exc
        if due_dt < inv.issue_date:
            raise ValidationError("due_date cannot precede issue_date", status=422)
        inv.due_date = due_dt
    record_audit_log("invoice.updated", "invoice", inv.id, actor_id=actor.id, details={"status": inv.status})
    db.session.commit()
    return inv


def list_payments(
    actor: User,
    *,
    invoice_id: int | None = None,
    page: int = 1,
    per_page: int = 20,
) -> tuple[list[dict], dict]:
    query = Payment.query
    if is_client_scoped_only(actor):
        query = (
            query.join(Invoice, Invoice.id == Payment.invoice_id)
            .join(Client, Client.id == Invoice.client_id)
            .filter(Client.user_id == actor.id)
        )
    if invoice_id is not None:
        query = query.filter(Payment.invoice_id == invoice_id)
    query = query.order_by(Payment.id.desc())
    return paginate_query(query, page, per_page, lambda p: p.to_dict())


def record_payment(ident: int | str, data: dict, actor: User) -> tuple[Payment, Invoice]:
    """Record an idempotent payment settlement and transition invoice paid status."""
    inv = resolve_invoice_or_404(ident, actor=None)
    if inv.status == "void":
        raise ValidationError("Cannot apply payments to a voided invoice", status=409)
    if inv.status == "paid":
        raise ValidationError(f"Invoice {inv.invoice_number} is already fully paid", status=409)

    tx_ref = clean_str(data.get("transaction_ref"), 120)
    if not tx_ref:
        raise ValidationError("transaction_ref is required for payment idempotency", status=422)
    if Payment.query.filter_by(transaction_ref=tx_ref).first() is not None:
        raise ValidationError(f"Duplicate transaction_ref '{tx_ref}'", status=409)

    amount_cents = int(data.get("amount_cents") or 0)
    if amount_cents <= 0:
        raise ValidationError("amount_cents must be a positive integer", status=422)

    remaining = inv.total_cents - inv.paid_cents
    if amount_cents > remaining:
        raise ValidationError(
            f"Payment exceeds remaining invoice balance ({remaining} cents)",
            status=422,
            details={"remaining_cents": remaining},
        )

    method = normalize_enum(data.get("method"), PAYMENT_METHODS, "method", default="bank_transfer")
    payment = Payment(
        payment_ref=_next_payment_ref(),
        invoice_id=inv.id,
        recorded_by=actor.id,
        amount_cents=amount_cents,
        method=method,
        transaction_ref=tx_ref,
        status="succeeded",
        paid_at=utcnow(),
    )
    db.session.add(payment)
    db.session.flush()
    db.session.refresh(inv)

    if inv.paid_cents >= inv.total_cents:
        inv.status = "paid"
        client_obj = db.session.get(Client, inv.client_id)
        if client_obj and client_obj.user_id:
            db.session.add(
                Notification(
                    user_id=client_obj.user_id,
                    category="billing",
                    title=f"Invoice {inv.invoice_number} Paid",
                    message=f"Payment {payment.payment_ref} settled invoice {inv.invoice_number} in full.",
                    link_url=f"/billing/{inv.id}",
                )
            )
    elif inv.paid_cents > 0:
        inv.status = "partial"

    record_audit_log(
        "payment.recorded",
        "payment",
        payment.id,
        actor_id=actor.id,
        details={"invoice_number": inv.invoice_number, "amount_cents": amount_cents, "invoice_status": inv.status},
    )
    db.session.commit()
    return payment, inv
