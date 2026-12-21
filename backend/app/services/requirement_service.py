"""Client requirement intake, sequential RFP coding, filtering, and lifecycle services."""

from sqlalchemy import or_

from backend.app.extensions import db
from backend.app.models.auth import User
from backend.app.models.clients import Client, ClientRequirement
from backend.app.services.client_service import is_client_scoped_only
from backend.app.utils.security import record_audit_log
from backend.app.utils.validation import ValidationError, clean_str, normalize_enum, paginate_query

REQUIREMENT_PRIORITIES = {"low", "medium", "high", "critical"}
REQUIREMENT_STATUSES = {"submitted", "under_review", "scoping", "quoted", "approved", "rejected", "archived"}
REQUIREMENT_CATEGORIES = {"saas", "web_app", "mobile", "api_platform", "cloud_migration", "ai_ml", "other"}


def _next_rfp_code() -> str:
    """Generate the next sequential unique RFP-XXXX identifier."""
    last = ClientRequirement.query.order_by(ClientRequirement.id.desc()).first()
    next_num = 1001 if last is None else 1001 + last.id
    candidate = f"RFP-{next_num}"
    while ClientRequirement.query.filter_by(code=candidate).first() is not None:
        next_num += 1
        candidate = f"RFP-{next_num}"
    return candidate


def resolve_requirement_or_404(ident: int | str, actor: User | None = None) -> ClientRequirement:
    """Fetch requirement by numeric primary key or RFP code and enforce client ownership."""
    raw = str(ident).strip()
    if raw.isdigit():
        req = db.session.get(ClientRequirement, int(raw))
    else:
        req = ClientRequirement.query.filter(ClientRequirement.code.ilike(raw)).first()
    if req is None:
        raise ValidationError("Client requirement not found", status=404)

    if actor is not None and is_client_scoped_only(actor):
        owner_ok = (req.submitted_by == actor.id) or (req.client is not None and req.client.user_id == actor.id)
        if not owner_ok:
            raise ValidationError("Access to another client's requirement is forbidden", status=403)
    return req


def list_requirements(
    actor: User,
    *,
    search: str = "",
    status: str = "",
    priority: str = "",
    category: str = "",
    client_id: int | None = None,
    page: int = 1,
    per_page: int = 20,
) -> tuple[list[dict], dict]:
    """Query requirements with multi-field search, filters, pagination, and tenant scoping."""
    query = ClientRequirement.query
    if is_client_scoped_only(actor):
        query = query.join(Client, Client.id == ClientRequirement.client_id).filter(
            or_(Client.user_id == actor.id, ClientRequirement.submitted_by == actor.id)
        )

    if search:
        pattern = f"%{search.strip()}%"
        query = query.filter(
            or_(
                ClientRequirement.code.ilike(pattern),
                ClientRequirement.title.ilike(pattern),
                ClientRequirement.overview.ilike(pattern),
            )
        )
    if status:
        query = query.filter(ClientRequirement.status == status.strip().lower())
    if priority:
        query = query.filter(ClientRequirement.priority == priority.strip().lower())
    if category:
        query = query.filter(ClientRequirement.category == category.strip().lower())
    if client_id is not None:
        query = query.filter(ClientRequirement.client_id == client_id)

    query = query.order_by(ClientRequirement.id.desc())
    return paginate_query(query, page, per_page, lambda r: r.to_dict())


def create_requirement(data: dict, actor: User) -> ClientRequirement:
    """Register a new client requirement intake record with auto-generated RFP code."""
    title = clean_str(data.get("title"), 200)
    if not title:
        raise ValidationError("Requirement title is required", status=422)

    overview = str(data.get("overview") or "").strip()
    if len(overview) < 10:
        raise ValidationError("Requirement overview must be at least 10 characters", status=422)

    client_obj = None
    if data.get("client_id") is not None:
        client_obj = db.session.get(Client, int(data["client_id"]))
        if client_obj is None:
            raise ValidationError("Referenced client_id does not exist", status=404)
        if is_client_scoped_only(actor) and client_obj.user_id != actor.id:
            raise ValidationError("Cannot submit requirements for another client", status=403)
    else:
        client_obj = Client.query.filter_by(user_id=actor.id).first()
        if client_obj is None:
            company = clean_str(data.get("client"), 180) or actor.organization_name or actor.full_name
            client_obj = Client(
                user_id=actor.id,
                company_name=company,
                billing_email=actor.email,
                status="onboarding",
            )
            db.session.add(client_obj)
            db.session.flush()

    priority = normalize_enum(data.get("priority"), REQUIREMENT_PRIORITIES, "priority", default="high")
    category = normalize_enum(data.get("category"), REQUIREMENT_CATEGORIES, "category", default="saas")
    status = "submitted"
    if not is_client_scoped_only(actor) and "status" in data:
        status = normalize_enum(data.get("status"), REQUIREMENT_STATUSES, "status", default="submitted")

    budget_band = clean_str(data.get("budget_band") or data.get("budget"), 64) or "$50k - $100k"
    req = ClientRequirement(
        code=_next_rfp_code(),
        client_id=client_obj.id,
        submitted_by=actor.id,
        title=title,
        category=category,
        priority=priority,
        budget_band=budget_band,
        overview=overview,
        status=status,
    )
    db.session.add(req)
    db.session.flush()

    record_audit_log(
        "requirement.created",
        "client_requirement",
        req.id,
        actor_id=actor.id,
        details={"code": req.code, "client_id": client_obj.id, "priority": priority},
    )
    db.session.commit()
    return req


def update_requirement(ident: int | str, data: dict, actor: User) -> ClientRequirement:
    """Update a client requirement while guarding workflow transitions."""
    req = resolve_requirement_or_404(ident, actor=actor)

    if "title" in data:
        title = clean_str(data.get("title"), 200)
        if not title:
            raise ValidationError("title cannot be empty", status=422)
        req.title = title
    if "overview" in data:
        overview = str(data.get("overview") or "").strip()
        if len(overview) < 10:
            raise ValidationError("overview must be at least 10 characters", status=422)
        req.overview = overview
    if "priority" in data:
        req.priority = normalize_enum(data.get("priority"), REQUIREMENT_PRIORITIES, "priority", default=req.priority)
    if "category" in data:
        req.category = normalize_enum(data.get("category"), REQUIREMENT_CATEGORIES, "category", default=req.category)
    if "budget_band" in data or "budget" in data:
        req.budget_band = clean_str(data.get("budget_band") or data.get("budget"), 64) or req.budget_band
    if "status" in data:
        if is_client_scoped_only(actor):
            requested = str(data["status"]).strip().lower()
            if requested not in {"submitted", "archived"}:
                raise ValidationError("Clients may only withdraw or re-submit requirements", status=403)
            req.status = requested
        else:
            req.status = normalize_enum(data.get("status"), REQUIREMENT_STATUSES, "status", default=req.status)

    record_audit_log(
        "requirement.updated",
        "client_requirement",
        req.id,
        actor_id=actor.id,
        details={"code": req.code, "status": req.status},
    )
    db.session.commit()
    return req


def delete_requirement(ident: int | str, actor: User) -> str:
    """Delete a requirement record and emit an audit log entry."""
    req = resolve_requirement_or_404(ident, actor=actor)
    code = req.code
    req_id = req.id
    db.session.delete(req)
    record_audit_log(
        "requirement.deleted",
        "client_requirement",
        req_id,
        actor_id=actor.id,
        details={"code": code},
    )
    db.session.commit()
    return code
