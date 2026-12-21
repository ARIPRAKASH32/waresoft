"""Secure file upload validation, magic-byte sniffing, SHA-256 hashing, and storage."""

import hashlib
import os
import uuid

from flask import current_app
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

from backend.app.utils.validation import ValidationError

MAGIC_SIGNATURES: dict[str, tuple[bytes, str]] = {
    "pdf": (b"%PDF-", "application/pdf"),
    "png": (b"\x89PNG\r\n\x1a\n", "image/png"),
    "jpg": (b"\xff\xd8\xff", "image/jpeg"),
    "jpeg": (b"\xff\xd8\xff", "image/jpeg"),
    "docx": (b"PK\x03\x04", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
}

TEXT_MIME_MAP: dict[str, str] = {
    "txt": "text/plain",
    "md": "text/markdown",
    "csv": "text/csv",
    "json": "application/json",
}


def validate_and_store_upload(file_storage: FileStorage | None) -> dict:
    """Validate uploaded file extension, signature, and size, then store safely by UUID."""
    if file_storage is None or not file_storage.filename:
        raise ValidationError("A non-empty multipart 'file' is required", status=422)

    original = secure_filename(file_storage.filename)
    if not original or "." not in original:
        raise ValidationError("Filename must include a permitted file extension", status=422)

    ext = original.rsplit(".", 1)[1].lower()
    allowed = current_app.config.get("ALLOWED_UPLOAD_EXTENSIONS", set())
    if ext not in allowed:
        raise ValidationError(
            f"Unsupported file extension '.{ext}'",
            status=422,
            details={"allowed_extensions": sorted(allowed)},
        )

    payload = file_storage.read()
    size = len(payload)
    if size == 0:
        raise ValidationError("Uploaded file cannot be empty", status=422)

    max_bytes = int(current_app.config.get("MAX_CONTENT_LENGTH", 10 * 1024 * 1024))
    if size > max_bytes:
        raise ValidationError("Uploaded file exceeds size quota", status=413)

    if ext in MAGIC_SIGNATURES:
        prefix, canonical_mime = MAGIC_SIGNATURES[ext]
        if not payload.startswith(prefix):
            raise ValidationError(
                f"File header does not match declared '.{ext}' format",
                status=422,
            )
    else:
        canonical_mime = TEXT_MIME_MAP.get(ext, file_storage.mimetype or "text/plain")
        try:
            payload.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValidationError(f"File '{original}' must be valid UTF-8 text", status=422) from exc

    upload_root = os.path.abspath(current_app.config["UPLOAD_FOLDER"])
    os.makedirs(upload_root, exist_ok=True)
    stored_filename = f"{uuid.uuid4().hex}.{ext}"
    target_path = os.path.abspath(os.path.join(upload_root, stored_filename))
    if not target_path.startswith(upload_root + os.sep):
        raise ValidationError("Invalid storage destination", status=400)

    with open(target_path, "wb") as handle:
        handle.write(payload)

    digest = hashlib.sha256(payload).hexdigest()
    return {
        "original_filename": original,
        "stored_filename": stored_filename,
        "mime_type": canonical_mime,
        "file_size_bytes": size,
        "sha256_checksum": digest,
        "disk_path": target_path,
    }


def resolve_stored_path(stored_filename: str) -> str:
    """Safely resolve stored upload path inside configured UPLOAD_FOLDER."""
    upload_root = os.path.abspath(current_app.config["UPLOAD_FOLDER"])
    candidate = os.path.abspath(os.path.join(upload_root, os.path.basename(stored_filename)))
    if not candidate.startswith(upload_root + os.sep):
        raise ValidationError("Invalid file path reference", status=400)
    return candidate
