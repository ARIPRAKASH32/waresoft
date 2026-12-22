"""Client requirement intake API tests: RFP codes, filters, scoping, and lifecycle."""


def test_requirements_crud_filtering_and_scoping(client, auth_factory):
    _, pm_headers = auth_factory("pm@waresot.dev", "project_manager", "PM Lead")
    _, qa_headers = auth_factory("qa@waresot.dev", "qa_engineer", "QA Lead")
    _, c1_headers = auth_factory("client1@acme.io", "client", "Acme Stakeholder")
    _, c2_headers = auth_factory("client2@beta.io", "client", "Beta Stakeholder")

    # Client submits RFP (auto-provisions linked client record if absent)
    create1 = client.post(
        "/api/v1/requirements",
        json={
            "title": "Cloud Native Payment Gateway",
            "client": "Acme Payments",
            "category": "saas",
            "priority": "critical",
            "budget_band": "$100k - $250k",
            "overview": "Build multi-region settlement gateway with 99.99% SLA and PCI-DSS audit logging.",
        },
        headers=c1_headers,
    )
    assert create1.status_code == 201
    req1 = create1.get_json()["data"]["requirement"]
    assert req1["code"] == "RFP-1001"
    assert req1["priority"] == "Critical"

    # Second client submits RFP
    create2 = client.post(
        "/api/v1/requirements",
        json={
            "title": "Multi-Tenant SaaS Analytics Hub",
            "category": "cloud_migration",
            "priority": "medium",
            "overview": "Migrate analytics web dashboards and billing pipelines to managed cloud software streams.",
        },
        headers=c2_headers,
    )
    assert create2.status_code == 201
    req2 = create2.get_json()["data"]["requirement"]
    assert req2["code"] == "RFP-1002"

    # Client isolation: client1 sees only RFP-1001, receives 403 on RFP-1002
    c1_list = client.get("/api/v1/requirements", headers=c1_headers)
    assert c1_list.status_code == 200
    assert [r["code"] for r in c1_list.get_json()["data"]["requirements"]] == ["RFP-1001"]
    assert client.get(f"/api/v1/requirements/{req2['code']}", headers=c1_headers).status_code == 403

    # Client cannot self-approve requirement
    assert (
        client.patch(
            f"/api/v1/requirements/{req1['code']}",
            json={"status": "approved"},
            headers=c1_headers,
        ).status_code
        == 403
    )

    # PM sees both and can filter by priority & search
    pm_list = client.get("/api/v1/requirements?priority=critical&q=Payment", headers=pm_headers)
    assert pm_list.status_code == 200
    assert pm_list.get_json()["meta"]["total"] == 1

    # PM moves RFP-1001 to scoping -> approved
    upd = client.patch(
        f"/api/v1/requirements/{req1['id']}",
        json={"status": "scoping"},
        headers=pm_headers,
    )
    assert upd.status_code == 200
    assert upd.get_json()["data"]["requirement"]["status"] == "Scoping"

    # QA cannot delete requirements (no requirements:delete)
    assert client.delete(f"/api/v1/requirements/{req2['id']}", headers=qa_headers).status_code == 403

    # PM can delete requirement cleanly
    del_resp = client.delete(f"/api/v1/requirements/{req2['code']}", headers=pm_headers)
    assert del_resp.status_code == 200
    assert client.get(f"/api/v1/requirements/{req2['id']}", headers=pm_headers).status_code == 404
