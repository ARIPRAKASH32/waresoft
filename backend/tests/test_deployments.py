"""Release versioning, deployment pipeline triggers, and rollback API tests."""


def test_releases_deployments_and_rollback_workflow(client, auth_factory):
    _, devops_headers = auth_factory("devops@waresoft.dev", "devops")
    _, pm_headers = auth_factory("pm@waresoft.dev", "project_manager")
    _, qa_headers = auth_factory("qa@waresoft.dev", "qa_engineer")
    _, c1_headers = auth_factory("c1@acme.io", "client")

    c1_id = client.post(
        "/api/v1/clients",
        json={"company_name": "Acme Corp", "billing_email": "ap@acme.io"},
        headers=c1_headers,
    ).get_json()["data"]["client"]["id"]

    prj = client.post(
        "/api/v1/projects",
        json={"name": "Acme Cloud", "client_id": c1_id},
        headers=pm_headers,
    ).get_json()["data"]["project"]

    # QA cannot trigger deployment or manage releases
    assert (
        client.post(
            "/api/v1/releases",
            json={"project_id": prj["id"], "version_tag": "v2.4.0", "commit_sha": "9b10618"},
            headers=qa_headers,
        ).status_code
        == 403
    )

    rel = client.post(
        "/api/v1/releases",
        json={"project_id": prj["id"], "version_tag": "v2.4.0", "commit_sha": "9b10618", "changelog": "RBAC + API suite"},
        headers=devops_headers,
    ).get_json()["data"]["release"]
    assert rel["status"] == "ready"

    # Trigger production deploy -> dep-8801
    dep_resp = client.post(
        "/api/v1/deployments",
        json={"project_id": prj["id"], "release_id": rel["id"], "environment": "production"},
        headers=devops_headers,
    )
    assert dep_resp.status_code == 201
    dep = dep_resp.get_json()["data"]["deployment"]
    assert dep["deploy_code"] == "dep-8801"
    assert dep["commit_sha"] == "9b10618"

    # PM lacks deployments:manage for healthy promotion / rollback
    assert (
        client.patch(
            f"/api/v1/deployments/{dep['deploy_code']}",
            json={"status": "healthy"},
            headers=pm_headers,
        ).status_code
        == 403
    )

    # DevOps promotes production deployment to healthy -> release becomes released
    healthy = client.patch(
        f"/api/v1/deployments/{dep['deploy_code']}",
        json={"status": "healthy", "health_check_url": "https://api.waresoft.dev/api/v1/health"},
        headers=devops_headers,
    )
    assert healthy.status_code == 200
    assert healthy.get_json()["data"]["deployment"]["finished_at"] is not None

    rel_check = client.get(f"/api/v1/releases?project_id={prj['id']}", headers=qa_headers).get_json()["data"][
        "releases"
    ][0]
    assert rel_check["status"] == "released"

    # Rollback endpoint
    rb = client.post(f"/api/v1/deployments/{dep['deploy_code']}/rollback", headers=devops_headers)
    assert rb.status_code == 200
    assert rb.get_json()["data"]["deployment"]["status"] == "rolled_back"
