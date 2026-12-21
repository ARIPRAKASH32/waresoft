"""QA test case authoring, execution runs, and bug defect triage services."""

from sqlalchemy import or_

from backend.app.extensions import db
from backend.app.models.auth import User
from backend.app.models.base import utcnow
from backend.app.models.delivery import Task
from backend.app.models.engineering import Bug, TestCase
from backend.app.services.project_service import resolve_project_or_404
from backend.app.utils.security import record_audit_log
from backend.app.utils.validation import ValidationError, clean_str, normalize_enum, paginate_query

BUG_SEVERITIES = {"low", "medium", "high", "critical"}
BUG_ENVS = {"local", "staging", "production"}
BUG_STATUSES = {"open", "triaged", "in_progress", "resolved", "verified", "closed"}
TEST_CASE_STATUSES = {"pending", "passed", "failed", "blocked"}


def _next_bug_code() -> str:
    last = Bug.query.order_by(Bug.id.desc()).first()
    num = 501 if last is None else 501 + last.id
    candidate = f"BUG-{num}"
    while Bug.query.filter_by(bug_code=candidate).first() is not None:
        num += 1
        candidate = f"BUG-{num}"
    return candidate


def _next_case_code() -> str:
    last = TestCase.query.order_by(TestCase.id.desc()).first()
    num = 401 if last is None else 401 + last.id
    candidate = f"TC-{num}"
    while TestCase.query.filter_by(case_code=candidate).first() is not None:
        num += 1
        candidate = f"TC-{num}"
    return candidate


def resolve_bug_or_404(ident: int | str) -> Bug:
    raw = str(ident).strip()
    bug = db.session.get(Bug, int(raw)) if raw.isdigit() else Bug.query.filter(Bug.bug_code.ilike(raw)).first()
    if bug is None:
        raise ValidationError("Bug report not found", status=404)
    return bug


def resolve_test_case_or_404(ident: int | str) -> TestCase:
    raw = str(ident).strip()
    tc = db.session.get(TestCase, int(raw)) if raw.isdigit() else TestCase.query.filter(TestCase.case_code.ilike(raw)).first()
    if tc is None:
        raise ValidationError("Test case not found", status=404)
    return tc


def list_bugs(
    *,
    project_id: int | None = None,
    severity: str = "",
    status: str = "",
    environment: str = "",
    search: str = "",
    page: int = 1,
    per_page: int = 20,
) -> tuple[list[dict], dict]:
    query = Bug.query
    if project_id is not None:
        query = query.filter(Bug.project_id == project_id)
    if severity:
        query = query.filter(Bug.severity == severity.strip().lower())
    if status:
        query = query.filter(Bug.status == status.strip().lower())
    if environment:
        query = query.filter(Bug.environment == environment.strip().lower())
    if search:
        pattern = f"%{search.strip()}%"
        query = query.filter(or_(Bug.bug_code.ilike(pattern), Bug.title.ilike(pattern)))
    query = query.order_by(Bug.id.desc())
    return paginate_query(query, page, per_page, lambda b: b.to_dict())


def create_bug(data: dict, actor: User) -> Bug:
    project_id = data.get("project_id")
    if project_id is None:
        raise ValidationError("project_id is required", status=422)
    proj = resolve_project_or_404(int(project_id), actor=None)

    title = clean_str(data.get("title"), 220)
    if not title:
        raise ValidationError("Bug title is required", status=422)

    test_case_id = data.get("test_case_id")
    if test_case_id is not None:
        tc = db.session.get(TestCase, int(test_case_id))
        if tc is None or tc.project_id != proj.id:
            raise ValidationError("test_case_id must belong to target project", status=422)
        test_case_id = tc.id

    linked_task_id = data.get("linked_task_id")
    if linked_task_id is not None:
        task = db.session.get(Task, int(linked_task_id))
        if task is None or task.project_id != proj.id:
            raise ValidationError("linked_task_id must belong to target project", status=422)
        linked_task_id = task.id

    assignee_id = data.get("assignee_id")
    if assignee_id is not None:
        if db.session.get(User, int(assignee_id)) is None:
            raise ValidationError("Referenced assignee_id not found", status=404)
        assignee_id = int(assignee_id)

    bug = Bug(
        bug_code=_next_bug_code(),
        project_id=proj.id,
        test_case_id=test_case_id,
        linked_task_id=linked_task_id,
        reporter_id=actor.id,
        assignee_id=assignee_id,
        title=title,
        severity=normalize_enum(data.get("severity"), BUG_SEVERITIES, "severity", default="medium"),
        environment=normalize_enum(data.get("environment"), BUG_ENVS, "environment", default="staging"),
        steps_to_reproduce=str(data.get("steps_to_reproduce") or "").strip(),
        status=normalize_enum(data.get("status"), BUG_STATUSES, "status", default="open"),
    )
    db.session.add(bug)
    db.session.flush()
    record_audit_log("qa.bug_created", "bug", bug.id, actor_id=actor.id, details={"bug_code": bug.bug_code})
    db.session.commit()
    return bug


def update_bug(ident: int | str, data: dict, actor: User) -> Bug:
    bug = resolve_bug_or_404(ident)
    if "title" in data:
        title = clean_str(data.get("title"), 220)
        if not title:
            raise ValidationError("title cannot be blank", status=422)
        bug.title = title
    if "severity" in data:
        bug.severity = normalize_enum(data.get("severity"), BUG_SEVERITIES, "severity", default=bug.severity)
    if "environment" in data:
        bug.environment = normalize_enum(data.get("environment"), BUG_ENVS, "environment", default=bug.environment)
    if "status" in data:
        bug.status = normalize_enum(data.get("status"), BUG_STATUSES, "status", default=bug.status)
    if "steps_to_reproduce" in data:
        bug.steps_to_reproduce = str(data.get("steps_to_reproduce") or "").strip()
    if "assignee_id" in data:
        if data["assignee_id"] is None:
            bug.assignee_id = None
        else:
            if db.session.get(User, int(data["assignee_id"])) is None:
                raise ValidationError("Referenced assignee_id not found", status=404)
            bug.assignee_id = int(data["assignee_id"])

    record_audit_log("qa.bug_updated", "bug", bug.id, actor_id=actor.id, details={"status": bug.status})
    db.session.commit()
    return bug


def list_test_cases(
    *,
    project_id: int | None = None,
    suite_name: str = "",
    execution_status: str = "",
    search: str = "",
    page: int = 1,
    per_page: int = 20,
) -> tuple[list[dict], dict]:
    query = TestCase.query
    if project_id is not None:
        query = query.filter(TestCase.project_id == project_id)
    if suite_name:
        query = query.filter(TestCase.suite_name.ilike(f"%{suite_name.strip()}%"))
    if execution_status:
        query = query.filter(TestCase.execution_status == execution_status.strip().lower())
    if search:
        pattern = f"%{search.strip()}%"
        query = query.filter(or_(TestCase.case_code.ilike(pattern), TestCase.title.ilike(pattern)))
    query = query.order_by(TestCase.id.desc())
    return paginate_query(query, page, per_page, lambda t: t.to_dict())


def create_test_case(data: dict, actor: User) -> TestCase:
    project_id = data.get("project_id")
    if project_id is None:
        raise ValidationError("project_id is required", status=422)
    proj = resolve_project_or_404(int(project_id), actor=None)

    suite_name = clean_str(data.get("suite_name"), 120) or "Regression"
    title = clean_str(data.get("title"), 200)
    if not title:
        raise ValidationError("Test case title is required", status=422)

    tc = TestCase(
        case_code=_next_case_code(),
        project_id=proj.id,
        author_id=actor.id,
        suite_name=suite_name,
        title=title,
        preconditions=str(data.get("preconditions") or "").strip(),
        steps=str(data.get("steps") or "").strip(),
        expected_result=str(data.get("expected_result") or "").strip(),
        execution_status="pending",
    )
    db.session.add(tc)
    db.session.flush()
    record_audit_log("qa.test_case_created", "test_case", tc.id, actor_id=actor.id, details={"case_code": tc.case_code})
    db.session.commit()
    return tc


def execute_test_case(ident: int | str, data: dict, actor: User) -> tuple[TestCase, Bug | None]:
    tc = resolve_test_case_or_404(ident)
    status = normalize_enum(data.get("execution_status"), {"passed", "failed", "blocked"}, "execution_status", default="passed")
    tc.execution_status = status
    tc.last_run_at = utcnow()

    logged_bug = None
    if status == "failed" and bool(data.get("auto_log_bug", True)):
        logged_bug = Bug(
            bug_code=_next_bug_code(),
            project_id=tc.project_id,
            test_case_id=tc.id,
            reporter_id=actor.id,
            title=clean_str(data.get("bug_title") or f"Test failure in {tc.case_code}: {tc.title}", 220),
            severity=normalize_enum(data.get("severity"), BUG_SEVERITIES, "severity", default="high"),
            environment=normalize_enum(data.get("environment"), BUG_ENVS, "environment", default="staging"),
            steps_to_reproduce=str(data.get("notes") or tc.steps or "").strip(),
            status="open",
        )
        db.session.add(logged_bug)
        db.session.flush()

    record_audit_log(
        "qa.test_case_executed",
        "test_case",
        tc.id,
        actor_id=actor.id,
        details={"execution_status": status, "auto_bug_code": logged_bug.bug_code if logged_bug else None},
    )
    db.session.commit()
    return tc, logged_bug
