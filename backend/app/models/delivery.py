"""Delivery execution models: teams, projects, milestones, sprints, tasks."""

from backend.app.extensions import db
from backend.app.models.base import TimestampMixin, utcnow


class Team(TimestampMixin, db.Model):
    __tablename__ = "teams"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), unique=True, nullable=False)
    specialization = db.Column(db.String(120), nullable=False, default="Full-Stack Engineering")
    lead_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    capacity_hours_week = db.Column(db.Integer, nullable=False, default=160)

    members = db.relationship("TeamMember", back_populates="team", cascade="all, delete-orphan")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "specialization": self.specialization,
            "lead_id": self.lead_id,
            "capacity_hours_week": self.capacity_hours_week,
            "members": [m.to_dict() for m in self.members],
        }


class TeamMember(db.Model):
    __tablename__ = "team_members"
    __table_args__ = (db.UniqueConstraint("team_id", "user_id", name="uq_team_member"),)

    id = db.Column(db.Integer, primary_key=True)
    team_id = db.Column(db.Integer, db.ForeignKey("teams.id", ondelete="CASCADE"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    role_in_team = db.Column(db.String(80), nullable=False, default="Engineer")
    weekly_hours = db.Column(db.Integer, nullable=False, default=40)
    joined_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    team = db.relationship("Team", back_populates="members")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "team_id": self.team_id,
            "user_id": self.user_id,
            "role_in_team": self.role_in_team,
            "weekly_hours": self.weekly_hours,
        }


class Project(TimestampMixin, db.Model):
    __tablename__ = "projects"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(32), unique=True, nullable=False, index=True)
    name = db.Column(db.String(180), nullable=False)
    client_id = db.Column(db.Integer, db.ForeignKey("clients.id", ondelete="CASCADE"), nullable=False)
    proposal_id = db.Column(db.Integer, db.ForeignKey("proposals.id", ondelete="SET NULL"), nullable=True)
    lead_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    team_id = db.Column(db.Integer, db.ForeignKey("teams.id", ondelete="SET NULL"), nullable=True)
    domain = db.Column(db.String(64), nullable=False, default="fintech", index=True)
    tech_stack = db.Column(db.String(160), nullable=False, default="Flask + MySQL")
    description = db.Column(db.Text, nullable=False, default="")
    budget_cents = db.Column(db.BigInteger, nullable=False, default=0)
    progress_pct = db.Column(db.Integer, nullable=False, default=0)
    status = db.Column(db.String(32), nullable=False, default="active", index=True)
    start_date = db.Column(db.Date, nullable=True)
    target_end_date = db.Column(db.Date, nullable=True)

    members = db.relationship("ProjectMember", back_populates="project", cascade="all, delete-orphan")
    milestones = db.relationship("Milestone", back_populates="project", cascade="all, delete-orphan")
    sprints = db.relationship("Sprint", back_populates="project", cascade="all, delete-orphan")
    tasks = db.relationship("Task", back_populates="project", cascade="all, delete-orphan")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "code": self.code,
            "name": self.name,
            "client_id": self.client_id,
            "proposal_id": self.proposal_id,
            "lead_id": self.lead_id,
            "team_id": self.team_id,
            "domain": self.domain,
            "tech_stack": self.tech_stack,
            "description": self.description,
            "budget_cents": self.budget_cents,
            "progress_pct": self.progress_pct,
            "status": self.status,
            "start_date": self.start_date.isoformat() if self.start_date else None,
            "target_end_date": self.target_end_date.isoformat() if self.target_end_date else None,
        }


class ProjectMember(db.Model):
    __tablename__ = "project_members"
    __table_args__ = (db.UniqueConstraint("project_id", "user_id", name="uq_project_member"),)

    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    project_role = db.Column(db.String(80), nullable=False, default="Contributor")
    allocation_pct = db.Column(db.Integer, nullable=False, default=100)
    added_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    project = db.relationship("Project", back_populates="members")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "project_id": self.project_id,
            "user_id": self.user_id,
            "project_role": self.project_role,
            "allocation_pct": self.allocation_pct,
        }


class Milestone(TimestampMixin, db.Model):
    __tablename__ = "milestones"

    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    title = db.Column(db.String(180), nullable=False)
    description = db.Column(db.Text, nullable=False, default="")
    due_date = db.Column(db.Date, nullable=True)
    amount_cents = db.Column(db.BigInteger, nullable=False, default=0)
    progress_pct = db.Column(db.Integer, nullable=False, default=0)
    status = db.Column(db.String(32), nullable=False, default="planned", index=True)

    project = db.relationship("Project", back_populates="milestones")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "project_id": self.project_id,
            "title": self.title,
            "description": self.description,
            "due_date": self.due_date.isoformat() if self.due_date else None,
            "amount_cents": self.amount_cents,
            "progress_pct": self.progress_pct,
            "status": self.status,
        }


class Sprint(TimestampMixin, db.Model):
    __tablename__ = "sprints"

    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    name = db.Column(db.String(80), nullable=False)
    goal = db.Column(db.String(255), nullable=False, default="")
    start_date = db.Column(db.Date, nullable=True)
    end_date = db.Column(db.Date, nullable=True)
    committed_points = db.Column(db.Integer, nullable=False, default=0)
    completed_points = db.Column(db.Integer, nullable=False, default=0)
    status = db.Column(db.String(32), nullable=False, default="planned", index=True)

    project = db.relationship("Project", back_populates="sprints")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "project_id": self.project_id,
            "name": self.name,
            "goal": self.goal,
            "start_date": self.start_date.isoformat() if self.start_date else None,
            "end_date": self.end_date.isoformat() if self.end_date else None,
            "committed_points": self.committed_points,
            "completed_points": self.completed_points,
            "status": self.status,
        }


class Task(TimestampMixin, db.Model):
    __tablename__ = "tasks"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(32), unique=True, nullable=False, index=True)
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    sprint_id = db.Column(db.Integer, db.ForeignKey("sprints.id", ondelete="SET NULL"), nullable=True)
    milestone_id = db.Column(db.Integer, db.ForeignKey("milestones.id", ondelete="SET NULL"), nullable=True)
    reporter_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=False, default="")
    status = db.Column(db.String(32), nullable=False, default="backlog", index=True)
    priority = db.Column(db.String(24), nullable=False, default="medium")
    story_points = db.Column(db.Integer, nullable=False, default=3)
    position = db.Column(db.Integer, nullable=False, default=0)

    project = db.relationship("Project", back_populates="tasks")
    assignments = db.relationship("TaskAssignment", back_populates="task", cascade="all, delete-orphan")

    def to_dict(self) -> dict:
        return {
            "id": self.code,
            "db_id": self.id,
            "code": self.code,
            "project_id": self.project_id,
            "sprint_id": self.sprint_id,
            "milestone_id": self.milestone_id,
            "title": self.title,
            "description": self.description,
            "status": self.status,
            "priority": self.priority,
            "points": self.story_points,
            "story_points": self.story_points,
            "position": self.position,
            "assignee_ids": [a.user_id for a in self.assignments],
        }


class TaskAssignment(db.Model):
    __tablename__ = "task_assignments"
    __table_args__ = (db.UniqueConstraint("task_id", "user_id", name="uq_task_assignment"),)

    id = db.Column(db.Integer, primary_key=True)
    task_id = db.Column(db.Integer, db.ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    assigned_by = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    assigned_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    task = db.relationship("Task", back_populates="assignments")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "task_id": self.task_id,
            "user_id": self.user_id,
            "assigned_by": self.assigned_by,
            "assigned_at": self.assigned_at.isoformat() if self.assigned_at else None,
        }
