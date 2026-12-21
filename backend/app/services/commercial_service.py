"""Commercial quotation builder and server-side financial line-item calculation."""

from datetime import date

from sqlalchemy import or_

from backend.app.extensions import db
from backend.app.models.auth import User
from backend.app.models.clients import Client, ClientRequirement
from backend.app.models.commercial import Proposal, ProposalApproval, Quotation, QuotationItem
from backend.app.models.delivery import Project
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


PROPOSAL_STATUSES = {"draft", "pending_approval", "approved", "rejected"}


def _next_proposal_code() -> str:
    last = Proposal.query.order_by(Proposal.id.desc()).first()
    num = 2001 if last is None else 2001 + last.id
    candidate = f"PROP-{num}"
    while Proposal.query.filter_by(proposal_code=candidate).first() is not None:
        num += 1
        candidate = f"PROP-{num}"
    return candidate


def _next_project_code() -> str:
    last = Project.query.order_by(Project.id.desc()).first()
    num = 101 if last is None else 101 + last.id
    candidate = f"PRJ-{num}"
    while Project.query.filter_by(code=candidate).first() is not None:
        num += 1
        candidate = f"PRJ-{num}"
    return candidate


def list_proposals(
    actor: User,
    *,
    status: str = "",
    quotation_id: int | None = None,
    page: int = 1,
    per_page: int = 20,
) -> tuple[list[dict], dict]:
    query = Proposal.query
    if is_client_scoped_only(actor):
        query = (
            query.join(Quotation, Quotation.id == Proposal.quotation_id)
            .join(Client, Client.id == Quotation.client_id)
            .filter(Client.user_id == actor.id)
        )
    if status:
        query = query.filter(Proposal.status == status.strip().lower())
    if quotation_id is not None:
        query = query.filter(Proposal.quotation_id == quotation_id)
    query = query.order_by(Proposal.id.desc())
    return paginate_query(query, page, per_page, lambda p: p.to_dict())


def resolve_proposal_or_404(ident: int | str, actor: User | None = None) -> Proposal:
    raw = str(ident).strip()
    if raw.isdigit():
        proposal = db.session.get(Proposal, int(raw))
    else:
        proposal = Proposal.query.filter(Proposal.proposal_code.ilike(raw)).first()
    if proposal is None:
        raise ValidationError("Proposal not found", status=404)
    if actor is not None and is_client_scoped_only(actor):
        quote = proposal.quotation
        client_obj = db.session.get(Client, quote.client_id) if quote else None
        if client_obj is None or client_obj.user_id != actor.id:
            raise ValidationError("Access to another client's proposal is forbidden", status=403)
    return proposal


def create_proposal(data: dict, actor: User) -> Proposal:
    """Create a formal statement-of-work proposal backed by a quotation."""
    qid = data.get("quotation_id")
    if qid is None:
        raise ValidationError("quotation_id is required", status=422)
    quote = resolve_quotation_or_404(int(qid), actor=None)

    title = clean_str(data.get("title"), 200)
    if not title:
        raise ValidationError("Proposal title is required", status=422)
    scope_summary = str(data.get("scope_summary") or "").strip()
    if len(scope_summary) < 10:
        raise ValidationError("scope_summary must be at least 10 characters", status=422)

    terms_text = str(data.get("terms_text") or "Net-30 payment terms, IP transferred upon final milestone settlement.").strip()
    status = normalize_enum(data.get("status"), PROPOSAL_STATUSES, "status", default="pending_approval")

    proposal = Proposal(
        proposal_code=_next_proposal_code(),
        quotation_id=quote.id,
        created_by=actor.id,
        title=title,
        scope_summary=scope_summary,
        terms_text=terms_text,
        status=status,
    )
    db.session.add(proposal)
    db.session.flush()
    if quote.status == "draft" and status == "pending_approval":
        quote.status = "sent"

    record_audit_log(
        "proposal.created",
        "proposal",
        proposal.id,
        actor_id=actor.id,
        details={"proposal_code": proposal.proposal_code, "quotation_id": quote.id},
    )
    db.session.commit()
    return proposal


def decide_proposal(ident: int | str, decision: str, data: dict, actor: User) -> tuple[Proposal, Project | None]:
    """Approve or reject a proposal with digital signature, cascading to quotation and project kickoff."""
    proposal = resolve_proposal_or_404(ident, actor=actor)
    if proposal.status in {"approved", "rejected"}:
        raise ValidationError(f"Proposal {proposal.proposal_code} already decided ({proposal.status})", status=409)

    normalized_decision = normalize_enum(decision, {"approved", "rejected"}, "decision", default="approved")
    signature = clean_str(data.get("signature_text"), 160)
    if not signature:
        raise ValidationError("signature_text is required to finalize decision", status=422)

    comments = str(data.get("comments") or "").strip()
    approval = ProposalApproval(
        proposal_id=proposal.id,
        approver_id=actor.id,
        decision=normalized_decision,
        signature_text=signature,
        comments=comments,
    )
    db.session.add(approval)
    proposal.status = normalized_decision

    quote = proposal.quotation
    kicked_off_project = None
    if quote is not None:
        quote.status = normalized_decision
        if normalized_decision == "approved":
            if quote.requirement_id:
                req = db.session.get(ClientRequirement, quote.requirement_id)
                if req is not None:
                    req.status = "approved"
            auto_project = bool(data.get("auto_create_project", True))
            if auto_project and Project.query.filter_by(proposal_id=proposal.id).first() is None:
                kicked_off_project = Project(
                    code=_next_project_code(),
                    name=proposal.title,
                    client_id=quote.client_id,
                    proposal_id=proposal.id,
                    lead_id=proposal.created_by,
                    budget_cents=quote.total_cents,
                    description=proposal.scope_summary,
                    status="active",
                )
                db.session.add(kicked_off_project)
                db.session.flush()

    record_audit_log(
        f"proposal.{normalized_decision}",
        "proposal",
        proposal.id,
        actor_id=actor.id,
        details={
            "proposal_code": proposal.proposal_code,
            "project_id": kicked_off_project.id if kicked_off_project else None,
        },
    )
    db.session.commit()
    return proposal, kicked_off_project
