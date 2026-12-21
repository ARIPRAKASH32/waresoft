"""Pytest fixtures providing isolated per-test SQLite apps and test clients."""

import pytest

from backend.app import create_app
from backend.app.extensions import db
from backend.app.models.auth import Role, User, UserRole
from backend.app.services.rbac_service import seed_rbac
from backend.app.utils.security import hash_password, issue_access_token


@pytest.fixture()
def app(tmp_path):
    upload_dir = tmp_path / "uploads"
    db_path = tmp_path / "test_suite.db"
    flask_app = create_app(
        "testing",
        {
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_path}",
            "UPLOAD_FOLDER": str(upload_dir),
        },
    )
    with flask_app.app_context():
        db.create_all()
        seed_rbac(commit=True)
    try:
        yield flask_app
    finally:
        with flask_app.app_context():
            db.session.remove()
            db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def auth_factory(app):
    """Create users with arbitrary RBAC roles and return (user_id, auth_headers)."""

    def _make_user(email: str, role_name: str = "developer", full_name: str = "Test User"):
        with app.app_context():
            role = Role.query.filter_by(name=role_name).first()
            assert role is not None, f"Seeded role '{role_name}' missing"
            user = User(
                email=email.lower(),
                password_hash=hash_password("TestSecret#2026"),
                full_name=full_name,
                organization_name="WareSoft QA",
                job_title=role_name.replace("_", " ").title(),
                avatar_initials="TS",
                is_active=True,
            )
            db.session.add(user)
            db.session.flush()
            db.session.add(UserRole(user_id=user.id, role_id=role.id, assigned_by=user.id))
            db.session.commit()
            token = issue_access_token(user.id, user.email, [role_name])
            return user.id, {"Authorization": f"Bearer {token}"}

    return _make_user
