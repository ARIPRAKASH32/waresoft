"""User management API tests: listing, filtering, CRUD, self-profile, and role assignment."""


def test_user_directory_filtering_and_admin_crud(client, auth_factory):
    _, admin_headers = auth_factory("admin@waresoft.dev", "admin", "Root Admin")
    dev_id, dev_headers = auth_factory("alice@waresoft.dev", "developer", "Alice Dev")
    client_id, client_headers = auth_factory("client@acme.com", "client", "Acme Buyer")

    # Client cannot list all users (no users:read)
    assert client.get("/api/v1/users", headers=client_headers).status_code == 403

    # Developer can read own profile and directory, but cannot create/delete users
    assert client.get(f"/api/v1/users/{dev_id}", headers=dev_headers).status_code == 200
    assert client.post(
        "/api/v1/users",
        json={"email": "new@waresoft.dev", "password": "Password#1"},
        headers=dev_headers,
    ).status_code == 403

    # Client can view self profile, not someone else's
    assert client.get(f"/api/v1/users/{client_id}", headers=client_headers).status_code == 200
    assert client.get(f"/api/v1/users/{dev_id}", headers=client_headers).status_code == 403

    # Admin creates user
    create_resp = client.post(
        "/api/v1/users",
        json={
            "email": "bob.qa@waresoft.dev",
            "password": "QaPassword#2026",
            "full_name": "Bob QA",
            "roles": ["qa_engineer"],
        },
        headers=admin_headers,
    )
    assert create_resp.status_code == 201
    bob_id = create_resp.get_json()["data"]["user"]["id"]
    assert create_resp.get_json()["data"]["user"]["roles"] == ["qa_engineer"]

    # Search and role filter
    search_resp = client.get("/api/v1/users?q=Bob&role=qa_engineer", headers=admin_headers)
    assert search_resp.status_code == 200
    assert search_resp.get_json()["meta"]["total"] == 1
    assert search_resp.get_json()["data"]["users"][0]["email"] == "bob.qa@waresoft.dev"

    # Assign and revoke secondary role
    assign_resp = client.post(
        f"/api/v1/users/{bob_id}/roles",
        json={"role": "developer"},
        headers=admin_headers,
    )
    assert assign_resp.status_code == 200
    assert set(assign_resp.get_json()["data"]["user"]["roles"]) == {"qa_engineer", "developer"}

    # Duplicate role -> 409
    assert (
        client.post(f"/api/v1/users/{bob_id}/roles", json={"role": "developer"}, headers=admin_headers).status_code
        == 409
    )

    revoke_resp = client.delete(f"/api/v1/users/{bob_id}/roles/developer", headers=admin_headers)
    assert revoke_resp.status_code == 200
    assert revoke_resp.get_json()["data"]["user"]["roles"] == ["qa_engineer"]

    # Cannot revoke last role
    assert client.delete(f"/api/v1/users/{bob_id}/roles/qa_engineer", headers=admin_headers).status_code == 400

    # Deactivate user cleanly
    del_resp = client.delete(f"/api/v1/users/{bob_id}", headers=admin_headers)
    assert del_resp.status_code == 200
    assert del_resp.get_json()["data"]["user"]["is_active"] is False

    # Self-profile update works without escalating privileges
    self_resp = client.patch(
        "/api/v1/users/me",
        json={"full_name": "Alice Staff Engineer", "job_title": "Staff Backend Engineer"},
        headers=dev_headers,
    )
    assert self_resp.status_code == 200
    assert self_resp.get_json()["data"]["user"]["full_name"] == "Alice Staff Engineer"
