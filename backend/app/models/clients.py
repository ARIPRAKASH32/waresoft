"""Client onboarding and requirement intake models."""

from backend.app.extensions import db
from backend.app.models.base import TimestampMixin, utcnow


class Client(TimestampMixin, db.Model):
    __tablename__ = "clients"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    company_name = db.Column(db.String(180), nullable=False, index=True)
    industry = db.Column(db.String(80), nullable=False, default="Enterprise SaaS")
    tax_ein = db.Column(db.String(64), nullable=True)
    billing_email = db.Column(db.String(255), nullable=False)
    tier = db.Column(db.String(32), nullable=False, default="standard")
    msa_signed_at = db.Column(db.DateTime(timezone=True), nullable=True)
    status = db.Column(db.String(32), nullable=False, default="active")

    requirements = db.relationship(
        "ClientRequirement", back_populates="client", cascade="all, delete-orphan"
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "user_id": self.user_id,
            "company_name": self.company_name,
            "industry": self.industry,
            "tax_ein": self.tax_ein,
            "billing_email": self.billing_email,
            "tier": self.tier,
            "msa_signed_at": self.msa_signed_at.isoformat() if self.msa_signed_at else None,
            "status": self.status,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class ClientRequirement(TimestampMixin, db.Model):
    __tablename__ = "client_requirements"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(32), unique=True, nullable=False, index=True)
    client_id = db.Column(db.Integer, db.ForeignKey("clients.id", ondelete="CASCADE"), nullable=False)
    submitted_by = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    title = db.Column(db.String(200), nullable=False)
    category = db.Column(db.String(64), nullable=False, default="saas")
    priority = db.Column(db.String(32), nullable=False, default="high")
    budget_band = db.Column(db.String(64), nullable=False, default="$50k - $100k")
    overview = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(32), nullable=False, default="submitted", index=True)

    client = db.relationship("Client", back_populates="requirements")
    documents = db.relationship(
        "RequirementDocument", back_populates="requirement", cascade="all, delete-orphan"
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "code": self.code,
            "client_id": self.client_id,
            "client": self.client.company_name if self.client else None,
            "submitted_by": self.submitted_by,
            "title": self.title,
            "category": self.category,
            "priority": self.priority.capitalize(),
            "budget": self.budget_band,
            "budget_band": self.budget_band,
            "overview": self.overview,
            "status": self.status.replace("_", " ").title(),
            "created_at": self.created_at.strftime("%Y-%m-%d") if self.created_at else None,
        }


class RequirementDocument(db.Model):
    __tablename__ = "requirement_documents"

    id = db.Column(db.Integer, primary_key=True)
    requirement_id = db.Column(
        db.Integer, db.ForeignKey("client_requirements.id", ondelete="CASCADE"), nullable=False
    )
    uploaded_by = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    original_filename = db.Column(db.String(255), nullable=False)
    stored_filename = db.Column(db.String(255), unique=True, nullable=False)
    mime_type = db.Column(db.String(120), nullable=False)
    file_size_bytes = db.Column(db.Integer, nullable=False)
    sha256_checksum = db.Column(db.String(64), nullable=False)
    uploaded_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    requirement = db.relationship("ClientRequirement", back_populates="documents")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "requirement_id": self.requirement_id,
            "uploaded_by": self.uploaded_by,
            "original_filename": self.original_filename,
            "mime_type": self.mime_type,
            "file_size_bytes": self.file_size_bytes,
            "sha256_checksum": self.sha256_checksum,
            "uploaded_at": self.uploaded_at.isoformat() if self.uploaded_at else None,
        }
