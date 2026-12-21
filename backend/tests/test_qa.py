"""QA test case execution, automatic bug creation, and defect triage tests."""


def test_qa_test_cases_execution_and_bug_triage(client, auth_factory):
    _, qa_headers = auth_factory("qa@waresoft.dev", "qa_engineer")
    dev_id, dev_headers = auth_factory("dev@waresoft.dev", "developer")
    _, pm_headers = auth_factory("pm@waresoft.dev", "project_manager")
    _, c1_headers = auth_factory("c1@acme.io", "client")

    c1_id = client.post(
        "/api/v1/clients",
        json={"company_name": "Acme Corp", "billing_email": "ap@acme.io"},
        headers=c1_headers,
    ).get_json()["data"]["client"]["id"]

    prj = client.post(
        "/api/v1/projects",
        json={"name": "Acme QA Suite", "client_id": c1_id},
        headers=pm_headers,
    ).get_json()["data"]["project"]

    # Developer cannot create/execute test cases (test_cases:write is QA/Admin only)
    assert (
        client.post(
            "/api/v1/qa/test-cases",
            json={"project_id": prj["id"], "title": "Unauthorized TC"},
            headers=dev_headers,
        ).status_code
        == 403
    )

    tc_resp = client.post(
        "/api/v1/qa/test-cases",
        json={
            "project_id": prj["id"],
            "suite_name": "Payment Gateway",
            "title": "Reject expired JWT on settlement webhook",
            "steps": "1. Send expired Bearer token\n2. Assert 401",
            "expected_result": "401 UNAUTHORIZED returned",
        },
        headers=qa_headers,
    )
    assert tc_resp.status_code == 201
    tc = tc_resp.get_json()["data"]["test_case"]
    assert tc["case_code"] == "TC-401"

    # Execute failure -> automatically creates linked BUG-501
    exec_resp = client.post(
        f"/api/v1/qa/test-cases/{tc['case_code']}/execute",
        json={"execution_status": "failed", "severity": "critical", "environment": "staging"},
        headers=qa_headers,
    )
    assert exec_resp.status_code == 200
    body = exec_resp.get_json()["data"]
    assert body["test_case"]["execution_status"] == "failed"
    assert body["logged_bug"]["bug_code"] == "BUG-501"
    assert body["logged_bug"]["test_case_id"] == tc["id"]

    # Developer assigns and resolves the bug
    bug_upd = client.patch(
        f"/api/v1/qa/bugs/{body['logged_bug']['bug_code']}",
        json={"assignee_id": dev_id, "status": "resolved"},
        headers=dev_headers,
    )
    assert bug_upd.status_code == 200
    assert bug_upd.get_json()["data"]["bug"]["status"] == "resolved"

    # QA verifies fix and passes test case
    assert (
        client.patch(
            f"/api/v1/qa/bugs/{body['logged_bug']['id']}",
            json={"status": "verified"},
            headers=qa_headers,
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/qa/test-cases/{tc['id']}/execute",
            json={"execution_status": "passed"},
            headers=qa_headers,
        ).get_json()["data"]["test_case"]["execution_status"]
        == "passed"
    )
