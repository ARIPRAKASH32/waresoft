"""Commercial quotation CRUD, server-side line-item math, and client scoping tests."""


def test_quotation_line_items_server_side_totals_and_scoping(client, auth_factory):
    _, finance_headers = auth_factory("finance@waresoft.dev", "finance")
    _, c1_headers = auth_factory("c1@acme.io", "client")
    _, c2_headers = auth_factory("c2@other.io", "client")

    c1_resp = client.post(
        "/api/v1/clients",
        json={"company_name": "Acme Corp", "billing_email": "ap@acme.io"},
        headers=c1_headers,
    )
    c1_id = c1_resp.get_json()["data"]["client"]["id"]

    # Client cannot author quotations directly
    assert (
        client.post(
            "/api/v1/quotations",
            json={"client_id": c1_id, "items": []},
            headers=c1_headers,
        ).status_code
        == 403
    )

    # Finance creates quotation with line items and 10% tax (1000 bps)
    qt_resp = client.post(
        "/api/v1/quotations",
        json={
            "client_id": c1_id,
            "currency": "USD",
            "tax_rate_bps": 1000,
            "valid_until": "2027-01-31",
            "items": [
                {
                    "phase_name": "Discovery & Architecture",
                    "sprint_estimate": "Sprint 1",
                    "quantity": 2,
                    "unit_price_cents": 500000,
                },
                {
                    "phase_name": "Core Backend Engineering",
                    "sprint_estimate": "Sprint 2-4",
                    "quantity": 1,
                    "unit_price_cents": 1500000,
                },
            ],
        },
        headers=finance_headers,
    )
    assert qt_resp.status_code == 201
    qt = qt_resp.get_json()["data"]["quotation"]
    assert qt["quote_number"] == "QT-1041"
    assert qt["subtotal_cents"] == 2500000
    assert qt["tax_cents"] == 250000
    assert qt["total_cents"] == 2750000

    # Add line item & recalculate
    add_item = client.post(
        f"/api/v1/quotations/{qt['quote_number']}/items",
        json={"phase_name": "Load Testing", "quantity": 1, "unit_price_cents": 300000, "tax_rate_bps": 1000},
        headers=finance_headers,
    )
    assert add_item.status_code == 201
    updated = add_item.get_json()["data"]["quotation"]
    assert updated["subtotal_cents"] == 2800000
    assert updated["total_cents"] == 3080000

    # Reject negative price
    assert (
        client.post(
            f"/api/v1/quotations/{qt['id']}/items",
            json={"phase_name": "Bad Line", "quantity": 1, "unit_price_cents": -100},
            headers=finance_headers,
        ).status_code
        == 422
    )

    # Delete item
    item_id = updated["items"][-1]["id"]
    del_item = client.delete(f"/api/v1/quotations/{qt['id']}/items/{item_id}", headers=finance_headers)
    assert del_item.status_code == 200
    assert del_item.get_json()["data"]["quotation"]["subtotal_cents"] == 2500000

    # Client ownership scoping
    assert client.get(f"/api/v1/quotations/{qt['id']}", headers=c1_headers).status_code == 200
    assert client.get(f"/api/v1/quotations/{qt['id']}", headers=c2_headers).status_code == 403
