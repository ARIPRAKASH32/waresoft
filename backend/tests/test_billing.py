"""Invoice line-item calculation, partial/full payment settlement, and idempotency tests."""


def test_invoice_and_idempotent_payment_settlement(client, auth_factory):
    _, finance_headers = auth_factory("finance@waresoft.dev", "finance")
    _, pm_headers = auth_factory("pm@waresoft.dev", "project_manager")
    _, c1_headers = auth_factory("c1@acme.io", "client")
    _, c2_headers = auth_factory("c2@other.io", "client")

    c1_id = client.post(
        "/api/v1/clients",
        json={"company_name": "Acme Corp", "billing_email": "ap@acme.io"},
        headers=c1_headers,
    ).get_json()["data"]["client"]["id"]

    prj = client.post(
        "/api/v1/projects",
        json={"name": "Acme FinOps", "client_id": c1_id},
        headers=pm_headers,
    ).get_json()["data"]["project"]

    # Client cannot issue invoices
    assert (
        client.post(
            "/api/v1/invoices",
            json={"project_id": prj["id"], "items": [{"description": "Fake", "quantity": 1, "unit_price_cents": 100}]},
            headers=c1_headers,
        ).status_code
        == 403
    )

    inv_resp = client.post(
        "/api/v1/invoices",
        json={
            "project_id": prj["id"],
            "tax_rate_bps": 1000,
            "items": [{"description": "Milestone 1 Delivery", "quantity": 1, "unit_price_cents": 1000000}],
        },
        headers=finance_headers,
    )
    assert inv_resp.status_code == 201
    inv = inv_resp.get_json()["data"]["invoice"]
    assert inv["invoice_number"] == "INV-2041"
    assert inv["total_cents"] == 1100000

    # Partial payment -> partial status
    p1 = client.post(
        f"/api/v1/invoices/{inv['invoice_number']}/payments",
        json={"amount_cents": 500000, "transaction_ref": "ACH-001", "method": "ach"},
        headers=finance_headers,
    )
    assert p1.status_code == 201
    assert p1.get_json()["data"]["invoice"]["status"] == "partial"

    # Duplicate transaction_ref -> 409 Conflict
    assert (
        client.post(
            f"/api/v1/invoices/{inv['id']}/payments",
            json={"amount_cents": 100000, "transaction_ref": "ACH-001"},
            headers=finance_headers,
        ).status_code
        == 409
    )

    # Overpayment exceeds balance -> 422
    assert (
        client.post(
            f"/api/v1/invoices/{inv['id']}/payments",
            json={"amount_cents": 700000, "transaction_ref": "ACH-OVER"},
            headers=finance_headers,
        ).status_code
        == 422
    )

    # Remaining balance -> paid
    p2 = client.post(
        f"/api/v1/invoices/{inv['id']}/payments",
        json={"amount_cents": 600000, "transaction_ref": "ACH-002", "method": "wire"},
        headers=finance_headers,
    )
    assert p2.status_code == 201
    assert p2.get_json()["data"]["invoice"]["status"] == "paid"
    assert p2.get_json()["data"]["invoice"]["paid_cents"] == 1100000

    # Cross-client isolation
    assert client.get(f"/api/v1/invoices/{inv['id']}", headers=c1_headers).status_code == 200
    assert client.get(f"/api/v1/invoices/{inv['id']}", headers=c2_headers).status_code == 403
