"""Executive analytics overview, sprint velocity, finance report, and audit log tests."""


def test_analytics_overview_velocity_finance_and_audit_logs(client, auth_factory):
    _, pm_headers = auth_factory("pm@waresoft.dev", "project_manager")
    _, finance_headers = auth_factory("finance@waresoft.dev", "finance")
    _, dev_headers = auth_factory("dev@waresoft.dev", "developer")
    _, c1_headers = auth_factory("c1@acme.io", "client")

    # Populate client -> project -> sprint -> task -> invoice -> payment
    c1_id = client.post(
        "/api/v1/clients",
        json={"company_name": "Acme Corp", "billing_email": "ap@acme.io"},
        headers=c1_headers,
    ).get_json()["data"]["client"]["id"]

    prj = client.post(
        "/api/v1/projects",
        json={"name": "Acme Analytics Target", "client_id": c1_id, "budget_cents": 2000000},
        headers=pm_headers,
    ).get_json()["data"]["project"]

    sp = client.post(
        f"/api/v1/projects/{prj['id']}/sprints",
        json={"name": "Sprint 10"},
        headers=pm_headers,
    ).get_json()["data"]["sprint"]
    client.post(f"/api/v1/sprints/{sp['id']}/start", headers=pm_headers)

    t1 = client.post(
        "/api/v1/tasks",
        json={"project_id": prj["id"], "sprint_id": sp["id"], "title": "Completed story", "story_points": 8, "status": "completed"},
        headers=dev_headers,
    ).get_json()["data"]["task"]
    assert t1["status"] == "completed"
    client.post(f"/api/v1/sprints/{sp['id']}/complete", json={}, headers=pm_headers)

    inv = client.post(
        "/api/v1/invoices",
        json={
            "project_id": prj["id"],
            "items": [{"description": "Phase 1 Fee", "quantity": 1, "unit_price_cents": 500000}],
        },
        headers=finance_headers,
    ).get_json()["data"]["invoice"]

    client.post(
        f"/api/v1/invoices/{inv['id']}/payments",
        json={"amount_cents": 300000, "transaction_ref": "WIRE-AN-1"},
        headers=finance_headers,
    )

    # Client blocked from internal analytics
    assert client.get("/api/v1/analytics/overview", headers=c1_headers).status_code == 403
    # Developer blocked from finance & audit logs
    assert client.get("/api/v1/analytics/finance", headers=dev_headers).status_code == 403
    assert client.get("/api/v1/audit-logs", headers=dev_headers).status_code == 403

    # Overview check
    ov = client.get("/api/v1/analytics/overview", headers=pm_headers)
    assert ov.status_code == 200
    data = ov.get_json()["data"]["overview"]
    assert data["delivery"]["projects_active"] == 1
    assert data["delivery"]["tasks_completed"] == 1
    assert data["finance"]["billed_cents"] == 500000
    assert data["finance"]["collected_cents"] == 300000
    assert data["finance"]["outstanding_cents"] == 200000

    # Velocity check
    vel = client.get(f"/api/v1/analytics/velocity?project_id={prj['id']}", headers=dev_headers)
    assert vel.status_code == 200
    assert vel.get_json()["data"]["velocity"]["average_completed_velocity"] == 8.0

    # Finance report check
    fin = client.get(f"/api/v1/analytics/finance?project_id={prj['id']}", headers=finance_headers)
    assert fin.status_code == 200
    assert fin.get_json()["data"]["finance"]["outstanding_cents"] == 200000

    # Audit log reader returns payment & project records
    logs = client.get("/api/v1/audit-logs?action=payment.recorded", headers=pm_headers)
    assert logs.status_code == 200
    assert logs.get_json()["meta"]["total"] == 1
