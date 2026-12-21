"""Pytest fixtures providing isolated per-test SQLite apps and test clients."""

import pytest

from backend.app import create_app
from backend.app.extensions import db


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
    try:
        yield flask_app
    finally:
        with flask_app.app_context():
            db.session.remove()
            db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()
