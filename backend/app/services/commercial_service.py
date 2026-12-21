"""Commercial quotation builder and server-side financial line-item calculation."""

from datetime import date

from sqlalchemy import or_

from backend.app.extensions import db
from backend.app.models.auth import User
from backend.app.models.clients import Client, ClientRequirement
from backend.app.models.commercial import Quotation, QuotationItem
from backend.app.services.client_service import is_client_scoped_only
from backend.app.utils.security import record_audit_log
from backend.app.utils.validation import ValidationError, clean_str, normalize_enum, paginate_query

QUOTATION_STATUSES = {"draft", "sent", "approved", "rejected", "expired"}


def _next_quote_number() -> str:
    last = Quotation.query.order_by(Quotation.id.desc()).first()
    num = 1041 if last is None else 1041 + last.id
    candidate = f"QT-{num}"
    while Quotation.query.filter_by(quote_number=candidate).first() is not None:
        num += 1
        candidate = f"QT-{num}"
    return candidate


def _enforce_quotation_scope(quote: Quotation, actor: User | None) -> None:
    if actor is not None and is_client_scoped_only(actor):
        client_obj = db.session.get(Client, quote.client_id)
        if client_obj is None or client_obj.user_id != actor.id:
            raise ValidationError("Access to another client's quotation is forbidden", status=403)


def resolve_quotation_or_404(ident: int | str, actor: User | None = None) -> Quotation:
    raw = str(ident).strip()
    if raw.isdigit():
        quote = db.session.get(Quotation, int(raw))
    else:
        quote = Quotation.query.filter(Quotation.quote_number.ilike(raw)).first()
    if quote is None:
        raise ValidationError("Quotation not found", status=404)
    _enforce_quotation_scope(quote, actor)
    return quote


def recalculate_quotation_totals(quote: Quotation, tax_rate_bps: int | None = None) -> Quotation:
    """Recompute line-item and header subtotal/tax/total amounts exclusively server-side."""
    subtotal = 0
    for item in quote.items:
        item.line_total_cents = int(item.quantity) * int(item.unit_price_cents)
        subtotal += item.line_total_cents
    quote.subtotal_cents = subtotal
    if tax_rate_bps is not None:
        quote.tax_cents = (subtotal * int(tax_rate_bps)) // 10000
    quote.total_cents = quote.subtotal_cents + quote.tax_cents
    return quote


def _parse_item_payload(raw_item: dict) -> QuotationItem:
    if not isinstance(raw_item, dict):
        raise ValidationError("Each line item must be a JSON object", status=422)
    phase_name = clean_str(raw_item.get("phase_name"), 160)
    if not phase_name:
        raise ValidationError("Line item phase_name is required", status=422)

    try:
        qty = int(raw_item.get("quantity", 1))
        unit_price_cents = int(raw_item.get("unit_price_cents", 0))
    except (TypeError, ValueError) as exc:
        raise ValidationError("quantity and unit_price_cents must be integers", status=422) from exc

    if qty <= 0 or unit_price_cents < 0:
        raise ValidationError("quantity must be positive and unit_price_cents non-negative", status=422)

    return QuotationItem(
        phase_name=phase_name,
        sprint_estimate=clean_str(raw_item.get("sprint_estimate"), 64) or "Sprint 1",
        description=clean_str(raw_item.get("description"), 255),
        quantity=qty,
        unit_price_cents=unit_price_cents,
        line_total_cents=qty * unit_price_cents,
    )


def list_quotations(
    actor: User,
    *,
    client_id: int | None = None,
    status: str = "",
    search: str = "",
    page: int = 1,
    per_page: int = 20,
) -> tuple[list[dict], dict]:
    query = Quotation.query
    if is_client_scoped_only(actor):
        query = query.join(Client, Client.id == Quotation.client_id).filter(Client.user_id == actor.id)
    if client_id is not None:
        query = query.filter(Quotation.client_id == client_id)
    if status:
        query = query.filter(Quotation.status == status.strip().lower())
    if search:
        query = query.filter(or_(Quotation.quote_number.ilike(f"%{search.strip()}%")))
    query = query.order_by(Quotation.id.desc())
    return paginate_query(query, page, per_page, lambda q: q.to_dict())


def create_quotation(data: dict, actor: User) -> Quotation:
    """Create a commercial quotation linked to a client and optional requirement."""
    req_id = data.get("requirement_id")
    client_id = data.get("client_id")
    if req_id is not None:
        req = db.session.get(ClientRequirement, int(req_id))
        if req is None:
            raise ValidationError("Referenced requirement_id does not exist", status=404)
        client_id = client_id or req.client_id
    if client_id is None:
        raise ValidationError("client_id or requirement_id is required", status=422)

    client_obj = db.session.get(Client, int(client_id))
    if client_obj is None:
        raise ValidationError("Referenced client_id does not exist", status=404)

    valid_until = None
    if data.get("valid_until"):
        try:
            valid_until = date.fromisoformat(str(data["valid_until"]))
        except ValueError as exc:
            raise ValidationError("valid_until must be YYYY-MM-DD", status=422) from exc

    currency = clean_str(data.get("currency"), 8).upper() or "USD"
    status = normalize_enum(data.get("status"), QUOTATION_STATUSES, "status", default="draft")
    tax_rate_bps = int(data.get("tax_rate_bps", 0))
    if tax_rate_bps < 0 or tax_rate_bps > 5000:
        raise ValidationError("tax_rate_bps must be between 0 and 5000", status=422)

    quote = Quotation(
        quote_number=_next_quote_number(),
        requirement_id=int(req_id) if req_id is not None else None,
        client_id=client_obj.id,
        created_by=actor.id,
        currency=currency,
        valid_until=valid_until,
        status=status,
    )
    db.session.add(quote)
    db.session.flush()

    raw_items = data.get("items") or []
    if not isinstance(raw_items, list):
        raise ValidationError("items must be a list", status=422)
    for raw_item in raw_items:
        item = _parse_item_payload(raw_item)
        quote.items.append(item)

    recalculate_quotation_totals(quote, tax_rate_bps=tax_rate_bps)
    record_audit_log(
        "quotation.created",
        "quotation",
        quote.id,
        actor_id=actor.id,
        details={"quote_number": quote.quote_number, "total_cents": quote.total_cents},
    )
    db.session.commit()
    return quote


def update_quotation(ident: int | str, data: dict, actor: User) -> Quotation:
    quote = resolve_quotation_or_404(ident, actor=None)
    if "currency" in data:
        quote.currency = clean_str(data.get("currency"), 8).upper() or quote.currency
    if "status" in data:
        quote.status = normalize_enum(data.get("status"), QUOTATION_STATUSES, "status", default=quote.status)
    if "valid_until" in data:
        if data["valid_until"] is None:
            quote.valid_until = None
        else:
            try:
                quote.valid_until = date.fromisoformat(str(data["valid_until"]))
            except ValueError as exc:
                raise ValidationError("valid_until must be YYYY-MM-DD", status=422) from exc

    tax_rate_bps = None
    if "tax_rate_bps" in data:
        tax_rate_bps = int(data["tax_rate_bps"])
        if tax_rate_bps < 0 or tax_rate_bps > 5000:
            raise ValidationError("tax_rate_bps must be between 0 and 5000", status=422)
    recalculate_quotation_totals(quote, tax_rate_bps=tax_rate_bps)

    record_audit_log("quotation.updated", "quotation", quote.id, actor_id=actor.id)
    db.session.commit()
    return quote


def add_quotation_item(ident: int | str, data: dict, actor: User) -> Quotation:
    quote = resolve_quotation_or_404(ident, actor=None)
    item = _parse_item_payload(data)
    quote.items.append(item)
    tax_rate_bps = int(data.get("tax_rate_bps")) if "tax_rate_bps" in data else None
    recalculate_quotation_totals(quote, tax_rate_bps=tax_rate_bps)
    record_audit_log(
        "quotation.item_added",
        "quotation",
        quote.id,
        actor_id=actor.id,
        details={"phase_name": item.phase_name, "total_cents": quote.total_cents},
    )
    db.session.commit()
    return quote


def delete_quotation_item(ident: int | str, item_id: int, actor: User) -> Quotation:
    quote = resolve_quotation_or_404(ident, actor=None)
    item = QuotationItem.query.filter_by(id=item_id, quotation_id=quote.id).first()
    if item is None:
        raise ValidationError("Quotation line item not found", status=404)
    db.session.delete(item)
    db.session.flush()
    db.session.refresh(quote)
    recalculate_quotation_totals(quote)
    record_audit_log("quotation.item_deleted", "quotation", quote.id, actor_id=actor.id)
    db.session.commit()
    return quote
