"""Client organization management and MSA onboarding services."""

from sqlalchemy import or_

from backend.app.extensions import db
from backend.app.models.auth import User
from backend.app.models.base import utcnow
from backend.app.models.clients import Client
from backend.app.utils.security import record_audit_log
from backend.app.utils.validation import (
    ValidationError,
    clean_str,
    normalize_enum,
    paginate_query,
    validate_email,
)

CLIENT_TIERS = {"standard", "enterprise", "strategic"}
CLIENT_STATUSES = {"active", "onboarding", "archived"}
INTERNAL_STAFF_ROLES = {"admin", "project_manager", "developer", "qa_engineer", "devops", "finance"}


def is_client_scoped_only(actor: User) -> bool:
    """Return True when the authenticated user has only external client access."""
    roles = set(actor.role_names)
    return "client" in roles and not (roles & INTERNAL_STAFF_ROLES)


def list_clients(
    actor: User,
    *,
    search: str = "",
    industry: str = "",
    tier: str = "",
    status: str = "",
    page: int = 1,
    per_page: int = 20,
) -> tuple[list[dict], dict]:
    """List clients with filters, enforcing multi-tenant ownership for client users."""
    query = Client.query
    if is_client_scoped_only(actor):
        query = query.filter(Client.user_id == actor.id)

    if search:
        pattern = f"%{search.strip()}%"
        query = query.filter(
            or_(
                Client.company_name.ilike(pattern),
                Client.billing_email.ilike(pattern),
                Client.industry.ilike(pattern),
            )
        )
    if industry:
        query = query.filter(Client.industry.ilike(f"%{industry.strip()}%"))
    if tier:
        query = query.filter(Client.tier == tier.strip().lower())
    if status:
        query = query.filter(Client.status == status.strip().lower())

    query = query.order_by(Client.id.desc())
    return paginate_query(query, page, per_page, lambda c: c.to_dict())


def get_client_or_404(client_id: int, actor: User | None = None) -> Client:
    """Fetch client record and enforce ownership when accessed by a client user."""
    client = db.session.get(Client, client_id)
    if client is None:
        raise ValidationError("Client not found", status=404)
    if actor is not None and is_client_scoped_only(actor) and client.user_id != actor.id:
        raise ValidationError("Access to another client organization is forbidden", status=403)
    return client


def create_client(data: dict, actor: User) -> Client:
    """Create a new client account with validated tier, billing email, and ownership."""
    company_name = clean_str(data.get("company_name"), 180)
    if not company_name:
        raise ValidationError("company_name is required", status=422)

    billing_email = validate_email(data.get("billing_email", ""))
    industry = clean_str(data.get("industry"), 80) or "Enterprise SaaS"
    tax_ein = clean_str(data.get("tax_ein"), 64) or None
    tier = normalize_enum(data.get("tier"), CLIENT_TIERS, "tier", default="standard")
    status = normalize_enum(data.get("status"), CLIENT_STATUSES, "status", default="onboarding")

    owner_user_id = data.get("user_id")
    if is_client_scoped_only(actor):
        owner_user_id = actor.id
    elif owner_user_id is not None:
        owner = db.session.get(User, int(owner_user_id))
        if owner is None:
            raise ValidationError("Linked user_id does not exist", status=404)
        owner_user_id = owner.id

    client = Client(
        user_id=owner_user_id,
        company_name=company_name,
        industry=industry,
        tax_ein=tax_ein,
        billing_email=billing_email,
        tier=tier,
        status=status,
    )
    db.session.add(client)
    db.session.flush()
    record_audit_log(
        "client.created",
        "client",
        client.id,
        actor_id=actor.id,
        details={"company_name": company_name, "tier": tier, "status": status},
    )
    db.session.commit()
    return client


def update_client(client_id: int, data: dict, actor: User) -> Client:
    """Update client metadata while enforcing client ownership boundaries."""
    client = get_client_or_404(client_id, actor=actor)

    if "company_name" in data:
        company_name = clean_str(data.get("company_name"), 180)
        if not company_name:
            raise ValidationError("company_name cannot be empty", status=422)
        client.company_name = company_name
    if "industry" in data:
        client.industry = clean_str(data.get("industry"), 80) or client.industry
    if "tax_ein" in data:
        client.tax_ein = clean_str(data.get("tax_ein"), 64) or None
    if "billing_email" in data:
        client.billing_email = validate_email(data.get("billing_email", ""))

    if not is_client_scoped_only(actor):
        if "tier" in data:
            client.tier = normalize_enum(data.get("tier"), CLIENT_TIERS, "tier", default=client.tier)
        if "status" in data:
            client.status = normalize_enum(data.get("status"), CLIENT_STATUSES, "status", default=client.status)

    record_audit_log("client.updated", "client", client.id, actor_id=actor.id)
    db.session.commit()
    return client


def sign_client_msa(client_id: int, actor: User) -> Client:
    """Timestamp MSA signature and activate onboarding clients."""
    client = get_client_or_404(client_id, actor=actor)
    if client.msa_signed_at is None:
        client.msa_signed_at = utcnow()
    if client.status == "onboarding":
        client.status = "active"
    record_audit_log("client.msa_signed", "client", client.id, actor_id=actor.id)
    db.session.commit()
    return client
