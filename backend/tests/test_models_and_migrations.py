"""Tests verifying all 33 domain tables and Flask-Migrate upgrade/downgrade paths."""

from flask_migrate import downgrade, upgrade
from sqlalchemy import inspect

from backend.app import create_app
from backend.app.extensions import db

REQUIRED_TABLES = {
    "users",
    "roles",
    "permissions",
    "user_roles",
    "clients",
    "client_requirements",
    "requirement_documents",
    "quotations",
    "quotation_items",
    "proposals",
    "proposal_approvals",
    "projects",
    "project_members",
    "milestones",
    "sprints",
    "tasks",
    "task_assignments",
    "teams",
    "team_members",
    "repositories",
    "pull_requests",
    "commits",
    "bugs",
    "test_cases",
    "deployments",
    "release_versions",
    "support_tickets",
    "ticket_comments",
    "invoices",
    "invoice_items",
    "payments",
    "notifications",
    "audit_logs",
}


def test_all_33_tables_registered_in_metadata():
    app = create_app("testing")
    with app.app_context():
        registered = set(db.metadata.tables.keys())
        missing = REQUIRED_TABLES - registered
        assert not missing, f"Missing SQLAlchemy models: {sorted(missing)}"
        assert "role_permissions" in registered


def test_flask_migrate_upgrade_and_downgrade(tmp_path):
    db_file = tmp_path / "migration_test.db"
    app = create_app(
        "testing",
        {"SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_file}"},
    )
    with app.app_context():
        upgrade()
        tables_after_up = set(inspect(db.engine).get_table_names())
        assert REQUIRED_TABLES.issubset(tables_after_up)

        downgrade(revision="base")
        tables_after_down = set(inspect(db.engine).get_table_names())
        assert not (REQUIRED_TABLES & tables_after_down)

        upgrade()
        tables_reup = set(inspect(db.engine).get_table_names())
        assert REQUIRED_TABLES.issubset(tables_reup)
