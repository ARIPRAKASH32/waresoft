"""Request input validation and pagination utilities."""

import re

from flask import request

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class ValidationError(ValueError):
    """Domain input validation error mapped to HTTP 422 / 400."""

    def __init__(self, message: str, status: int = 422, details=None):
        super().__init__(message)
        self.message = message
        self.status = status
        self.details = details


def get_json_body(required: bool = True) -> dict:
    """Parse JSON request body safely."""
    data = request.get_json(silent=True)
    if data is None:
        if required:
            raise ValidationError("Request body must be valid JSON", status=400)
        return {}
    if not isinstance(data, dict):
        raise ValidationError("JSON body must be an object", status=400)
    return data


def require_fields(data: dict, fields: list[str]) -> None:
    """Ensure every required field is present and non-empty."""
    missing = [f for f in fields if data.get(f) is None or str(data.get(f)).strip() == ""]
    if missing:
        raise ValidationError(
            f"Missing required field(s): {', '.join(missing)}",
            status=400,
            details={"missing_fields": missing},
        )


def validate_email(email: str) -> str:
    """Normalize and validate an email address."""
    cleaned = (email or "").strip().lower()
    if not cleaned or len(cleaned) > 255 or not EMAIL_RE.match(cleaned):
        raise ValidationError("Please provide a valid email address", status=422)
    return cleaned


def clean_str(value, max_len: int = 255, default: str = "") -> str:
    """Strip string and bound max length."""
    if value is None:
        return default
    return str(value).strip()[:max_len]


def normalize_enum(value: str | None, allowed: set[str], field: str, default: str) -> str:
    """Normalize a string value against an allowed vocabulary."""
    if value is None or str(value).strip() == "":
        return default
    norm = str(value).strip().lower()
    if norm not in allowed:
        raise ValidationError(
            f"Invalid {field}: '{value}'. Allowed: {sorted(allowed)}",
            status=422,
        )
    return norm


def parse_pagination(default_per_page: int = 20, max_per_page: int = 100) -> tuple[int, int]:
    """Read bounded page and per_page query parameters."""
    try:
        page = max(1, int(request.args.get("page", 1)))
    except ValueError:
        page = 1
    try:
        per_page = int(request.args.get("per_page", default_per_page))
    except ValueError:
        per_page = default_per_page
    per_page = max(1, min(per_page, max_per_page))
    return page, per_page


def paginate_query(query, page: int, per_page: int, serializer):
    """Apply SQLAlchemy pagination and return (items, meta)."""
    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    items = [serializer(obj) for obj in pagination.items]
    meta = {
        "page": pagination.page,
        "per_page": pagination.per_page,
        "total": pagination.total,
        "pages": pagination.pages,
    }
    return items, meta

# Request payload validation helpers
