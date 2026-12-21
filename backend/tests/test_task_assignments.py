"""Task assignment RBAC, notification dispatch, and duplicate-prevention tests."""

from backend.app.models.finance_alerts import Notification


def test_task_assignments_notifications_and_conflicts(client, app, auth_factory):
    _, pm_headers = auth_factory("pm@waresoft.dev", "project_manager", "PM Lead")
    dev_id, dev_headers = auth_factory("dev@waresoft.dev", "developer", "Ari Prakash")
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

    task = client.post(
        "/api/v1/tasks",
        json={"project_id": prj["id"], "title": "Configure DB connection pool"},
        headers=pm_headers,
    ).get_json()["data"]["task"]

    # Developer lacks tasks:assign
    assert (
        client.post(
            f"/api/v1/tasks/{task['code']}/assignments",
            json={"user_id": dev_id},
            headers=dev_headers,
        ).status_code
        == 403
    )

    # PM assigns task to developer
    assign_resp = client.post(
        f"/api/v1/tasks/{task['code']}/assignments",
        json={"user_id": dev_id},
        headers=pm_headers,
    )
    assert assign_resp.status_code == 201

    # Duplicate assignment -> 409
    assert (
        client.post(
            f"/api/v1/tasks/{task['id']}/assignments",
            json={"user_id": dev_id},
            headers=pm_headers,
        ).status_code
        == 409
    )

    # Assignment list & in-app notification created
    list_resp = client.get(f"/api/v1/tasks/{task['code']}/assignments", headers=dev_headers)
    assert list_resp.status_code == 200
    assert list_resp.get_json()["data"]["assignments"][0]["assignee_email"] == "dev@waresoft.dev"

    with app.app_context():
        notif = Notification.query.filter_by(user_id=dev_id, category="task_assignment").first()
        assert notif is not None
        assert task["code"] in notif.title

    # Unassign succeeds cleanly
    assert client.delete(f"/api/v1/tasks/{task['code']}/assignments/{dev_id}", headers=pm_headers).status_code == 200
    assert client.delete(f"/api/v1/tasks/{task['code']}/assignments/{dev_id}", headers=pm_headers).status_code == 404
