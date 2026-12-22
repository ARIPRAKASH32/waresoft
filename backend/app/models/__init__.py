"""Central SQLAlchemy model registry ensuring Alembic/Flask-Migrate detects all tables."""

from backend.app.models.auth import Permission, Role, User, UserRole, role_permissions
from backend.app.models.clients import Client, ClientRequirement, RequirementDocument
from backend.app.models.commercial import Proposal, ProposalApproval, Quotation, QuotationItem
from backend.app.models.delivery import (
    Milestone,
    Project,
    ProjectMember,
    Sprint,
    Task,
    TaskAssignment,
    Team,
    TeamMember,
)
from backend.app.models.engineering import Bug, Commit, PullRequest, Repository, TestCase
from backend.app.models.finance_alerts import (
    AuditLog,
    Invoice,
    InvoiceItem,
    Notification,
    Payment,
)
from backend.app.models.operations import (
    Deployment,
    ReleaseVersion,
    SupportTicket,
    TicketComment,
)

__all__ = [
    "User",
    "Role",
    "Permission",
    "UserRole",
    "role_permissions",
    "Client",
    "ClientRequirement",
    "RequirementDocument",
    "Quotation",
    "QuotationItem",
    "Proposal",
    "ProposalApproval",
    "Team",
    "TeamMember",
    "Project",
    "ProjectMember",
    "Milestone",
    "Sprint",
    "Task",
    "TaskAssignment",
    "Repository",
    "PullRequest",
    "Commit",
    "TestCase",
    "Bug",
    "ReleaseVersion",
    "Deployment",
    "SupportTicket",
    "TicketComment",
    "Invoice",
    "InvoiceItem",
    "Payment",
    "Notification",
    "AuditLog",
]

# SQLAlchemy models package
