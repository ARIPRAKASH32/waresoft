"""Proposal approval/rejection, digital signature, and project kickoff tests."""


def test_proposal_approval_rejection_and_project_kickoff(client, auth_factory):
    _, pm_headers = auth_factory("pm@waresoft.dev", "project_manager")
    _, dev_headers = auth_factory("dev@waresoft.dev", "developer")
    _, c1_headers = auth_factory("buyer1@acme.io", "client")
    _, c2_headers = auth_factory("buyer2@beta.io", "client")

    req_resp = client.post(
        "/api/v1/requirements",
        json={
            "title": "Enterprise Cloud Core",
            "overview": "Multi-tenant microservice cluster with automated canary deploys.",
        },
        headers=c1_headers,
    )
    req = req_resp.get_json()["data"]["requirement"]

    qt_resp = client.post(
        "/api/v1/quotations",
        json={
            "requirement_id": req["id"],
            "items": [{"phase_name": "Full Delivery", "quantity": 1, "unit_price_cents": 8500000}],
        },
        headers=pm_headers,
    )
    qt_id = qt_resp.get_json()["data"]["quotation"]["id"]

    # Create proposal
    prop_resp = client.post(
        "/api/v1/proposals",
        json={
            "quotation_id": qt_id,
            "title": "Acme Cloud Core Delivery",
            "scope_summary": "Complete API platform, PostgreSQL/MySQL migration, and SRE automation.",
        },
        headers=pm_headers,
    )
    assert prop_resp.status_code == 201
    prop = prop_resp.get_json()["data"]["proposal"]
    assert prop["proposal_code"] == "PROP-2001"

    # Developer lacks proposals:approve; unrelated client receives 403
    assert (
        client.post(
            f"/api/v1/proposals/{prop['id']}/approve",
            json={"signature_text": "Dev Sign"},
            headers=dev_headers,
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/proposals/{prop['id']}/approve",
            json={"signature_text": "Unauthorized"},
            headers=c2_headers,
        ).status_code
        == 403
    )

    # Signature is mandatory
    assert (
        client.post(
            f"/api/v1/proposals/{prop['id']}/approve",
            json={"comments": "Looks good"},
            headers=c1_headers,
        ).status_code
        == 422
    )

    # Client approves with digital signature -> auto-creates project & approves quotation/req
    approve_resp = client.post(
        f"/api/v1/proposals/{prop['proposal_code']}/approve",
        json={"signature_text": "Signed by CTO Acme", "comments": "Proceed with Sprint 1"},
        headers=c1_headers,
    )
    assert approve_resp.status_code == 200
    body = approve_resp.get_json()["data"]
    assert body["proposal"]["status"] == "approved"
    assert body["proposal"]["approvals"][0]["signature_text"] == "Signed by CTO Acme"
    assert body["project"]["code"] == "PRJ-101"
    assert body["project"]["budget_cents"] == 8500000

    # Duplicate decision returns 409 Conflict
    assert (
        client.post(
            f"/api/v1/proposals/{prop['id']}/reject",
            json={"signature_text": "Changed mind"},
            headers=c1_headers,
        ).status_code
        == 409
    )

    # Linked requirement moved to approved
    refetched_req = client.get(f"/api/v1/requirements/{req['id']}", headers=c1_headers).get_json()["data"][
        "requirement"
    ]
    assert refetched_req["status"] == "Approved"
