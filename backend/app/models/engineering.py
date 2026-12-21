"""Engineering and QA models: repositories, pull_requests, commits, bugs, test_cases."""

from backend.app.extensions import db
from backend.app.models.base import TimestampMixin, utcnow


class Repository(TimestampMixin, db.Model):
    __tablename__ = "repositories"

    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    provider = db.Column(db.String(32), nullable=False, default="github")
    owner_repo = db.Column(db.String(180), unique=True, nullable=False, index=True)
    default_branch = db.Column(db.String(80), nullable=False, default="main")
    webhook_secret_hash = db.Column(db.String(128), nullable=True)
    sync_status = db.Column(db.String(32), nullable=False, default="active")
    last_synced_at = db.Column(db.DateTime(timezone=True), nullable=True)

    pull_requests = db.relationship(
        "PullRequest", back_populates="repository", cascade="all, delete-orphan"
    )
    commits = db.relationship("Commit", back_populates="repository", cascade="all, delete-orphan")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "project_id": self.project_id,
            "provider": self.provider,
            "owner_repo": self.owner_repo,
            "default_branch": self.default_branch,
            "webhook_configured": bool(self.webhook_secret_hash),
            "sync_status": self.sync_status,
            "last_synced_at": self.last_synced_at.isoformat() if self.last_synced_at else None,
        }


class PullRequest(TimestampMixin, db.Model):
    __tablename__ = "pull_requests"
    __table_args__ = (
        db.UniqueConstraint("repository_id", "pr_number", name="uq_repo_pr_number"),
    )

    id = db.Column(db.Integer, primary_key=True)
    repository_id = db.Column(
        db.Integer, db.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False
    )
    task_id = db.Column(db.Integer, db.ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True)
    pr_number = db.Column(db.Integer, nullable=False)
    title = db.Column(db.String(220), nullable=False)
    branch_name = db.Column(db.String(160), nullable=False)
    author_handle = db.Column(db.String(80), nullable=False)
    additions = db.Column(db.Integer, nullable=False, default=0)
    deletions = db.Column(db.Integer, nullable=False, default=0)
    status = db.Column(db.String(24), nullable=False, default="open", index=True)
    merged_at = db.Column(db.DateTime(timezone=True), nullable=True)

    repository = db.relationship("Repository", back_populates="pull_requests")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "repository_id": self.repository_id,
            "task_id": self.task_id,
            "pr_number": self.pr_number,
            "title": self.title,
            "branch_name": self.branch_name,
            "author_handle": self.author_handle,
            "additions": self.additions,
            "deletions": self.deletions,
            "status": self.status,
            "merged_at": self.merged_at.isoformat() if self.merged_at else None,
        }


class Commit(db.Model):
    __tablename__ = "commits"

    id = db.Column(db.Integer, primary_key=True)
    repository_id = db.Column(
        db.Integer, db.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False
    )
    pull_request_id = db.Column(
        db.Integer, db.ForeignKey("pull_requests.id", ondelete="SET NULL"), nullable=True
    )
    sha = db.Column(db.String(64), unique=True, nullable=False, index=True)
    author_name = db.Column(db.String(120), nullable=False)
    message = db.Column(db.String(255), nullable=False)
    committed_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    repository = db.relationship("Repository", back_populates="commits")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "repository_id": self.repository_id,
            "pull_request_id": self.pull_request_id,
            "sha": self.sha,
            "author_name": self.author_name,
            "message": self.message,
            "committed_at": self.committed_at.isoformat() if self.committed_at else None,
        }


class TestCase(TimestampMixin, db.Model):
    __tablename__ = "test_cases"

    id = db.Column(db.Integer, primary_key=True)
    case_code = db.Column(db.String(32), unique=True, nullable=False, index=True)
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    author_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    suite_name = db.Column(db.String(120), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    preconditions = db.Column(db.Text, nullable=False, default="")
    steps = db.Column(db.Text, nullable=False, default="")
    expected_result = db.Column(db.Text, nullable=False, default="")
    execution_status = db.Column(db.String(24), nullable=False, default="pending", index=True)
    last_run_at = db.Column(db.DateTime(timezone=True), nullable=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "case_code": self.case_code,
            "project_id": self.project_id,
            "author_id": self.author_id,
            "suite_name": self.suite_name,
            "title": self.title,
            "preconditions": self.preconditions,
            "steps": self.steps,
            "expected_result": self.expected_result,
            "execution_status": self.execution_status,
            "last_run_at": self.last_run_at.isoformat() if self.last_run_at else None,
        }


class Bug(TimestampMixin, db.Model):
    __tablename__ = "bugs"

    id = db.Column(db.Integer, primary_key=True)
    bug_code = db.Column(db.String(32), unique=True, nullable=False, index=True)
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    test_case_id = db.Column(
        db.Integer, db.ForeignKey("test_cases.id", ondelete="SET NULL"), nullable=True
    )
    linked_task_id = db.Column(db.Integer, db.ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True)
    reporter_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    assignee_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    title = db.Column(db.String(220), nullable=False)
    severity = db.Column(db.String(24), nullable=False, default="medium", index=True)
    environment = db.Column(db.String(32), nullable=False, default="staging")
    steps_to_reproduce = db.Column(db.Text, nullable=False, default="")
    status = db.Column(db.String(32), nullable=False, default="open", index=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "bug_code": self.bug_code,
            "project_id": self.project_id,
            "test_case_id": self.test_case_id,
            "linked_task_id": self.linked_task_id,
            "reporter_id": self.reporter_id,
            "assignee_id": self.assignee_id,
            "title": self.title,
            "severity": self.severity,
            "environment": self.environment,
            "steps_to_reproduce": self.steps_to_reproduce,
            "status": self.status,
        }
