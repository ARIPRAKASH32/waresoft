"""Repository, pull request, and commit tracking API tests."""


def test_repository_pr_merge_and_commit_tracking(client, auth_factory):
    _, dev_headers = auth_factory("dev@waresoft.dev", "developer")
    _, pm_headers = auth_factory("pm@waresoft.dev", "project_manager")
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
        json={"project_id": prj["id"], "title": "Build repo tracker"},
        headers=dev_headers,
    ).get_json()["data"]["task"]

    # Register repo
    repo = client.post(
        "/api/v1/repositories",
        json={"project_id": prj["id"], "owner_repo": "ARIPRAKASH32/waresoft-backend"},
        headers=dev_headers,
    ).get_json()["data"]["repository"]

    # Client cannot view/create engineering repos (no repositories:read/write)
    assert client.get("/api/v1/repositories", headers=c1_headers).status_code == 403

    # Record PR linking T-201
    pr_resp = client.post(
        f"/api/v1/repositories/{repo['id']}/pull-requests",
        json={
            "pr_number": 42,
            "title": "01 Flask project setup",
            "branch_name": f"feat/{task['code'].lower()}-setup",
            "additions": 320,
            "deletions": 15,
        },
        headers=dev_headers,
    )
    assert pr_resp.status_code == 201
    pr = pr_resp.get_json()["data"]["pull_request"]
    assert pr["task_id"] == task["db_id"]

    # Duplicate PR number -> 409
    assert (
        client.post(
            f"/api/v1/repositories/{repo['id']}/pull-requests",
            json={"pr_number": 42, "title": "Dup", "branch_name": "dup"},
            headers=dev_headers,
        ).status_code
        == 409
    )

    # Record commit and merge PR
    c_resp = client.post(
        f"/api/v1/repositories/{repo['id']}/commits",
        json={"sha": "9b10618deadbeef", "message": "feat: add flask app", "pull_request_id": pr["id"]},
        headers=dev_headers,
    )
    assert c_resp.status_code == 201

    merge_resp = client.patch(
        f"/api/v1/pull-requests/{pr['id']}",
        json={"status": "merged"},
        headers=dev_headers,
    )
    assert merge_resp.status_code == 200
    assert merge_resp.get_json()["data"]["pull_request"]["merged_at"] is not None

    # Sync summary reflects counts
    sync_resp = client.post(f"/api/v1/repositories/{repo['id']}/sync", headers=dev_headers)
    assert sync_resp.status_code == 200
    assert sync_resp.get_json()["data"]["total_commits"] == 1
    assert sync_resp.get_json()["data"]["open_pull_requests"] == 0
