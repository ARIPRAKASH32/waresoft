"""Tests for SQLite test configuration, MySQL URI builder, and database health checks."""

from sqlalchemy import text

from backend.app import create_app
from backend.app.config import ProductionConfig, build_mysql_uri
from backend.app.extensions import db


def test_mysql_uri_escapes_credentials_and_sets_charset():
    uri = build_mysql_uri(
        {
            "MYSQL_USER": "app_user",
            "MYSQL_PASSWORD": "p@ss:word/123",
            "MYSQL_HOST": "db.internal",
            "MYSQL_PORT": "3307",
            "MYSQL_DATABASE": "waresoft_prod",
        }
    )
    assert uri == "mysql+pymysql://app_user:p%40ss%3Aword%2F123@db.internal:3307/waresoft_prod?charset=utf8mb4"
    assert ProductionConfig.SQLALCHEMY_DATABASE_URI.startswith("mysql+pymysql://")
    assert ProductionConfig.SQLALCHEMY_ENGINE_OPTIONS["pool_pre_ping"] is True


def test_sqlite_foreign_keys_and_health_db_probe():
    app = create_app("testing")
    with app.app_context():
        fk_state = db.session.execute(text("PRAGMA foreign_keys")).scalar()
        assert fk_state == 1

    client = app.test_client()
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    payload = resp.get_json()
    assert payload["data"]["database"]["dialect"] == "sqlite"
    assert payload["data"]["database"]["status"] == "connected"
