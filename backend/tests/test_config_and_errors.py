"""Tests for application factory, environment profiles, and JSON error envelopes."""

from backend.app import create_app


def test_config_profiles_and_overrides():
    dev_app = create_app("development")
    assert dev_app.config["DEBUG"] is True
    assert dev_app.config["TESTING"] is False
    assert dev_app.config["SESSION_COOKIE_HTTPONLY"] is True

    test_app = create_app("testing", {"CUSTOM_FLAG": "yes"})
    assert test_app.config["TESTING"] is True
    assert test_app.config["DEBUG"] is False
    assert test_app.config["CUSTOM_FLAG"] == "yes"

    prod_app = create_app("production", {"SECRET_KEY": "prod-strong-secret-key-0000000001"})
    assert prod_app.config["DEBUG"] is False
    assert prod_app.config["ENV_NAME"] == "production"
    assert prod_app.config["SESSION_COOKIE_SECURE"] is True


def test_health_and_json_error_envelopes():
    app = create_app("testing")
    client = app.test_client()

    health = client.get("/api/v1/health")
    assert health.status_code == 200
    body = health.get_json()
    assert body["data"]["environment"] == "testing"
    assert body["data"]["version"] == "v1"

    missing = client.get("/api/v1/does-not-exist")
    assert missing.status_code == 404
    err_body = missing.get_json()
    assert err_body["success"] is False
    assert err_body["error"]["code"] == "NOT_FOUND"
