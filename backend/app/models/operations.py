"""Operations, deployment, release, maintenance, and SLA models."""

from backend.app.extensions import db
from backend.app.models.base import TimestampMixin, utcnow


class ReleaseVersion(TimestampMixin, db.Model):
    __tablename__ = "release_versions"

    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    version_tag = db.Column(db.String(64), unique=True, nullable=False, index=True)
    commit_sha = db.Column(db.String(64), nullable=False)
    changelog = db.Column(db.Text, nullable=False, default="")
    created_by = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    status = db.Column(db.String(32), nullable=False, default="ready")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "project_id": self.project_id,
            "version_tag": self.version_tag,
            "commit_sha": self.commit_sha,
            "changelog": self.changelog,
            "created_by": self.created_by,
            "status": self.status,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class Deployment(TimestampMixin, db.Model):
    __tablename__ = "deployments"

    id = db.Column(db.Integer, primary_key=True)
    deploy_code = db.Column(db.String(32), unique=True, nullable=False, index=True)
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    release_id = db.Column(
        db.Integer, db.ForeignKey("release_versions.id", ondelete="SET NULL"), nullable=True
    )
    triggered_by = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    environment = db.Column(db.String(32), nullable=False, default="staging", index=True)
    commit_sha = db.Column(db.String(64), nullable=False, default="9b10618")
    status = db.Column(db.String(32), nullable=False, default="building", index=True)
    health_check_url = db.Column(db.String(255), nullable=True)
    started_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    finished_at = db.Column(db.DateTime(timezone=True), nullable=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "deploy_code": self.deploy_code,
            "deployment_id": self.deploy_code,
            "project_id": self.project_id,
            "release_id": self.release_id,
            "triggered_by": self.triggered_by,
            "environment": self.environment,
            "commit_sha": self.commit_sha,
            "status": self.status,
            "health_check_url": self.health_check_url,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "finished_at": self.finished_at.isoformat() if self.finished_at else None,
        }


class SupportTicket(TimestampMixin, db.Model):
    __tablename__ = "support_tickets"

    id = db.Column(db.Integer, primary_key=True)
    ticket_code = db.Column(db.String(32), unique=True, nullable=False, index=True)
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    client_id = db.Column(db.Integer, db.ForeignKey("clients.id", ondelete="CASCADE"), nullable=False)
    requester_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    assignee_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    subject = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=False)
    priority = db.Column(db.String(16), nullable=False, default="P2", index=True)
    sla_target_hours = db.Column(db.Integer, nullable=False, default=8)
    sla_due_at = db.Column(db.DateTime(timezone=True), nullable=False)
    first_responded_at = db.Column(db.DateTime(timezone=True), nullable=True)
    resolved_at = db.Column(db.DateTime(timezone=True), nullable=True)
    sla_breached = db.Column(db.Boolean, nullable=False, default=False)
    status = db.Column(db.String(32), nullable=False, default="open", index=True)

    comments = db.relationship(
        "TicketComment", back_populates="ticket", cascade="all, delete-orphan"
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "ticket_code": self.ticket_code,
            "project_id": self.project_id,
            "client_id": self.client_id,
            "requester_id": self.requester_id,
            "assignee_id": self.assignee_id,
            "subject": self.subject,
            "description": self.description,
            "priority": self.priority,
            "sla_target_hours": self.sla_target_hours,
            "sla_due_at": self.sla_due_at.isoformat() if self.sla_due_at else None,
            "first_responded_at": (
                self.first_responded_at.isoformat() if self.first_responded_at else None
            ),
            "resolved_at": self.resolved_at.isoformat() if self.resolved_at else None,
            "sla_breached": self.sla_breached,
            "status": self.status,
        }


class TicketComment(db.Model):
    __tablename__ = "ticket_comments"

    id = db.Column(db.Integer, primary_key=True)
    ticket_id = db.Column(
        db.Integer, db.ForeignKey("support_tickets.id", ondelete="CASCADE"), nullable=False
    )
    author_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    body = db.Column(db.Text, nullable=False)
    is_internal = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    ticket = db.relationship("SupportTicket", back_populates="comments")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "ticket_id": self.ticket_id,
            "author_id": self.author_id,
            "body": self.body,
            "is_internal": self.is_internal,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
