"""Task lifecycle, Kanban board grouping, and sprint velocity sync tests."""


def test_task_crud_kanban_board_and_sprint_sync(client, auth_factory):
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
        json={"name": "Acme Core", "client_id": c1_id},
        headers=pm_headers,
    ).get_json()["data"]["project"]

    sp = client.post(
        f"/api/v1/projects/{prj['id']}/sprints",
        json={"name": "Sprint 1"},
        headers=pm_headers,
    ).get_json()["data"]["sprint"]

    # Create two tasks in Sprint 1
    t1 = client.post(
        "/api/v1/tasks",
        json={"project_id": prj["id"], "sprint_id": sp["id"], "title": "Implement JWT middleware", "priority": "high", "story_points": 5},
        headers=dev_headers,
    ).get_json()["data"]["task"]
    assert t1["code"] == "T-201"

    t2 = client.post(
        "/api/v1/tasks",
        json={"project_id": prj["id"], "sprint_id": sp["id"], "title": "Add OpenAPI schema docs", "priority": "medium", "story_points": 3, "status": "in_progress"},
        headers=dev_headers,
    ).get_json()["data"]["task"]

    # Move T-201 through code_review -> completed
    upd = client.patch(
        f"/api/v1/tasks/{t1['code']}",
        json={"status": "completed", "position": 1},
        headers=dev_headers,
    )
    assert upd.status_code == 200
    assert upd.get_json()["data"]["task"]["status"] == "completed"

    # Kanban board grouping matches UI columns
    kanban = client.get(f"/api/v1/tasks/kanban?project_id={prj['id']}", headers=dev_headers)
    assert kanban.status_code == 200
    cols = kanban.get_json()["data"]["columns"]
    assert [c["code"] for c in cols["completed"]] == ["T-201"]
    assert [c["code"] for c in cols["in_progress"]] == ["T-202"]

    # Sprint points synced automatically (8 committed, 5 completed)
    sprints = client.get(f"/api/v1/projects/{prj['id']}/sprints", headers=dev_headers).get_json()["data"]["sprints"]
    assert sprints[0]["committed_points"] == 8
    assert sprints[0]["completed_points"] == 5

    # Reject cross-project sprint assignment
    assert (
        client.post(
            "/api/v1/tasks",
            json={"project_id": prj["id"], "sprint_id": 9999, "title": "Bad Task"},
            headers=dev_headers,
        ).status_code
        == 422
    )

    # Delete task cleanly
    assert client.delete(f"/api/v1/tasks/{t2['id']}", headers=pm_headers).status_code == 200
