"""Milestone CRUD and automatic project progress synchronization tests."""


def test_milestone_lifecycle_and_project_progress_rollup(client, auth_factory):
    _, pm_headers = auth_factory("pm@waresoft.dev", "project_manager")
    _, c1_headers = auth_factory("c1@acme.io", "client")

    c1_id = client.post(
        "/api/v1/clients",
        json={"company_name": "Acme Corp", "billing_email": "ap@acme.io"},
        headers=c1_headers,
    ).get_json()["data"]["client"]["id"]

    prj = client.post(
        "/api/v1/projects",
        json={"name": "Acme API Suite", "client_id": c1_id, "budget_cents": 5000000},
        headers=pm_headers,
    ).get_json()["data"]["project"]

    # Create two milestones
    m1 = client.post(
        f"/api/v1/projects/{prj['code']}/milestones",
        json={"title": "M1: Core Auth & Schema", "due_date": "2027-01-15", "amount_cents": 2500000},
        headers=pm_headers,
    ).get_json()["data"]["milestone"]

    m2 = client.post(
        f"/api/v1/projects/{prj['code']}/milestones",
        json={"title": "M2: Cloud Cutover", "due_date": "2027-02-15", "amount_cents": 2500000},
        headers=pm_headers,
    ).get_json()["data"]["milestone"]

    # Complete M1 -> project progress should roll up to 50%
    comp1 = client.post(f"/api/v1/milestones/{m1['id']}/complete", headers=pm_headers)
    assert comp1.status_code == 200
    assert comp1.get_json()["data"]["milestone"]["progress_pct"] == 100
    assert comp1.get_json()["data"]["project_progress_pct"] == 50

    # Update M2 to 50% -> project progress rolls up to 75%
    upd2 = client.patch(
        f"/api/v1/milestones/{m2['id']}",
        json={"status": "in_progress", "progress_pct": 50},
        headers=pm_headers,
    )
    assert upd2.get_json()["data"]["project_progress_pct"] == 75

    # Client can read milestones but cannot write
    assert client.get(f"/api/v1/projects/{prj['id']}/milestones", headers=c1_headers).status_code == 200
    assert client.post(f"/api/v1/milestones/{m2['id']}/complete", headers=c1_headers).status_code == 403

    # Delete M2 -> only M1 (100%) remains -> 100%
    del2 = client.delete(f"/api/v1/milestones/{m2['id']}", headers=pm_headers)
    assert del2.status_code == 200
    assert del2.get_json()["data"]["project_progress_pct"] == 100
