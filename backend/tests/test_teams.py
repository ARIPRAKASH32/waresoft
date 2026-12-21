"""Team CRUD, capacity utilization calculation, and membership RBAC tests."""


def test_team_crud_capacity_and_memberships(client, auth_factory):
    pm_id, pm_headers = auth_factory("pm@waresoft.dev", "project_manager", "PM Lead")
    dev_id, dev_headers = auth_factory("dev@waresoft.dev", "developer", "Datcha Dev")

    # Developer can read teams, cannot create or modify teams
    assert client.get("/api/v1/teams", headers=dev_headers).status_code == 200
    assert (
        client.post("/api/v1/teams", json={"name": "Rogue Squad"}, headers=dev_headers).status_code
        == 403
    )

    create_resp = client.post(
        "/api/v1/teams",
        json={
            "name": "Core Platform Squad",
            "specialization": "Distributed Flask & Cloud Infra",
            "lead_id": pm_id,
            "capacity_hours_week": 80,
        },
        headers=pm_headers,
    )
    assert create_resp.status_code == 201
    team = create_resp.get_json()["data"]["team"]

    # Duplicate team name blocked -> 409
    assert (
        client.post("/api/v1/teams", json={"name": "Core Platform Squad"}, headers=pm_headers).status_code
        == 409
    )

    # Add member -> utilization = 40/80 = 50.0%
    assert (
        client.post(
            f"/api/v1/teams/{team['id']}/members",
            json={"user_id": dev_id, "role_in_team": "Backend Lead", "weekly_hours": 40},
            headers=pm_headers,
        ).status_code
        == 201
    )

    # Duplicate member -> 409
    assert (
        client.post(
            f"/api/v1/teams/{team['id']}/members",
            json={"user_id": dev_id},
            headers=pm_headers,
        ).status_code
        == 409
    )

    fetched = client.get(f"/api/v1/teams/{team['id']}", headers=dev_headers).get_json()["data"]["team"]
    assert fetched["member_count"] == 1
    assert fetched["allocated_hours_week"] == 40
    assert fetched["utilization_pct"] == 50.0

    # Remove member cleanly
    assert client.delete(f"/api/v1/teams/{team['id']}/members/{dev_id}", headers=pm_headers).status_code == 200
    after = client.get(f"/api/v1/teams/{team['id']}", headers=dev_headers).get_json()["data"]["team"]
    assert after["member_count"] == 0
    assert after["utilization_pct"] == 0.0
