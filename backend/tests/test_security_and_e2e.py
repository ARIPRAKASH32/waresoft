"""Security hardening (headers, CORS, CSRF) and full 25-module end-to-end journey tests."""

import hashlib
import hmac
import io
import json


def test_security_headers_cors_and_csrf_enforcement(app, auth_factory):
    app.config["CORS_ALLOWED_ORIGINS"] = ["http://localhost:5050"]
    app.config["ENFORCE_CSRF_TOKEN"] = True
    c = app.test_client()

    _, _ = auth_factory("sec@waresoft.dev", "developer", "Sec Dev")
    c.post(
        "/api/v1/auth/login",
        json={"email": "sec@waresoft.dev", "password": "TestSecret#2026"},
    )

    # Security response headers & allowlisted CORS
    health = c.get("/api/v1/health", headers={"Origin": "http://localhost:5050"})
    assert health.headers.get("X-Content-Type-Options") == "nosniff"
    assert health.headers.get("X-Frame-Options") == "DENY"
    assert health.headers.get("Cache-Control") == "no-store"
    assert health.headers.get("Access-Control-Allow-Origin") == "http://localhost:5050"

    untrusted = c.get("/api/v1/health", headers={"Origin": "https://evil.example"})
    assert untrusted.headers.get("Access-Control-Allow-Origin") is None

    # Cross-origin mutation rejected immediately
    bad_origin = c.patch(
        "/api/v1/users/me",
        json={"job_title": "Hacked"},
        headers={"Origin": "https://evil.example"},
    )
    assert bad_origin.status_code == 403

    # Session cookie mutation without X-CSRF-Token fails with 403
    missing_csrf = c.patch("/api/v1/users/me", json={"job_title": "No CSRF"})
    assert missing_csrf.status_code == 403

    # Fetch CSRF token and retry cleanly -> 200
    csrf_token = c.get("/api/v1/auth/csrf-token").get_json()["data"]["csrf_token"]
    valid_csrf = c.patch(
        "/api/v1/users/me",
        json={"job_title": "Verified Dev"},
        headers={"X-CSRF-Token": csrf_token},
    )
    assert valid_csrf.status_code == 200
    assert valid_csrf.get_json()["data"]["user"]["job_title"] == "Verified Dev"


def test_full_end_to_end_delivery_lifecycle(client, app, auth_factory):
    app.config["GITHUB_WEBHOOK_SECRET"] = "e2e_whsec_test_key"

    _, admin_headers = auth_factory("admin@waresoft.dev", "admin", "Root Admin")
    _, pm_headers = auth_factory("pm@waresoft.dev", "project_manager", "Lead PM")
    dev_id, dev_headers = auth_factory("dev@waresoft.dev", "developer", "Datcha Dev")
    _, qa_headers = auth_factory("qa@waresoft.dev", "qa_engineer", "QA Lead")
    _, devops_headers = auth_factory("devops@waresoft.dev", "devops", "SRE Lead")
    _, finance_headers = auth_factory("fin@waresoft.dev", "finance", "Finance Controller")
    c_uid, client_headers = auth_factory("cto@enterprise.io", "client", "Enterprise CTO")

    # 1. Client onboarding & MSA
    client_obj = client.post(
        "/api/v1/clients",
        json={"company_name": "Enterprise One", "billing_email": "ap@enterprise.io", "user_id": c_uid},
        headers=pm_headers,
    ).get_json()["data"]["client"]
    client.post(f"/api/v1/clients/{client_obj['id']}/sign-msa", headers=client_headers)

    # 2. Requirement & Spec PDF upload
    req = client.post(
        "/api/v1/requirements",
        json={"client_id": client_obj["id"], "title": "Core Settlement API", "overview": "End-to-end financial API"},
        headers=client_headers,
    ).get_json()["data"]["requirement"]
    assert (
        client.post(
            f"/api/v1/requirements/{req['code']}/documents",
            data={"file": (io.BytesIO(b"%PDF-1.7\nSpec\n"), "architecture.pdf")},
            content_type="multipart/form-data",
            headers=client_headers,
        ).status_code
        == 201
    )

    # 3. Quotation -> Proposal -> Approval (kicks off PRJ-101)
    qt = client.post(
        "/api/v1/quotations",
        json={
            "requirement_id": req["id"],
            "items": [{"phase_name": "Full E2E Delivery", "quantity": 1, "unit_price_cents": 2000000}],
        },
        headers=finance_headers,
    ).get_json()["data"]["quotation"]
    prop = client.post(
        "/api/v1/proposals",
        json={"quotation_id": qt["id"], "title": "Enterprise Settlement Build", "scope_summary": "Full backend delivery"},
        headers=pm_headers,
    ).get_json()["data"]["proposal"]
    prj = client.post(
        f"/api/v1/proposals/{prop['id']}/approve",
        json={"signature_text": "Approved by Enterprise CTO"},
        headers=client_headers,
    ).get_json()["data"]["project"]

    # 4. Milestone, Sprint, Task & Engineer Assignment
    client.post(f"/api/v1/projects/{prj['id']}/milestones", json={"title": "M1 Alpha"}, headers=pm_headers)
    sp = client.post(f"/api/v1/projects/{prj['id']}/sprints", json={"name": "Sprint 1"}, headers=pm_headers).get_json()[
        "data"
    ]["sprint"]
    task = client.post(
        "/api/v1/tasks",
        json={"project_id": prj["id"], "sprint_id": sp["id"], "title": "Implement payout service", "story_points": 5},
        headers=dev_headers,
    ).get_json()["data"]["task"]
    assert client.post(f"/api/v1/tasks/{task['id']}/assignments", json={"user_id": dev_id}, headers=pm_headers).status_code == 201

    # 5. GitHub connect + signed webhook PR linked to task
    client.post(
        "/api/v1/github/connect",
        json={"project_id": prj["id"], "owner_repo": "ARIPRAKASH32/e2e-repo"},
        headers=devops_headers,
    )
    wh_body = json.dumps(
        {
            "action": "closed",
            "repository": {"full_name": "ARIPRAKASH32/e2e-repo"},
            "pull_request": {
                "number": 10,
                "title": f"{task['code']} Payout API",
                "state": "closed",
                "merged": True,
                "user": {"login": "datcha"},
                "head": {"ref": f"feat/{task['code']}"},
            },
        }
    ).encode("utf-8")
    sig = "sha256=" + hmac.new(b"e2e_whsec_test_key", wh_body, hashlib.sha256).hexdigest()
    assert (
        client.post(
            "/api/v1/github/webhook",
            data=wh_body,
            content_type="application/json",
            headers={"X-GitHub-Event": "pull_request", "X-Hub-Signature-256": sig},
        ).status_code
        == 200
    )

    # 6. QA, Deployment, Maintenance Ticket & SLA, Invoice & Payment, Analytics
    tc = client.post(
        "/api/v1/qa/test-cases",
        json={"project_id": prj["id"], "title": "Verify payout idempotency"},
        headers=qa_headers,
    ).get_json()["data"]["test_case"]
    client.post(f"/api/v1/qa/test-cases/{tc['id']}/execute", json={"execution_status": "passed"}, headers=qa_headers)

    dep = client.post(
        "/api/v1/deployments",
        json={"project_id": prj["id"], "environment": "production"},
        headers=devops_headers,
    ).get_json()["data"]["deployment"]
    client.patch(f"/api/v1/deployments/{dep['id']}", json={"status": "healthy"}, headers=devops_headers)

    client.post(
        "/api/v1/tickets",
        json={"project_id": prj["id"], "subject": "Onboarding guidance", "description": "Need webhook setup doc", "priority": "P3"},
        headers=client_headers,
    )

    inv = client.post(
        "/api/v1/invoices",
        json={"project_id": prj["id"], "items": [{"description": "Delivery Fee", "quantity": 1, "unit_price_cents": 2000000}]},
        headers=finance_headers,
    ).get_json()["data"]["invoice"]
    client.post(
        f"/api/v1/invoices/{inv['id']}/payments",
        json={"amount_cents": 2000000, "transaction_ref": "E2E-WIRE-100"},
        headers=finance_headers,
    )

    ov = client.get("/api/v1/analytics/overview", headers=admin_headers).get_json()["data"]["overview"]
    assert ov["clients"]["active"] == 1
    assert ov["quality_and_ops"]["deployments_healthy"] == 1
    assert ov["quality_and_ops"]["sla_compliance_pct"] == 100.0
    assert ov["finance"]["collected_cents"] == 2000000
