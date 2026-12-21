"""Project CRUD, filters, client scoping, and project membership allocation tests."""


def test_project_portfolio_crud_and_memberships(client, auth_factory):
    _, pm_headers = auth_factory("pm@waresoft.dev", "project_manager")
    dev_id, dev_headers = auth_factory("dev@waresoft.dev", "developer")
    _, c1_headers = auth_factory("c1@acme.io", "client")
    _, c2_headers = auth_factory("c2@other.io", "client")

    c1_id = client.post(
        "/api/v1/clients",
        json={"company_name": "Acme Payments", "billing_email": "ap@acme.io"},
        headers=c1_headers,
    ).get_json()["data"]["client"]["id"]

    # Developer cannot create project
    assert (
        client.post(
            "/api/v1/projects",
            json={"name": "Unauthorized", "client_id": c1_id},
            headers=dev_headers,
        ).status_code
        == 403
    )

    # PM creates project
    create_resp = client.post(
        "/api/v1/projects",
        json={
            "name": "Acme Core Ledger",
            "client_id": c1_id,
            "domain": "fintech",
            "tech_stack": "Flask + MySQL + Redis",
            "budget_cents": 12000000,
            "start_date": "2026-12-01",
            "target_end_date": "2027-03-01",
        },
        headers=pm_headers,
    )
    assert create_resp.status_code == 201
    prj = create_resp.get_json()["data"]["project"]
    assert prj["code"] == "PRJ-101"

    # Invalid date range rejected
    assert (
        client.post(
            "/api/v1/projects",
            json={
                "name": "Broken Dates",
                "client_id": c1_id,
                "start_date": "2027-02-01",
                "target_end_date": "2027-01-01",
            },
            headers=pm_headers,
        ).status_code
        == 422
    )

    # Domain filter & search
    listed = client.get("/api/v1/projects?domain=fintech&q=Ledger", headers=dev_headers)
    assert listed.status_code == 200
    assert listed.get_json()["meta"]["total"] == 1

    # Add member + duplicate conflict + remove
    mem_resp = client.post(
        f"/api/v1/projects/{prj['code']}/members",
        json={"user_id": dev_id, "project_role": "Backend Lead", "allocation_pct": 80},
        headers=pm_headers,
    )
    assert mem_resp.status_code == 201
    assert (
        client.post(
            f"/api/v1/projects/{prj['id']}/members",
            json={"user_id": dev_id},
            headers=pm_headers,
        ).status_code
        == 409
    )

    assert len(client.get(f"/api/v1/projects/{prj['id']}/members", headers=dev_headers).get_json()["data"]["members"]) == 1
    assert client.delete(f"/api/v1/projects/{prj['id']}/members/{dev_id}", headers=pm_headers).status_code == 200

    # Client ownership check
    assert client.get(f"/api/v1/projects/{prj['id']}", headers=c1_headers).status_code == 200
    assert client.get(f"/api/v1/projects/{prj['id']}", headers=c2_headers).status_code == 403
