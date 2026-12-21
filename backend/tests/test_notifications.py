"""Notification feed, read-state ownership, and sandbox email dispatch tests."""


def test_notifications_dispatch_email_outbox_and_read_states(client, app, auth_factory):
    _, pm_headers = auth_factory("pm@waresoft.dev", "project_manager")
    dev_id, dev_headers = auth_factory("dev@waresoft.dev", "developer")
    c1_id, c1_headers = auth_factory("c1@acme.io", "client")

    # Developer lacks notifications:write
    assert (
        client.post(
            "/api/v1/notifications/dispatch",
            json={"title": "Blocked", "message": "No perm"},
            headers=dev_headers,
        ).status_code
        == 403
    )

    # PM dispatches targeted alert + email copy (newline stripped)
    disp = client.post(
        "/api/v1/notifications/dispatch",
        json={
            "user_ids": [dev_id],
            "category": "release",
            "title": "Release v2.4.0 Scheduled\r\nBcc: evil@attacker.com",
            "message": "Production deployment window starts at 22:00 UTC.",
            "link_url": "/operations",
            "send_email": True,
        },
        headers=pm_headers,
    )
    assert disp.status_code == 201
    assert disp.get_json()["data"]["emails_dispatched"] == 1

    # Verify outbox stripped CRLF headers
    with app.app_context():
        outbox = app.extensions["email_outbox"]
        assert len(outbox) == 1
        assert "\r" not in outbox[0]["subject"]
        assert "\n" not in outbox[0]["subject"]
        assert outbox[0]["to"] == "dev@waresoft.dev"

    # Dev lists unread notifications
    feed = client.get("/api/v1/notifications?unread_only=true", headers=dev_headers)
    assert feed.status_code == 200
    assert feed.get_json()["meta"]["unread_count"] == 1
    notif_id = feed.get_json()["data"]["notifications"][0]["id"]

    # Another user cannot mark dev's notification read
    assert client.post(f"/api/v1/notifications/{notif_id}/read", headers=c1_headers).status_code == 403

    # Dev marks read -> unread count drops to 0
    read_resp = client.post(f"/api/v1/notifications/{notif_id}/read", headers=dev_headers)
    assert read_resp.status_code == 200
    assert read_resp.get_json()["data"]["notification"]["is_read"] is True

    after = client.get("/api/v1/notifications?unread_only=true", headers=dev_headers)
    assert after.get_json()["meta"]["unread_count"] == 0
    assert client.get("/api/v1/notifications", headers=c1_headers).get_json()["meta"]["total"] == 0
