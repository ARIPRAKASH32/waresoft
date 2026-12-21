"""Client organization REST API routes."""

from flask import Blueprint, g, request

from backend.app.services.client_service import (
    create_client,
    get_client_or_404,
    list_clients,
    sign_client_msa,
    update_client,
)
from backend.app.utils.decorators import require_permissions
from backend.app.utils.responses import err, ok
from backend.app.utils.validation import ValidationError, get_json_body, parse_pagination, require_fields

clients_bp = Blueprint("clients_api", __name__)


def _client_err(exc: ValidationError):
    code_map = {403: "FORBIDDEN", 404: "NOT_FOUND", 409: "CONFLICT", 422: "VALIDATION_ERROR"}
    return err(code_map.get(exc.status, "BAD_REQUEST"), exc.message, exc.status, exc.details)


@clients_bp.get("/api/v1/clients")
@require_permissions("clients:read")
def api_list_clients():
    page, per_page = parse_pagination()
    items, meta = list_clients(
        g.current_user,
        search=request.args.get("q", ""),
        industry=request.args.get("industry", ""),
        tier=request.args.get("tier", ""),
        status=request.args.get("status", ""),
        page=page,
        per_page=per_page,
    )
    return ok({"clients": items}, meta=meta)


@clients_bp.post("/api/v1/clients")
@require_permissions("clients:write")
def api_create_client():
    try:
        data = get_json_body()
        require_fields(data, ["company_name", "billing_email"])
        client = create_client(data, g.current_user)
        return ok({"client": client.to_dict()}, message="Client created.", status=201)
    except ValidationError as exc:
        return _client_err(exc)


@clients_bp.get("/api/v1/clients/<int:client_id>")
@require_permissions("clients:read")
def api_get_client(client_id: int):
    try:
        client = get_client_or_404(client_id, actor=g.current_user)
        return ok({"client": client.to_dict()})
    except ValidationError as exc:
        return _client_err(exc)


@clients_bp.patch("/api/v1/clients/<int:client_id>")
@require_permissions("clients:write")
def api_update_client(client_id: int):
    try:
        data = get_json_body()
        client = update_client(client_id, data, g.current_user)
        return ok({"client": client.to_dict()}, message="Client updated.")
    except ValidationError as exc:
        return _client_err(exc)


@clients_bp.post("/api/v1/clients/<int:client_id>/sign-msa")
@require_permissions("clients:write")
def api_sign_client_msa(client_id: int):
    try:
        client = sign_client_msa(client_id, g.current_user)
        return ok({"client": client.to_dict()}, message="Master Services Agreement signed.")
    except ValidationError as exc:
        return _client_err(exc)
