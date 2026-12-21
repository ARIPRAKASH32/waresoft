"""RBAC seeding, enforcement decorators, and role-permission API tests."""

from backend.app.models.auth import Permission, Role
from backend.app.models.finance_alerts import AuditLog
from backend.app.services.rbac_service import ROLE_DESCRIPTIONS, seed_rbac


def test_rbac_seeding_is_idempotent(app):
    with app.app_context():
        first_roles = Role.query.count()
        first_perms = Permission.query.count()
        assert first_roles == len(ROLE_DESCRIPTIONS)
        assert first_perms >= 40

        second = seed_rbac(commit=True)
        assert second["roles_created"] == 0
        assert second["permissions_created"] == 0
        assert Role.query.count() == first_roles
        assert Permission.query.count() == first_perms


def test_rbac_endpoints_enforce_permissions(client, app, auth_factory):
    # Unauthenticated blocked
    assert client.get("/api/v1/roles").status_code == 401
    assert client.post("/api/v1/roles", json={"name": "auditor"}).status_code == 401

    _, dev_headers = auth_factory("dev@waresoft.dev", "developer")
    _, pm_headers = auth_factory("pm@waresoft.dev", "project_manager")
    _, admin_headers = auth_factory("admin@waresoft.dev", "admin")

    # Developer lacks rbac:read and rbac:manage
    assert client.get("/api/v1/roles", headers=dev_headers).status_code == 403
    assert client.post("/api/v1/roles", json={"name": "auditor"}, headers=dev_headers).status_code == 403

    # Project manager can read roles & permissions, cannot mutate
    roles_resp = client.get("/api/v1/roles", headers=pm_headers)
    assert roles_resp.status_code == 200
    assert len(roles_resp.get_json()["data"]["roles"]) == 7

    perms_resp = client.get("/api/v1/permissions", headers=pm_headers)
    assert perms_resp.status_code == 200
    assert perms_resp.get_json()["meta"]["total"] >= 40
    assert client.post("/api/v1/roles", json={"name": "auditor"}, headers=pm_headers).status_code == 403

    # Admin creates custom role and updates permissions
    create_resp = client.post(
        "/api/v1/roles",
        json={"name": "security_auditor", "description": "Read-only security reviewer", "permissions": ["audit:read"]},
        headers=admin_headers,
    )
    assert create_resp.status_code == 201
    role_id = create_resp.get_json()["data"]["role"]["id"]
    assert create_resp.get_json()["data"]["role"]["permissions"] == ["audit:read"]

    # Duplicate role -> 409
    dup_resp = client.post("/api/v1/roles", json={"name": "security_auditor"}, headers=admin_headers)
    assert dup_resp.status_code == 409

    # Unknown permission -> 422
    bad_perm = client.put(
        f"/api/v1/roles/{role_id}/permissions",
        json={"permissions": ["nonexistent:perm"]},
        headers=admin_headers,
    )
    assert bad_perm.status_code == 422

    # Valid update
    upd_resp = client.put(
        f"/api/v1/roles/{role_id}/permissions",
        json={"permissions": ["audit:read", "analytics:read"]},
        headers=admin_headers,
    )
    assert upd_resp.status_code == 200
    assert set(upd_resp.get_json()["data"]["role"]["permissions"]) == {"audit:read", "analytics:read"}

    with app.app_context():
        denied = AuditLog.query.filter_by(action="rbac.access_denied").count()
        assert denied >= 3
