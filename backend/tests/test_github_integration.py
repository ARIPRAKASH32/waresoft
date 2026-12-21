"""GitHub integration secret redaction, HMAC webhook signature, and event ingestion tests."""

import hashlib
import hmac
import json

from backend.app.models.engineering import Commit, PullRequest


def _sign(body: bytes, secret: str) -> str:
    return "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()


def test_github_secret_redaction_and_hmac_webhook_events(client, app, auth_factory):
    app.config["GITHUB_TOKEN"] = "ghp_super_secret_token_never_leak"
    app.config["GITHUB_WEBHOOK_SECRET"] = "whsec_waresoft_hmac_key_2026"

    _, devops_headers = auth_factory("devops@waresoft.dev", "devops")
    _, pm_headers = auth_factory("pm@waresoft.dev", "project_manager")
    _, c1_headers = auth_factory("c1@acme.io", "client")

    c1_id = client.post(
        "/api/v1/clients",
        json={"company_name": "Acme Corp", "billing_email": "ap@acme.io"},
        headers=c1_headers,
    ).get_json()["data"]["client"]["id"]

    prj = client.post(
        "/api/v1/projects",
        json={"name": "Acme Engine", "client_id": c1_id},
        headers=pm_headers,
    ).get_json()["data"]["project"]

    task = client.post(
        "/api/v1/tasks",
        json={"project_id": prj["id"], "title": "Harden webhook verifier"},
        headers=pm_headers,
    ).get_json()["data"]["task"]

    # Connect repository
    conn_resp = client.post(
        "/api/v1/github/connect",
        json={"project_id": prj["id"], "owner_repo": "ARIPRAKASH32/waresoft", "webhook_secret": "local-secret"},
        headers=devops_headers,
    )
    assert conn_resp.status_code == 201
    assert conn_resp.get_json()["data"]["repository"]["webhook_configured"] is True

    # Status never exposes secret strings
    status_resp = client.get("/api/v1/github/status", headers=devops_headers)
    assert status_resp.status_code == 200
    raw_status_text = status_resp.get_data(as_text=True)
    assert "ghp_super_secret_token_never_leak" not in raw_status_text
    assert "whsec_waresoft_hmac_key_2026" not in raw_status_text
    assert status_resp.get_json()["data"]["integration"]["api_token_configured"] is True

    # Invalid/missing HMAC signature rejected with 401
    bad_wh = client.post(
        "/api/v1/github/webhook",
        data=b'{"zen":"broken"}',
        content_type="application/json",
        headers={"X-GitHub-Event": "ping", "X-Hub-Signature-256": "sha256=deadbeef"},
    )
    assert bad_wh.status_code == 401

    # Valid signed pull_request event creates PR linked to T-201
    pr_payload = json.dumps(
        {
            "action": "opened",
            "repository": {"full_name": "ARIPRAKASH32/waresoft"},
            "pull_request": {
                "number": 88,
                "title": f"{task['code']} Implement HMAC webhook parser",
                "state": "open",
                "user": {"login": "datcha-dev"},
                "head": {"ref": f"feat/{task['code'].lower()}-webhooks"},
                "additions": 140,
                "deletions": 12,
            },
        }
    ).encode("utf-8")
    wh_pr = client.post(
        "/api/v1/github/webhook",
        data=pr_payload,
        content_type="application/json",
        headers={
            "X-GitHub-Event": "pull_request",
            "X-Hub-Signature-256": _sign(pr_payload, app.config["GITHUB_WEBHOOK_SECRET"]),
        },
    )
    assert wh_pr.status_code == 200
    assert wh_pr.get_json()["data"]["linked_task_id"] == task["db_id"]

    # Signed push event ingests commit
    push_payload = json.dumps(
        {
            "repository": {"full_name": "ARIPRAKASH32/waresoft"},
            "commits": [
                {"id": "abc123def4567890", "message": "feat: verify github hmac", "author": {"name": "Datcha"}}
            ],
        }
    ).encode("utf-8")
    wh_push = client.post(
        "/api/v1/github/webhook",
        data=push_payload,
        content_type="application/json",
        headers={
            "X-GitHub-Event": "push",
            "X-Hub-Signature-256": _sign(push_payload, app.config["GITHUB_WEBHOOK_SECRET"]),
        },
    )
    assert wh_push.status_code == 200
    assert wh_push.get_json()["data"]["commits_ingested"] == 1

    with app.app_context():
        assert PullRequest.query.filter_by(pr_number=88).first() is not None
        assert Commit.query.filter_by(sha="abc123def4567890").first() is not None
