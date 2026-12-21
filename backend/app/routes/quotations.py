"""Commercial quotation and line-item REST API routes."""

from flask import Blueprint, g, request

from backend.app.services.commercial_service import (
    add_quotation_item,
    create_quotation,
    delete_quotation_item,
    list_quotations,
    resolve_quotation_or_404,
    update_quotation,
)
from backend.app.utils.decorators import require_permissions
from backend.app.utils.responses import err, ok
from backend.app.utils.validation import ValidationError, get_json_body, parse_pagination

quotations_bp = Blueprint("quotations_api", __name__)


def _qt_err(exc: ValidationError):
    code_map = {403: "FORBIDDEN", 404: "NOT_FOUND", 409: "CONFLICT", 422: "VALIDATION_ERROR"}
    return err(code_map.get(exc.status, "BAD_REQUEST"), exc.message, exc.status, exc.details)


@quotations_bp.get("/api/v1/quotations")
@require_permissions("quotations:read")
def api_list_quotations():
    page, per_page = parse_pagination()
    cid_raw = request.args.get("client_id")
    client_id = int(cid_raw) if cid_raw and cid_raw.isdigit() else None
    items, meta = list_quotations(
        g.current_user,
        client_id=client_id,
        status=request.args.get("status", ""),
        search=request.args.get("q", ""),
        page=page,
        per_page=per_page,
    )
    return ok({"quotations": items}, meta=meta)


@quotations_bp.post("/api/v1/quotations")
@require_permissions("quotations:write")
def api_create_quotation():
    try:
        data = get_json_body()
        quote = create_quotation(data, g.current_user)
        return ok({"quotation": quote.to_dict()}, message=f"Quotation {quote.quote_number} created.", status=201)
    except ValidationError as exc:
        return _qt_err(exc)


@quotations_bp.get("/api/v1/quotations/<string:ident>")
@require_permissions("quotations:read")
def api_get_quotation(ident: str):
    try:
        quote = resolve_quotation_or_404(ident, actor=g.current_user)
        return ok({"quotation": quote.to_dict()})
    except ValidationError as exc:
        return _qt_err(exc)


@quotations_bp.patch("/api/v1/quotations/<string:ident>")
@require_permissions("quotations:write")
def api_patch_quotation(ident: str):
    try:
        data = get_json_body()
        quote = update_quotation(ident, data, g.current_user)
        return ok({"quotation": quote.to_dict()}, message="Quotation updated.")
    except ValidationError as exc:
        return _qt_err(exc)


@quotations_bp.post("/api/v1/quotations/<string:ident>/items")
@require_permissions("quotations:write")
def api_add_quotation_item(ident: str):
    try:
        data = get_json_body()
        quote = add_quotation_item(ident, data, g.current_user)
        return ok({"quotation": quote.to_dict()}, message="Quotation line item added.", status=201)
    except ValidationError as exc:
        return _qt_err(exc)


@quotations_bp.delete("/api/v1/quotations/<string:ident>/items/<int:item_id>")
@require_permissions("quotations:write")
def api_delete_quotation_item(ident: str, item_id: int):
    try:
        quote = delete_quotation_item(ident, item_id, g.current_user)
        return ok({"quotation": quote.to_dict()}, message="Quotation line item removed.")
    except ValidationError as exc:
        return _qt_err(exc)
