"""Sprint creation, concurrent active-sprint guard, and completion tests."""

from backend.app.extensions import db
from backend.app.models.delivery import Task


def test_sprint_start_single_active_guard_and_completion(client, app, auth_factory):
    _, pm_headers = auth_factory("pm@waresoft.dev", "project_manager")
    _, dev_headers = auth_factory("dev@waresoft.dev", "developer")
    _, c1_headers = auth_factory("c1@acme.io", "client")

    c1_id = client.post(
        "/api/v1/clients",
        json={"company_name": "Acme Corp", "billing_email": "ap@acme.io"},
        headers=c1_headers,
    ).get_json()["data"]["client"]["id"]

    prj = client.post(
        "/api/v1/projects",
        json={"name": "Acme Platform", "client_id": c1_id},
        headers=pm_headers,
    ).get_json()["data"]["project"]

    s1 = client.post(
        f"/api/v1/projects/{prj['code']}/sprints",
        json={"name": "Sprint 24", "goal": "Auth & RBAC hardening", "start_date": "2026-12-21", "end_date": "2027-01-04"},
        headers=pm_headers,
    ).get_json()["data"]["sprint"]

    s2 = client.post(
        f"/api/v1/projects/{prj['code']}/sprints",
        json={"name": "Sprint 25", "goal": "Billing"},
        headers=pm_headers,
    ).get_json()["data"]["sprint"]

    # Developer cannot start sprint
    assert client.post(f"/api/v1/sprints/{s1['id']}/start", headers=dev_headers).status_code == 403

    # Start Sprint 24
    assert client.post(f"/api/v1/sprints/{s1['id']}/start", headers=pm_headers).status_code == 200
    # Second concurrent active sprint blocked -> 409
    assert client.post(f"/api/v1/sprints/{s2['id']}/start", headers=pm_headers).status_code == 409

    # Attach 1 done task (5 pts) and 1 incomplete task (3 pts) to Sprint 24
    with app.app_context():
        db.session.add_all([
            Task(code="T-901", project_id=prj["id"], sprint_id=s1["id"], title="Done Task", status="completed", story_points=5),
            Task(code="T-902", project_id=prj["id"], sprint_id=s1["id"], title="Pending Task", status="in_progress", story_points=3),
        ])
        db.session.commit()

    # Complete Sprint 24 -> 5 completed pts, 1 rolled-over task to backlog
    comp = client.post(f"/api/v1/sprints/{s1['id']}/complete", json={}, headers=pm_headers)
    assert comp.status_code == 200
    body = comp.get_json()["data"]
    assert body["sprint"]["status"] == "completed"
    assert body["sprint"]["committed_points"] == 8
    assert body["sprint"]["completed_points"] == 5
    assert body["rolled_over_tasks"] == 1

    # Now Sprint 25 can start cleanly
    assert client.post(f"/api/v1/sprints/{s2['id']}/start", headers=pm_headers).status_code == 200
