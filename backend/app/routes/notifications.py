"""Notification feed and email dispatch REST API routes."""

from flask import Blueprint, g, request

from backend.app.services.notification_service import (
    dispatch_notifications,
    list_user_notifications,
    mark_all_notifications_read,
    mark_notification_read,
)
from backend.app.utils.decorators import require_permissions
from backend.app.utils.responses import err, ok
from backend.app.utils.validation import ValidationError, get_json_body, parse_pagination, require_fields

notifications_bp = Blueprint("notifications_api", __name__)


def _notif_err(exc: ValidationError):
    code_map = {403: "FORBIDDEN", 404: "NOT_FOUND", 422: "VALIDATION_ERROR"}
    return err(code_map.get(exc.status, "BAD_REQUEST"), exc.message, exc.status, exc.details)


@notifications_bp.get("/api/v1/notifications")
@require_permissions("notifications:read")
def api_list_notifications():
    page, per_page = parse_pagination()
    unread_only = request.args.get("unread_only", "").lower() in {"true", "1", "yes"}
    items, meta = list_user_notifications(
        g.current_user.id,
        unread_only=unread_only,
        category=request.args.get("category", ""),
        page=page,
        per_page=per_page,
    )
    return ok({"notifications": items}, meta=meta)


@notifications_bp.post("/api/v1/notifications/<int:notif_id>/read")
@require_permissions("notifications:read")
def api_mark_notification_read(notif_id: int):
    try:
        notif = mark_notification_read(notif_id, g.current_user)
        return ok({"notification": notif.to_dict()}, message="Notification marked read.")
    except ValidationError as exc:
        return _notif_err(exc)


@notifications_bp.post("/api/v1/notifications/read-all")
@require_permissions("notifications:read")
def api_mark_all_read():
    count = mark_all_notifications_read(g.current_user)
    return ok({"marked_read_count": count}, message="All notifications marked read.")


@notifications_bp.post("/api/v1/notifications/dispatch")
@require_permissions("notifications:write")
def api_dispatch_notifications():
    try:
        data = get_json_body()
        require_fields(data, ["title", "message"])
        summary = dispatch_notifications(data, g.current_user)
        return ok(summary, message="Notifications dispatched.", status=201)
    except ValidationError as exc:
        return _notif_err(exc)
