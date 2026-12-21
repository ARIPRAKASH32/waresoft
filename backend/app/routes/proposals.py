"""Proposal creation and approval/rejection REST API routes."""

from flask import Blueprint, g, request

from backend.app.services.commercial_service import (
    create_proposal,
    decide_proposal,
    list_proposals,
    resolve_proposal_or_404,
)
from backend.app.utils.decorators import require_permissions
from backend.app.utils.responses import err, ok
from backend.app.utils.validation import ValidationError, get_json_body, parse_pagination

proposals_bp = Blueprint("proposals_api", __name__)


def _prop_err(exc: ValidationError):
    code_map = {403: "FORBIDDEN", 404: "NOT_FOUND", 409: "CONFLICT", 422: "VALIDATION_ERROR"}
    return err(code_map.get(exc.status, "BAD_REQUEST"), exc.message, exc.status, exc.details)


@proposals_bp.get("/api/v1/proposals")
@require_permissions("proposals:read")
def api_list_proposals():
    page, per_page = parse_pagination()
    qid_raw = request.args.get("quotation_id")
    quotation_id = int(qid_raw) if qid_raw and qid_raw.isdigit() else None
    items, meta = list_proposals(
        g.current_user,
        status=request.args.get("status", ""),
        quotation_id=quotation_id,
        page=page,
        per_page=per_page,
    )
    return ok({"proposals": items}, meta=meta)


@proposals_bp.post("/api/v1/proposals")
@require_permissions("proposals:write")
def api_create_proposal():
    try:
        data = get_json_body()
        proposal = create_proposal(data, g.current_user)
        return ok(
            {"proposal": proposal.to_dict()},
            message=f"Proposal {proposal.proposal_code} created.",
            status=201,
        )
    except ValidationError as exc:
        return _prop_err(exc)


@proposals_bp.get("/api/v1/proposals/<string:ident>")
@require_permissions("proposals:read")
def api_get_proposal(ident: str):
    try:
        proposal = resolve_proposal_or_404(ident, actor=g.current_user)
        return ok({"proposal": proposal.to_dict()})
    except ValidationError as exc:
        return _prop_err(exc)


@proposals_bp.post("/api/v1/proposals/<string:ident>/approve")
@require_permissions("proposals:approve")
def api_approve_proposal(ident: str):
    try:
        data = get_json_body()
        proposal, project = decide_proposal(ident, "approved", data, g.current_user)
        payload = {"proposal": proposal.to_dict()}
        if project is not None:
            payload["project"] = project.to_dict()
        return ok(payload, message=f"Proposal {proposal.proposal_code} approved.")
    except ValidationError as exc:
        return _prop_err(exc)


@proposals_bp.post("/api/v1/proposals/<string:ident>/reject")
@require_permissions("proposals:approve")
def api_reject_proposal(ident: str):
    try:
        data = get_json_body()
        proposal, _ = decide_proposal(ident, "rejected", data, g.current_user)
        return ok({"proposal": proposal.to_dict()}, message=f"Proposal {proposal.proposal_code} rejected.")
    except ValidationError as exc:
        return _prop_err(exc)
