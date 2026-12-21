"""Commercial quotation and proposal approval models."""

from backend.app.extensions import db
from backend.app.models.base import TimestampMixin, utcnow


class Quotation(TimestampMixin, db.Model):
    __tablename__ = "quotations"

    id = db.Column(db.Integer, primary_key=True)
    quote_number = db.Column(db.String(32), unique=True, nullable=False, index=True)
    requirement_id = db.Column(
        db.Integer, db.ForeignKey("client_requirements.id", ondelete="SET NULL"), nullable=True
    )
    client_id = db.Column(db.Integer, db.ForeignKey("clients.id", ondelete="CASCADE"), nullable=False)
    created_by = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    currency = db.Column(db.String(8), nullable=False, default="USD")
    subtotal_cents = db.Column(db.BigInteger, nullable=False, default=0)
    tax_cents = db.Column(db.BigInteger, nullable=False, default=0)
    total_cents = db.Column(db.BigInteger, nullable=False, default=0)
    valid_until = db.Column(db.Date, nullable=True)
    status = db.Column(db.String(32), nullable=False, default="draft", index=True)

    items = db.relationship("QuotationItem", back_populates="quotation", cascade="all, delete-orphan")
    proposals = db.relationship("Proposal", back_populates="quotation", cascade="all, delete-orphan")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "quote_number": self.quote_number,
            "requirement_id": self.requirement_id,
            "client_id": self.client_id,
            "currency": self.currency,
            "subtotal_cents": self.subtotal_cents,
            "tax_cents": self.tax_cents,
            "total_cents": self.total_cents,
            "valid_until": self.valid_until.isoformat() if self.valid_until else None,
            "status": self.status,
            "items": [item.to_dict() for item in self.items],
        }


class QuotationItem(db.Model):
    __tablename__ = "quotation_items"

    id = db.Column(db.Integer, primary_key=True)
    quotation_id = db.Column(
        db.Integer, db.ForeignKey("quotations.id", ondelete="CASCADE"), nullable=False
    )
    phase_name = db.Column(db.String(160), nullable=False)
    sprint_estimate = db.Column(db.String(64), nullable=False, default="Sprint 1")
    description = db.Column(db.String(255), nullable=False, default="")
    quantity = db.Column(db.Integer, nullable=False, default=1)
    unit_price_cents = db.Column(db.BigInteger, nullable=False, default=0)
    line_total_cents = db.Column(db.BigInteger, nullable=False, default=0)

    quotation = db.relationship("Quotation", back_populates="items")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "quotation_id": self.quotation_id,
            "phase_name": self.phase_name,
            "sprint_estimate": self.sprint_estimate,
            "description": self.description,
            "quantity": self.quantity,
            "unit_price_cents": self.unit_price_cents,
            "line_total_cents": self.line_total_cents,
        }


class Proposal(TimestampMixin, db.Model):
    __tablename__ = "proposals"

    id = db.Column(db.Integer, primary_key=True)
    proposal_code = db.Column(db.String(32), unique=True, nullable=False, index=True)
    quotation_id = db.Column(
        db.Integer, db.ForeignKey("quotations.id", ondelete="CASCADE"), nullable=False
    )
    created_by = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    title = db.Column(db.String(200), nullable=False)
    scope_summary = db.Column(db.Text, nullable=False)
    terms_text = db.Column(db.Text, nullable=False, default="")
    status = db.Column(db.String(32), nullable=False, default="pending_approval", index=True)

    quotation = db.relationship("Quotation", back_populates="proposals")
    approvals = db.relationship(
        "ProposalApproval", back_populates="proposal", cascade="all, delete-orphan"
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "proposal_code": self.proposal_code,
            "quotation_id": self.quotation_id,
            "title": self.title,
            "scope_summary": self.scope_summary,
            "terms_text": self.terms_text,
            "status": self.status,
            "approvals": [a.to_dict() for a in self.approvals],
        }


class ProposalApproval(db.Model):
    __tablename__ = "proposal_approvals"

    id = db.Column(db.Integer, primary_key=True)
    proposal_id = db.Column(db.Integer, db.ForeignKey("proposals.id", ondelete="CASCADE"), nullable=False)
    approver_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decision = db.Column(db.String(24), nullable=False)
    signature_text = db.Column(db.String(160), nullable=False)
    comments = db.Column(db.Text, nullable=False, default="")
    decided_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    proposal = db.relationship("Proposal", back_populates="approvals")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "proposal_id": self.proposal_id,
            "approver_id": self.approver_id,
            "decision": self.decision,
            "signature_text": self.signature_text,
            "comments": self.comments,
            "decided_at": self.decided_at.isoformat() if self.decided_at else None,
        }
