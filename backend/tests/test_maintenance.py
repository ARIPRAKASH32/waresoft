"""Maintenance ticket lifecycle, priority SLA defaults, and internal-comment redaction tests."""


def test_support_tickets_and_internal_comment_redaction(client, auth_factory):
    _, pm_headers = auth_factory("pm@waresoft.dev", "project_manager")
    dev_id, dev_headers = auth_factory("dev@waresoft.dev", "developer")
    _, c1_headers = auth_factory("c1@acme.io", "client")
    _, c2_headers = auth_factory("c2@other.io", "client")

    c1_id = client.post(
        "/api/v1/clients",
        json={"company_name": "Acme Corp", "billing_email": "ap@acme.io"},
        headers=c1_headers,
    ).get_json()["data"]["client"]["id"]

    prj = client.post(
        "/api/v1/projects",
        json={"name": "Acme Gateway", "client_id": c1_id},
        headers=pm_headers,
    ).get_json()["data"]["project"]

    # Client opens P1 critical support ticket -> 4h SLA
    t_resp = client.post(
        "/api/v1/tickets",
        json={
            "project_id": prj["id"],
            "subject": "Settlement webhook returning 502 on eu-west-1",
            "description": "Production payment callbacks started returning upstream timeout at 11:00 UTC.",
            "priority": "P1",
        },
        headers=c1_headers,
    )
    assert t_resp.status_code == 201
    ticket = t_resp.get_json()["data"]["ticket"]
    assert ticket["ticket_code"] == "INC-3001"
    assert ticket["sla_target_hours"] == 4

    # Other client blocked (403)
    assert client.get(f"/api/v1/tickets/{ticket['ticket_code']}", headers=c2_headers).status_code == 403

    # Client cannot post internal notes
    assert (
        client.post(
            f"/api/v1/tickets/{ticket['ticket_code']}/comments",
            json={"body": "Sneaky internal", "is_internal": True},
            headers=c1_headers,
        ).status_code
        == 403
    )

    # Developer posts both internal note and public reply
    assert (
        client.post(
            f"/api/v1/tickets/{ticket['ticket_code']}/comments",
            json={"body": "Internal trace: Redis connection pool exhausted", "is_internal": True},
            headers=dev_headers,
        ).status_code
        == 201
    )
    assert (
        client.post(
            f"/api/v1/tickets/{ticket['ticket_code']}/comments",
            json={"body": "We identified the bottleneck and are scaling workers now.", "is_internal": False},
            headers=dev_headers,
        ).status_code
        == 201
    )

    # Client sees ONLY public reply (1 comment), staff sees both (2 comments)
    c1_view = client.get(f"/api/v1/tickets/{ticket['ticket_code']}", headers=c1_headers).get_json()["data"]["ticket"]
    assert len(c1_view["comments"]) == 1
    assert c1_view["first_responded_at"] is not None

    dev_view = client.get(f"/api/v1/tickets/{ticket['id']}", headers=dev_headers).get_json()["data"]["ticket"]
    assert len(dev_view["comments"]) == 2

    # Assign and resolve ticket
    res = client.patch(
        f"/api/v1/tickets/{ticket['id']}",
        json={"assignee_id": dev_id, "status": "resolved"},
        headers=pm_headers,
    )
    assert res.status_code == 200
    assert res.get_json()["data"]["ticket"]["resolved_at"] is not None
