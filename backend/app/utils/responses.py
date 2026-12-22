"""Canonical JSON response builders and centralized API error handlers."""

from flask import Flask, jsonify
from werkzeug.exceptions import HTTPException


def ok(data=None, *, meta=None, message=None, status: int = 200, **compat_fields):
    """Build a consistent success JSON response envelope."""
    payload = {"success": True, "data": data}
    if meta is not None:
        payload["meta"] = meta
    if message is not None:
        payload["message"] = message
    payload.update(compat_fields)
    return jsonify(payload), status


def err(code: str, message: str, status: int = 400, details=None, **compat_fields):
    """Build a consistent structured error JSON response envelope."""
    error_obj = {"code": code, "message": message}
    if details is not None:
        error_obj["details"] = details
    payload = {"success": False, "message": message, "error": error_obj}
    payload.update(compat_fields)
    return jsonify(payload), status


def register_error_handlers(app: Flask) -> None:
    """Register uniform JSON handlers for HTTP and unhandled exceptions."""

    @app.errorhandler(400)
    def handle_bad_request(exc):
        return err("BAD_REQUEST", getattr(exc, "description", "Malformed request"), 400)

    @app.errorhandler(401)
    def handle_unauthorized(exc):
        return err("UNAUTHORIZED", getattr(exc, "description", "Authentication required"), 401)

    @app.errorhandler(403)
    def handle_forbidden(exc):
        return err("FORBIDDEN", getattr(exc, "description", "Insufficient permissions"), 403)

    @app.errorhandler(404)
    def handle_not_found(exc):
        return err("NOT_FOUND", getattr(exc, "description", "Requested resource was not found"), 404)

    @app.errorhandler(413)
    def handle_payload_too_large(exc):
        return err("PAYLOAD_TOO_LARGE", "Uploaded payload exceeds size limit", 413)

    @app.errorhandler(422)
    def handle_unprocessable(exc):
        return err("VALIDATION_ERROR", getattr(exc, "description", "Validation failed"), 422)

    @app.errorhandler(429)
    def handle_rate_limit(exc):
        return err("RATE_LIMIT_EXCEEDED", "Too many requests; please retry shortly", 429)

    @app.errorhandler(HTTPException)
    def handle_http_exception(exc: HTTPException):
        code = (exc.name or "HTTP_ERROR").upper().replace(" ", "_")
        return err(code, exc.description or exc.name or "HTTP error", exc.code or 500)

    @app.errorhandler(Exception)
    def handle_unexpected_error(exc: Exception):
        app.logger.exception("Unhandled backend exception: %s", exc)
        return err("INTERNAL_SERVER_ERROR", "An unexpected server error occurred", 500)

# Standardized JSON response helpers
