"""Requirement document upload, listing, safe download, and deletion routes."""

import os

from flask import Blueprint, g, make_response, request, send_file

from backend.app.extensions import db
from backend.app.models.clients import RequirementDocument
from backend.app.services.requirement_service import resolve_requirement_or_404
from backend.app.utils.decorators import require_permissions
from backend.app.utils.responses import err, ok
from backend.app.utils.security import record_audit_log
from backend.app.utils.uploads import resolve_stored_path, validate_and_store_upload
from backend.app.utils.validation import ValidationError

documents_bp = Blueprint("documents_api", __name__)


def _doc_err(exc: ValidationError):
    code_map = {
        403: "FORBIDDEN",
        404: "NOT_FOUND",
        413: "PAYLOAD_TOO_LARGE",
        422: "VALIDATION_ERROR",
    }
    return err(code_map.get(exc.status, "BAD_REQUEST"), exc.message, exc.status, exc.details)


@documents_bp.post("/api/v1/requirements/<string:ident>/documents")
@require_permissions("documents:write")
def api_upload_requirement_document(ident: str):
    try:
        req = resolve_requirement_or_404(ident, actor=g.current_user)
        meta = validate_and_store_upload(request.files.get("file"))
        doc = RequirementDocument(
            requirement_id=req.id,
            uploaded_by=g.current_user.id,
            original_filename=meta["original_filename"],
            stored_filename=meta["stored_filename"],
            mime_type=meta["mime_type"],
            file_size_bytes=meta["file_size_bytes"],
            sha256_checksum=meta["sha256_checksum"],
        )
        db.session.add(doc)
        db.session.flush()
        record_audit_log(
            "document.uploaded",
            "requirement_document",
            doc.id,
            actor_id=g.current_user.id,
            details={"requirement_code": req.code, "filename": doc.original_filename, "sha256": doc.sha256_checksum},
        )
        db.session.commit()
        return ok({"document": doc.to_dict()}, message="Document uploaded.", status=201)
    except ValidationError as exc:
        return _doc_err(exc)


@documents_bp.get("/api/v1/requirements/<string:ident>/documents")
@require_permissions("documents:read")
def api_list_requirement_documents(ident: str):
    try:
        req = resolve_requirement_or_404(ident, actor=g.current_user)
        docs = [
            d.to_dict()
            for d in RequirementDocument.query.filter_by(requirement_id=req.id)
            .order_by(RequirementDocument.id.desc())
            .all()
        ]
        return ok({"documents": docs}, meta={"total": len(docs), "requirement_code": req.code})
    except ValidationError as exc:
        return _doc_err(exc)


@documents_bp.get("/api/v1/documents/<int:doc_id>/download")
@require_permissions("documents:read")
def api_download_document(doc_id: int):
    try:
        doc = db.session.get(RequirementDocument, doc_id)
        if doc is None:
            raise ValidationError("Document not found", status=404)
        resolve_requirement_or_404(doc.requirement_id, actor=g.current_user)

        path = resolve_stored_path(doc.stored_filename)
        if not os.path.isfile(path):
            raise ValidationError("Stored file missing on disk", status=404)

        response = make_response(
            send_file(
                path,
                mimetype=doc.mime_type,
                as_attachment=True,
                download_name=doc.original_filename,
            )
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response
    except ValidationError as exc:
        return _doc_err(exc)


@documents_bp.delete("/api/v1/documents/<int:doc_id>")
@require_permissions("documents:delete")
def api_delete_document(doc_id: int):
    try:
        doc = db.session.get(RequirementDocument, doc_id)
        if doc is None:
            raise ValidationError("Document not found", status=404)
        resolve_requirement_or_404(doc.requirement_id, actor=g.current_user)

        path = resolve_stored_path(doc.stored_filename)
        if os.path.isfile(path):
            os.remove(path)

        filename = doc.original_filename
        db.session.delete(doc)
        record_audit_log("document.deleted", "requirement_document", doc_id, actor_id=g.current_user.id)
        db.session.commit()
        return ok({"deleted_id": doc_id, "filename": filename}, message="Document removed.")
    except ValidationError as exc:
        return _doc_err(exc)
