"""QA test case management, test execution, and bug defect REST API routes."""

from flask import Blueprint, g, request

from backend.app.services.qa_service import (
    create_bug,
    create_test_case,
    execute_test_case,
    list_bugs,
    list_test_cases,
    resolve_bug_or_404,
    update_bug,
)
from backend.app.utils.decorators import require_permissions
from backend.app.utils.responses import err, ok
from backend.app.utils.validation import ValidationError, get_json_body, parse_pagination, require_fields

qa_bp = Blueprint("qa_api", __name__)


def _qa_err(exc: ValidationError):
    code_map = {403: "FORBIDDEN", 404: "NOT_FOUND", 422: "VALIDATION_ERROR"}
    return err(code_map.get(exc.status, "BAD_REQUEST"), exc.message, exc.status, exc.details)


@qa_bp.get("/api/v1/qa/bugs")
@require_permissions("bugs:read")
def api_list_bugs():
    page, per_page = parse_pagination()
    pid_raw = request.args.get("project_id")
    items, meta = list_bugs(
        project_id=int(pid_raw) if pid_raw and pid_raw.isdigit() else None,
        severity=request.args.get("severity", ""),
        status=request.args.get("status", ""),
        environment=request.args.get("environment", ""),
        search=request.args.get("q", ""),
        page=page,
        per_page=per_page,
    )
    return ok({"bugs": items}, meta=meta)


@qa_bp.post("/api/v1/qa/bugs")
@require_permissions("bugs:write")
def api_create_bug():
    try:
        data = get_json_body()
        require_fields(data, ["project_id", "title"])
        bug = create_bug(data, g.current_user)
        return ok({"bug": bug.to_dict()}, message=f"Bug {bug.bug_code} logged.", status=201)
    except ValidationError as exc:
        return _qa_err(exc)


@qa_bp.get("/api/v1/qa/bugs/<string:ident>")
@require_permissions("bugs:read")
def api_get_bug(ident: str):
    try:
        bug = resolve_bug_or_404(ident)
        return ok({"bug": bug.to_dict()})
    except ValidationError as exc:
        return _qa_err(exc)


@qa_bp.patch("/api/v1/qa/bugs/<string:ident>")
@require_permissions("bugs:write")
def api_patch_bug(ident: str):
    try:
        data = get_json_body()
        bug = update_bug(ident, data, g.current_user)
        return ok({"bug": bug.to_dict()}, message="Bug updated.")
    except ValidationError as exc:
        return _qa_err(exc)


@qa_bp.get("/api/v1/qa/test-cases")
@require_permissions("test_cases:read")
def api_list_test_cases():
    page, per_page = parse_pagination()
    pid_raw = request.args.get("project_id")
    items, meta = list_test_cases(
        project_id=int(pid_raw) if pid_raw and pid_raw.isdigit() else None,
        suite_name=request.args.get("suite", ""),
        execution_status=request.args.get("execution_status", ""),
        search=request.args.get("q", ""),
        page=page,
        per_page=per_page,
    )
    return ok({"test_cases": items}, meta=meta)


@qa_bp.post("/api/v1/qa/test-cases")
@require_permissions("test_cases:write")
def api_create_test_case():
    try:
        data = get_json_body()
        require_fields(data, ["project_id", "title"])
        tc = create_test_case(data, g.current_user)
        return ok({"test_case": tc.to_dict()}, message=f"Test case {tc.case_code} created.", status=201)
    except ValidationError as exc:
        return _qa_err(exc)


@qa_bp.post("/api/v1/qa/test-cases/<string:ident>/execute")
@require_permissions("test_cases:write")
def api_execute_test_case(ident: str):
    try:
        data = get_json_body()
        tc, logged_bug = execute_test_case(ident, data, g.current_user)
        payload = {"test_case": tc.to_dict()}
        if logged_bug is not None:
            payload["logged_bug"] = logged_bug.to_dict()
        return ok(payload, message=f"Test case {tc.case_code} marked {tc.execution_status}.")
    except ValidationError as exc:
        return _qa_err(exc)
