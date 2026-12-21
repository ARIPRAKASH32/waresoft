"""Billing invoices and payment settlement REST API routes."""

from flask import Blueprint, g, request

from backend.app.services.billing_service import (
    create_invoice,
    list_invoices,
    list_payments,
    record_payment,
    resolve_invoice_or_404,
    update_invoice,
)
from backend.app.utils.decorators import require_permissions
from backend.app.utils.responses import err, ok
from backend.app.utils.validation import ValidationError, get_json_body, parse_pagination, require_fields

billing_bp = Blueprint("billing_api", __name__)


def _bill_err(exc: ValidationError):
    code_map = {403: "FORBIDDEN", 404: "NOT_FOUND", 409: "CONFLICT", 422: "VALIDATION_ERROR"}
    return err(code_map.get(exc.status, "BAD_REQUEST"), exc.message, exc.status, exc.details)


@billing_bp.get("/api/v1/invoices")
@require_permissions("invoices:read")
def api_list_invoices():
    page, per_page = parse_pagination()
    pid_raw = request.args.get("project_id")
    cid_raw = request.args.get("client_id")
    items, meta = list_invoices(
        g.current_user,
        project_id=int(pid_raw) if pid_raw and pid_raw.isdigit() else None,
        client_id=int(cid_raw) if cid_raw and cid_raw.isdigit() else None,
        status=request.args.get("status", ""),
        search=request.args.get("q", ""),
        page=page,
        per_page=per_page,
    )
    return ok({"invoices": items}, meta=meta)


@billing_bp.post("/api/v1/invoices")
@require_permissions("invoices:write")
def api_create_invoice():
    try:
        data = get_json_body()
        require_fields(data, ["project_id", "items"])
        inv = create_invoice(data, g.current_user)
        return ok({"invoice": inv.to_dict()}, message=f"Invoice {inv.invoice_number} issued.", status=201)
    except ValidationError as exc:
        return _bill_err(exc)


@billing_bp.get("/api/v1/invoices/<string:ident>")
@require_permissions("invoices:read")
def api_get_invoice(ident: str):
    try:
        inv = resolve_invoice_or_404(ident, actor=g.current_user)
        return ok({"invoice": inv.to_dict()})
    except ValidationError as exc:
        return _bill_err(exc)


@billing_bp.patch("/api/v1/invoices/<string:ident>")
@require_permissions("invoices:write")
def api_patch_invoice(ident: str):
    try:
        data = get_json_body()
        inv = update_invoice(ident, data, g.current_user)
        return ok({"invoice": inv.to_dict()}, message="Invoice updated.")
    except ValidationError as exc:
        return _bill_err(exc)


@billing_bp.get("/api/v1/payments")
@require_permissions("payments:read")
def api_list_payments():
    page, per_page = parse_pagination()
    iid_raw = request.args.get("invoice_id")
    items, meta = list_payments(
        g.current_user,
        invoice_id=int(iid_raw) if iid_raw and iid_raw.isdigit() else None,
        page=page,
        per_page=per_page,
    )
    return ok({"payments": items}, meta=meta)


@billing_bp.post("/api/v1/invoices/<string:ident>/payments")
@require_permissions("payments:write")
def api_record_payment(ident: str):
    try:
        data = get_json_body()
        require_fields(data, ["amount_cents", "transaction_ref"])
        payment, inv = record_payment(ident, data, g.current_user)
        return ok(
            {"payment": payment.to_dict(), "invoice": inv.to_dict()},
            message=f"Payment {payment.payment_ref} recorded.",
            status=201,
        )
    except ValidationError as exc:
        return _bill_err(exc)
