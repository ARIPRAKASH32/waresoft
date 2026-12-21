"""In-app notification feed, bulk broadcast, and SMTP/sandbox email dispatch service."""

from email.message import EmailMessage
import smtplib

from flask import current_app

from backend.app.extensions import db
from backend.app.models.auth import User
from backend.app.models.base import utcnow
from backend.app.models.finance_alerts import Notification
from backend.app.utils.security import record_audit_log
from backend.app.utils.validation import ValidationError, clean_str, paginate_query


def _strip_header_newlines(value: str) -> str:
    return str(value or "").replace("\r", " ").replace("\n", " ").strip()


def send_email(recipient_email: str, subject: str, body: str) -> dict:
    """Dispatch an email via SMTP when configured, or capture safely in the in-app outbox."""
    safe_recipient = _strip_header_newlines(recipient_email)
    safe_subject = _strip_header_newlines(subject)
    sender = _strip_header_newlines(current_app.config.get("MAIL_SENDER", "noreply@waresoft.dev"))

    suppress = (
        current_app.config.get("TESTING", False)
        or current_app.config.get("MAIL_SUPPRESS_SEND", False)
        or not current_app.config.get("MAIL_USERNAME")
    )
    record = {
        "to": safe_recipient,
        "from": sender,
        "subject": safe_subject,
        "body": body,
        "transport": "sandbox" if suppress else "smtp",
    }

    if suppress:
        outbox = current_app.extensions.setdefault("email_outbox", [])
        outbox.append(record)
        return record

    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = safe_recipient
    msg["Subject"] = safe_subject
    msg.set_content(body)

    host = current_app.config.get("MAIL_SERVER", "localhost")
    port = int(current_app.config.get("MAIL_PORT", 587))
    with smtplib.SMTP(host, port, timeout=10) as client:
        client.starttls()
        client.login(current_app.config["MAIL_USERNAME"], current_app.config["MAIL_PASSWORD"])
        client.send_message(msg)
    return record


def list_user_notifications(
    user_id: int,
    *,
    unread_only: bool = False,
    category: str = "",
    page: int = 1,
    per_page: int = 20,
) -> tuple[list[dict], dict]:
    query = Notification.query.filter_by(user_id=user_id)
    if unread_only:
        query = query.filter(Notification.is_read.is_(False))
    if category:
        query = query.filter(Notification.category == category.strip().lower())
    query = query.order_by(Notification.id.desc())
    items, meta = paginate_query(query, page, per_page, lambda n: n.to_dict())
    meta["unread_count"] = Notification.query.filter_by(user_id=user_id, is_read=False).count()
    return items, meta


def mark_notification_read(notif_id: int, actor: User) -> Notification:
    notif = db.session.get(Notification, notif_id)
    if notif is None:
        raise ValidationError("Notification not found", status=404)
    if notif.user_id != actor.id:
        raise ValidationError("Cannot modify another user's notification", status=403)
    if not notif.is_read:
        notif.is_read = True
        notif.read_at = utcnow()
        db.session.commit()
    return notif


def mark_all_notifications_read(actor: User) -> int:
    unread = Notification.query.filter_by(user_id=actor.id, is_read=False).all()
    now = utcnow()
    for notif in unread:
        notif.is_read = True
        notif.read_at = now
    db.session.commit()
    return len(unread)


def dispatch_notifications(data: dict, actor: User) -> dict:
    """Broadcast in-app notifications (and optional email alerts) to targeted users."""
    title = clean_str(data.get("title"), 180)
    message = str(data.get("message") or "").strip()
    if not title or not message:
        raise ValidationError("title and message are required", status=422)

    category = clean_str(data.get("category"), 48).lower() or "announcement"
    link_url = clean_str(data.get("link_url"), 255) or None
    send_email_copy = bool(data.get("send_email", False))

    user_ids = data.get("user_ids")
    if user_ids is not None:
        if not isinstance(user_ids, list) or not user_ids:
            raise ValidationError("user_ids must be a non-empty list of user IDs", status=422)
        recipients = User.query.filter(User.id.in_([int(u) for u in user_ids]), User.is_active.is_(True)).all()
    else:
        recipients = User.query.filter_by(is_active=True).all()

    if not recipients:
        raise ValidationError("No active recipients matched", status=404)

    emails_sent = 0
    for user in recipients:
        db.session.add(
            Notification(
                user_id=user.id,
                category=category,
                title=title,
                message=message,
                link_url=link_url,
            )
        )
        if send_email_copy:
            send_email(user.email, title, message)
            emails_sent += 1

    record_audit_log(
        "notification.dispatched",
        "notification",
        actor_id=actor.id,
        details={"recipient_count": len(recipients), "emails_sent": emails_sent, "category": category},
    )
    db.session.commit()
    return {"notified_users": len(recipients), "emails_dispatched": emails_sent}
