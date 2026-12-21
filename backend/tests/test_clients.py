"""Client organization API tests: CRUD, MSA signing, filters, and ownership checks."""


def test_client_crud_filters_msa_and_ownership(client, auth_factory):
    _, pm_headers = auth_factory("pm@waresoft.dev", "project_manager", "PM Lead")
    _, dev_headers = auth_factory("dev@waresoft.dev", "developer", "Dev Member")
    c1_user_id, c1_headers = auth_factory("buyer1@fintech.io", "client", "Buyer One")
    c2_user_id, c2_headers = auth_factory("buyer2@health.io", "client", "Buyer Two")

    # Developer can read but cannot write clients
    assert client.get("/api/v1/clients", headers=dev_headers).status_code == 200
    assert (
        client.post(
            "/api/v1/clients",
            json={"company_name": "Blocked Corp", "billing_email": "b@corp.com"},
            headers=dev_headers,
        ).status_code
        == 403
    )

    # PM creates two client organizations
    r1 = client.post(
        "/api/v1/clients",
        json={
            "company_name": "Nexus FinTech Ltd",
            "industry": "FinTech",
            "billing_email": "ap@nexusfintech.io",
            "tier": "enterprise",
            "user_id": c1_user_id,
        },
        headers=pm_headers,
    )
    assert r1.status_code == 201
    nexus_id = r1.get_json()["data"]["client"]["id"]
    assert r1.get_json()["data"]["client"]["status"] == "onboarding"

    r2 = client.post(
        "/api/v1/clients",
        json={
            "company_name": "Aegis Health AI",
            "industry": "Healthcare",
            "billing_email": "finance@aegishealth.io",
            "tier": "strategic",
            "user_id": c2_user_id,
        },
        headers=pm_headers,
    )
    assert r2.status_code == 201
    aegis_id = r2.get_json()["data"]["client"]["id"]

    # Filters for PM
    filtered = client.get("/api/v1/clients?tier=enterprise&q=Nexus", headers=pm_headers)
    assert filtered.status_code == 200
    assert filtered.get_json()["meta"]["total"] == 1
    assert filtered.get_json()["data"]["clients"][0]["id"] == nexus_id

    # Multi-tenant isolation for client role
    c1_list = client.get("/api/v1/clients", headers=c1_headers)
    assert c1_list.status_code == 200
    assert [c["id"] for c in c1_list.get_json()["data"]["clients"]] == [nexus_id]

    assert client.get(f"/api/v1/clients/{aegis_id}", headers=c1_headers).status_code == 403
    assert client.get(f"/api/v1/clients/{nexus_id}", headers=c1_headers).status_code == 200

    # Sign MSA activates onboarding client
    sign_resp = client.post(f"/api/v1/clients/{nexus_id}/sign-msa", headers=c1_headers)
    assert sign_resp.status_code == 200
    signed_client = sign_resp.get_json()["data"]["client"]
    assert signed_client["msa_signed_at"] is not None
    assert signed_client["status"] == "active"
    assert client.get(f"/api/v1/clients/{aegis_id}", headers=c2_headers).status_code == 200
