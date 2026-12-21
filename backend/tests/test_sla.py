"""SLA compliance computation, breach detection sweep, and priority target tests."""

from datetime import timedelta

from backend.app.extensions import db
from backend.app.models.base import utcnow
from backend.app.models.operations import SupportTicket


def test_sla_metrics_breach_detection_and_compliance(client, app, auth_factory):
    _, pm_headers = auth_factory("pm@waresoft.dev", "project_manager")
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

    # Create two tickets: one healthy P3, one P1 that we expire past SLA deadline
    t1 = client.post(
        "/api/v1/tickets",
        json={
            "project_id": prj["id"],
            "subject": "Minor UI alignment question",
            "description": "Button padding looks slightly wider on Safari.",
            "priority": "P3",
        },
        headers=c1_headers,
    ).get_json()["data"]["ticket"]

    t2 = client.post(
        "/api/v1/tickets",
        json={
            "project_id": prj["id"],
            "subject": "Database deadlock under load",
            "description": "Critical deadlock seen in production settlement queue.",
            "priority": "P1",
        },
        headers=c1_headers,
    ).get_json()["data"]["ticket"]

    # Force t2 sla_due_at into the past cleanly in DB
    with app.app_context():
        expired = db.session.get(SupportTicket, t2["id"])
        expired.sla_due_at = utcnow() - timedelta(hours=2)
        db.session.commit()

    sweep = client.post("/api/v1/sla/evaluate", headers=pm_headers)
    assert sweep.status_code == 200
    assert sweep.get_json()["data"]["newly_breached"] == 1

    metrics_resp = client.get(f"/api/v1/sla/metrics?project_id={prj['id']}", headers=c1_headers)
    assert metrics_resp.status_code == 200
    sla = metrics_resp.get_json()["data"]["sla"]
    assert sla["total_tickets"] == 2
    assert sla["breached_count"] == 1
    assert sla["sla_compliance_pct"] == 50.0
    assert sla["by_priority"]["P1"]["breached"] == 1
    assert sla["by_priority"]["P3"]["breached"] == 0

    # Per-ticket SLA detail
    detail1 = client.get(f"/api/v1/tickets/{t1['ticket_code']}/sla", headers=c1_headers).get_json()["data"]["sla"]
    assert detail1["health_state"] == "on_track"
    detail2 = client.get(f"/api/v1/tickets/{t2['ticket_code']}/sla", headers=c1_headers).get_json()["data"]["sla"]
    assert detail2["health_state"] == "breached"
