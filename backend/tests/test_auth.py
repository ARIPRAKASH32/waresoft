"""Authentication, session, JWT, and password recovery endpoint tests."""

from backend.app.models.auth import User


def test_register_login_me_and_logout_flow(client, app):
    reg_resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": "Datcha.Dev@waresoft.dev",
            "password": "StrongPassword#2026",
            "full_name": "Datcha Backend",
            "organization_name": "WareSoft",
            "role": "developer",
        },
    )
    assert reg_resp.status_code == 201
    reg_data = reg_resp.get_json()
    assert reg_data["success"] is True
    assert reg_data["data"]["user"]["email"] == "datcha.dev@waresoft.dev"
    assert reg_data["data"]["user"]["roles"] == ["developer"]
    assert "password_hash" not in reg_data["data"]["user"]

    with app.app_context():
        u = User.query.filter_by(email="datcha.dev@waresoft.dev").first()
        assert u is not None
        assert u.password_hash != "StrongPassword#2026"
        assert u.password_hash.startswith("scrypt:")

    dup = client.post(
        "/api/v1/auth/register",
        json={"email": "datcha.dev@waresoft.dev", "password": "StrongPassword#2026"},
    )
    assert dup.status_code == 409

    bad_pw = client.post(
        "/api/v1/auth/register",
        json={"email": "short@waresoft.dev", "password": "123"},
    )
    assert bad_pw.status_code == 422

    # Unauthenticated /me fails cleanly
    assert client.get("/api/v1/auth/me").status_code == 401

    # Login via /api/auth/login (frontend compatibility endpoint)
    bad_login = client.post(
        "/api/auth/login",
        json={"email": "datcha.dev@waresoft.dev", "password": "WrongPassword!"},
    )
    assert bad_login.status_code == 401

    login_resp = client.post(
        "/api/auth/login",
        json={"email": "datcha.dev@waresoft.dev", "password": "StrongPassword#2026"},
    )
    assert login_resp.status_code == 200
    login_data = login_resp.get_json()
    assert login_data["redirect"] == "/projects"
    token = login_data["data"]["token"]

    # Session auth works
    me_session = client.get("/api/v1/auth/me")
    assert me_session.status_code == 200
    assert me_session.get_json()["data"]["user"]["email"] == "datcha.dev@waresoft.dev"

    # Logout clears session
    logout_resp = client.post("/api/auth/logout")
    assert logout_resp.status_code == 200
    assert logout_resp.get_json()["redirect"] == "/login"
    assert client.get("/api/v1/auth/me").status_code == 401

    # Bearer JWT still works independently
    me_jwt = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_jwt.status_code == 200
    assert me_jwt.get_json()["data"]["user"]["email"] == "datcha.dev@waresoft.dev"


def test_password_reset_flow(client):
    client.post(
        "/api/v1/auth/register",
        json={"email": "ari@waresoft.dev", "password": "OldPassword#123", "full_name": "Ari Prakash"},
    )
    forgot = client.post("/api/v1/auth/forgot-password", json={"email": "ari@waresoft.dev"})
    assert forgot.status_code == 200
    token = forgot.get_json()["data"]["reset_token"]

    reset = client.post(
        "/api/v1/auth/reset-password",
        json={"token": token, "new_password": "NewPassword#999"},
    )
    assert reset.status_code == 200

    assert (
        client.post(
            "/api/v1/auth/login",
            json={"email": "ari@waresoft.dev", "password": "OldPassword#123"},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"email": "ari@waresoft.dev", "password": "NewPassword#999"},
        ).status_code
        == 200
    )
