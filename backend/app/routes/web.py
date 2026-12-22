"""Unified SSR workspace routes and DB-backed frontend compatibility bridges."""

from flask import Blueprint, jsonify, render_template, request, session
from sqlalchemy import func

from backend.app.extensions import db
from backend.app.models.auth import User
from backend.app.models.clients import Client, ClientRequirement
from backend.app.models.commercial import Proposal, Quotation
from backend.app.models.delivery import Milestone, Project, ProjectMember, Sprint, Task
from backend.app.models.engineering import Bug, Commit, PullRequest, Repository, TestCase
from backend.app.models.finance_alerts import AuditLog, Invoice, Notification
from backend.app.models.operations import Deployment, ReleaseVersion, SupportTicket
from backend.app.routes.auth import resolve_authenticated_user
from backend.app.services.analytics_service import get_velocity_report
from backend.app.services.auth_service import sync_session_user
from backend.app.services.client_service import is_client_scoped_only
from backend.app.services.deployment_service import trigger_deployment
from backend.app.services.rbac_service import user_has_permissions
from backend.app.services.requirement_service import create_requirement
from backend.app.services.task_service import _serialize_kanban_task, get_kanban_columns, update_task
from backend.app.utils.security import get_or_create_csrf_token
from backend.app.utils.validation import ValidationError

web_bp = Blueprint("web_pages", __name__)


def _serialize_session_user(user: User | None) -> dict | None:
    if user is None:
        return None
    primary_role = user.job_title or (
        user.role_names[0].replace("_", " ").title() if user.role_names else "Member"
    )
    return {
        "id": user.id,
        "name": user.full_name,
        "email": user.email,
        "role": primary_role,
        "roles": user.role_names,
        "permissions": sorted(user.permission_codes),
        "organization": user.organization_name or "WareSot",
        "job_title": user.job_title or primary_role,
        "avatar": user.avatar_initials,
        "active_project": "WareSot",
    }


@web_bp.app_context_processor
def inject_global_data():
    """Populate authenticated session context, CSRF token, and live release status."""
    user_obj = resolve_authenticated_user()
    if user_obj is not None and session.get("user_id") == user_obj.id and not session.get("user"):
        sync_session_user(user_obj)

    csrf_token = get_or_create_csrf_token()
    unread_count = (
        Notification.query.filter_by(user_id=user_obj.id, is_read=False).count()
        if user_obj is not None
        else 0
    )
    latest_release = ReleaseVersion.query.order_by(ReleaseVersion.id.desc()).first()

    def _has_perm(perm: str) -> bool:
        return bool(user_obj is not None and user_has_permissions(user_obj, (perm,)))

    return {
        "app_name": "WareSot",
        "platform_codename": "WareSot",
        "is_authenticated": user_obj is not None,
        "current_user": _serialize_session_user(user_obj),
        "csrf_token": csrf_token,
        "unread_notifications": unread_count,
        "has_perm": _has_perm,
        "system_status": {
            "env": "PROD",
            "version": latest_release.version_tag if latest_release else "v2.4.2",
            "commit": latest_release.commit_sha[:7] if latest_release else "70bfb85",
            "uptime": "99.98%",
        },
    }


def _client_names_map() -> dict[int, str]:
    return {c.id: c.company_name for c in Client.query.all()}


def _user_map() -> dict[int, User]:
    return {u.id: u for u in User.query.all()}


def _scoped_projects(user: User | None) -> list[Project]:
    query = Project.query
    if user is not None and is_client_scoped_only(user):
        query = query.join(Client, Client.id == Project.client_id).filter(Client.user_id == user.id)
    return query.order_by(Project.id.asc()).all()


def _serialize_project_card(project: Project, client_names: dict[int, str]) -> dict:
    payload = project.to_dict()
    payload["client_name"] = client_names.get(project.client_id, "Enterprise Client")
    payload["budget_usd"] = f"${project.budget_cents // 100:,}"
    active_sprint = (
        Sprint.query.filter_by(project_id=project.id)
        .order_by((Sprint.status == "active").desc(), Sprint.id.desc())
        .first()
    )
    payload["sprint_label"] = active_sprint.name if active_sprint else project.status.replace("_", " ").title()
    return payload


def _projects_context(project_ident: int | str | None, active_tab: str) -> dict:
    user = resolve_authenticated_user()
    client_names = _client_names_map()
    users = _user_map()
    raw_projects = _scoped_projects(user)
    project_cards = [_serialize_project_card(p, client_names) for p in raw_projects]

    selected = None
    query_sel = (request.args.get("project") or str(project_ident or "")).strip()
    if query_sel:
        for p in raw_projects:
            if (
                str(p.id) == query_sel
                or p.code.lower() == query_sel.lower()
                or p.code.lower() == f"nx-{query_sel.lower()}"
                or p.code.lower() == f"prj-{query_sel.lower()}"
            ):
                selected = p
                break
    if selected is None and raw_projects:
        selected = raw_projects[0]

    milestones = []
    tasks_list = []
    kanban_cols = {"backlog": [], "in_progress": [], "code_review": [], "completed": []}
    members_list = []
    sprints_list = []

    if selected is not None:
        milestones = [
            {
                **m.to_dict(),
                "amount_usd": f"${m.amount_cents // 100:,}",
            }
            for m in Milestone.query.filter_by(project_id=selected.id).order_by(Milestone.id.asc()).all()
        ]
        raw_tasks = Task.query.filter_by(project_id=selected.id).order_by(Task.position.asc(), Task.id.desc()).all()
        for t in raw_tasks:
            t_dict = _serialize_kanban_task(t)
            assignee_names = []
            if user is not None:
                for a in t.assignments:
                    u = users.get(a.user_id)
                    if u:
                        assignee_names.append(u.full_name)
            t_dict["assignee"] = t_dict["assignee"] if user is not None else "Staff"
            t_dict["assignee_names"] = ", ".join(assignee_names) if assignee_names else ("Assigned" if user is None and t.assignments else "Unassigned")
            tasks_list.append(t_dict)
            if t.status in kanban_cols:
                kanban_cols[t.status].append(t_dict)

        if user is not None:
            for m in ProjectMember.query.filter_by(project_id=selected.id).all():
                u = users.get(m.user_id)
                if u:
                    members_list.append(
                        {
                            "user_id": u.id,
                            "name": u.full_name,
                            "avatar": u.avatar_initials,
                            "role": m.project_role,
                            "allocation_pct": m.allocation_pct,
                        }
                    )
        sprints_list = [s.to_dict() for s in Sprint.query.filter_by(project_id=selected.id).order_by(Sprint.id.asc()).all()]

    clients_choices = []
    if user is not None and user_has_permissions(user, ("projects:manage",)):
        clients_choices = [{"id": c.id, "company_name": c.company_name} for c in Client.query.order_by(Client.company_name.asc()).all()]

    return {
        "active_tab": active_tab,
        "projects": project_cards,
        "active_project": _serialize_project_card(selected, client_names) if selected else None,
        "milestones": milestones,
        "tasks": tasks_list,
        "kanban_cols": kanban_cols,
        "members": members_list,
        "sprints": sprints_list,
        "clients_choices": clients_choices,
    }


def _client_context(active_tab: str) -> dict:
    user = resolve_authenticated_user()
    client_names = _client_names_map()
    users = _user_map()
    projects = _scoped_projects(user)

    client_record = None
    if user is not None and is_client_scoped_only(user):
        client_record = Client.query.filter_by(user_id=user.id).first()
    elif user is not None:
        client_record = Client.query.order_by(Client.id.asc()).first()

    req_query = ClientRequirement.query
    if user is not None and is_client_scoped_only(user) and client_record:
        req_query = req_query.filter(
            (ClientRequirement.client_id == client_record.id) | (ClientRequirement.submitted_by == user.id)
        )
    requirements = [r.to_dict() for r in req_query.order_by(ClientRequirement.id.desc()).limit(25).all()]

    qt_query = Quotation.query
    if user is not None and is_client_scoped_only(user) and client_record:
        qt_query = qt_query.filter_by(client_id=client_record.id)
    quotations = []
    for q in qt_query.order_by(Quotation.id.desc()).all():
        q_dict = q.to_dict()
        q_dict["client_name"] = client_names.get(q.client_id, "Enterprise Client")
        q_dict["total_usd"] = f"${q.total_cents // 100:,}"
        for item in q_dict["items"]:
            item["total_usd"] = f"${item['line_total_cents'] // 100:,}"
        quotations.append(q_dict)

    prop_query = Proposal.query
    if user is not None and is_client_scoped_only(user) and client_record:
        prop_ids = [q["id"] for q in quotations]
        prop_query = prop_query.filter(Proposal.quotation_id.in_(prop_ids)) if prop_ids else prop_query.filter(Proposal.id == -1)
    proposals = [p.to_dict() for p in prop_query.order_by(Proposal.id.desc()).all()]

    active_proj = _serialize_project_card(projects[0], client_names) if projects else None
    escrow_total = sum(p.budget_cents for p in projects) // 100
    avg_progress = round(sum(p.progress_pct for p in projects) / len(projects)) if projects else 0
    pending_quotes_count = sum(1 for p in proposals if p["status"] == "pending_approval")

    leads = []
    if user is not None and projects:
        for m in ProjectMember.query.filter_by(project_id=projects[0].id).limit(4).all():
            u = users.get(m.user_id)
            if u:
                leads.append({"name": u.full_name, "avatar": u.avatar_initials, "role": m.project_role})

    org_info = None
    if user is not None and client_record is not None:
        org_info = {
            "id": client_record.id,
            "company_name": client_record.company_name,
            "industry": client_record.industry,
            "tax_ein": client_record.tax_ein or "Pending verification",
            "msa_signed_at": client_record.msa_signed_at.strftime("%b %d, %Y") if client_record.msa_signed_at else None,
        }

    return {
        "active_tab": active_tab,
        "client_projects": [_serialize_project_card(p, client_names) for p in projects],
        "featured_project": active_proj,
        "requirements": requirements,
        "quotations": quotations,
        "proposals": proposals,
        "org_info": org_info,
        "tech_leads": leads,
        "metrics": {
            "projects_count": len(projects),
            "avg_completion": avg_progress,
            "pending_proposals": pending_quotes_count,
            "escrow_usd": f"${escrow_total:,}",
        },
    }


def _developer_context(active_tab: str) -> dict:
    user = resolve_authenticated_user()
    users = _user_map()
    tasks = Task.query.order_by(Task.id.desc()).limit(15).all()
    if user is not None:
        assigned = [
            _serialize_kanban_task(t)
            for t in tasks
            if any(a.user_id == user.id for a in t.assignments)
        ]
        if not assigned:
            assigned = [_serialize_kanban_task(t) for t in tasks[:6]]
    else:
        assigned = [{**_serialize_kanban_task(t), "assignee": "Staff"} for t in tasks[:6]]

    prs = []
    for pr in PullRequest.query.order_by(PullRequest.id.desc()).limit(15).all():
        pr_dict = pr.to_dict()
        if user is None:
            pr_dict["author_handle"] = "verified-contributor"
        prs.append(pr_dict)

    bugs = []
    for b in Bug.query.order_by(Bug.id.desc()).limit(15).all():
        owner = users.get(b.assignee_id)
        bugs.append(
            {
                **b.to_dict(),
                "owner_name": owner.full_name if (user is not None and owner) else "Engineering Team",
            }
        )

    test_cases = [tc.to_dict() for tc in TestCase.query.order_by(TestCase.id.asc()).all()]
    passed_cases = sum(1 for tc in test_cases if tc["execution_status"] == "passed")
    pass_rate = round((passed_cases / len(test_cases)) * 100) if test_cases else 100
    open_bugs_count = sum(1 for b in bugs if b["status"] not in {"resolved", "verified", "closed"})
    open_prs_count = sum(1 for pr in prs if pr["status"] == "open")

    return {
        "active_tab": active_tab,
        "assigned_tasks": assigned,
        "assigned_points": sum(t["story_points"] for t in assigned),
        "pull_requests": prs,
        "open_prs_count": open_prs_count,
        "bugs": bugs,
        "open_bugs_count": open_bugs_count,
        "test_cases": test_cases,
        "qa_pass_rate": pass_rate,
        "projects": [{"id": p.id, "code": p.code, "name": p.name} for p in Project.query.order_by(Project.id.asc()).all()],
    }


def _operations_context(active_tab: str) -> dict:
    user = resolve_authenticated_user()
    client_names = _client_names_map()
    projects = _scoped_projects(user)

    deployments = [d.to_dict() for d in Deployment.query.order_by(Deployment.id.desc()).limit(15).all()]
    releases = [r.to_dict() for r in ReleaseVersion.query.order_by(ReleaseVersion.id.desc()).limit(10).all()]

    tkt_query = SupportTicket.query
    inv_query = Invoice.query
    if user is not None and is_client_scoped_only(user):
        client_obj = Client.query.filter_by(user_id=user.id).first()
        if client_obj:
            tkt_query = tkt_query.filter_by(client_id=client_obj.id)
            inv_query = inv_query.filter_by(client_id=client_obj.id)
        else:
            tkt_query = tkt_query.filter(SupportTicket.id == -1)
            inv_query = inv_query.filter(Invoice.id == -1)

    tickets = [t.to_dict() for t in tkt_query.order_by(SupportTicket.id.desc()).limit(15).all()]
    invoices = []
    for inv in inv_query.order_by(Invoice.id.desc()).limit(15).all():
        inv_dict = inv.to_dict()
        inv_dict["client_name"] = client_names.get(inv.client_id, "Enterprise Client")
        inv_dict["total_usd"] = f"${inv.total_cents // 100:,}"
        inv_dict["remaining_cents"] = max(0, inv.total_cents - inv.paid_cents)
        inv_dict["summary"] = inv.items[0].description if inv.items else f"Project #{inv.project_id}"
        invoices.append(inv_dict)

    env_latest = {}
    for env_name in ("local", "staging", "production"):
        dep = Deployment.query.filter_by(environment=env_name).order_by(Deployment.id.desc()).first()
        env_latest[env_name] = dep.to_dict() if dep else None

    return {
        "active_tab": active_tab,
        "deployments": deployments,
        "env_latest": env_latest,
        "releases": releases,
        "tickets": tickets,
        "invoices": invoices,
        "projects": [{"id": p.id, "code": p.code, "name": p.name} for p in projects],
    }


def _admin_context(active_tab: str) -> dict:
    user = resolve_authenticated_user()
    client_names = _client_names_map()
    projects = [_serialize_project_card(p, client_names) for p in Project.query.order_by(Project.id.asc()).all()]

    billed_cents = int(
        db.session.query(func.coalesce(func.sum(Invoice.total_cents), 0))
        .filter(Invoice.status != "void")
        .scalar()
        or 0
    )
    open_reqs = ClientRequirement.query.filter(
        ClientRequirement.status.notin_(["approved", "rejected", "archived"])
    ).count()
    velocity = get_velocity_report()

    proposals = []
    for prop in Proposal.query.filter_by(status="pending_approval").order_by(Proposal.id.desc()).all():
        q = db.session.get(Quotation, prop.quotation_id)
        proposals.append(
            {
                **prop.to_dict(),
                "total_usd": f"${q.total_cents // 100:,}" if q else "$0",
            }
        )

    users_list = []
    clients_list = []
    audit_logs = []
    if user is not None and user_has_permissions(user, ("users:read",)):
        users_list = [u.to_dict() for u in User.query.order_by(User.id.asc()).all()]
    if user is not None and user_has_permissions(user, ("clients:read",)):
        clients_list = [c.to_dict() for c in Client.query.order_by(Client.id.asc()).all()]
    if user is not None and user_has_permissions(user, ("audit:read",)):
        audit_logs = [a.to_dict() for a in AuditLog.query.order_by(AuditLog.id.desc()).limit(10).all()]

    return {
        "active_tab": active_tab,
        "projects": projects,
        "proposals": proposals,
        "velocity": velocity,
        "users_list": users_list,
        "clients_list": clients_list,
        "audit_logs": audit_logs,
        "stats": {
            "active_projects": len([p for p in projects if p["status"] == "active"]),
            "open_requirements": open_reqs,
            "avg_velocity": velocity["average_completed_velocity"],
            "billed_usd": f"${billed_cents // 100:,}",
        },
    }


@web_bp.route("/")
@web_bp.route("/about")
@web_bp.route("/services")
@web_bp.route("/portfolio")
@web_bp.route("/contact")
@web_bp.route("/careers")
def home():
    client_names = _client_names_map()
    projects = [_serialize_project_card(p, client_names) for p in Project.query.order_by(Project.id.asc()).limit(6).all()]
    requirements_preview = [
        {"id": r.code, "title": r.title, "status": r.status.replace("_", " ").title()}
        for r in ClientRequirement.query.order_by(ClientRequirement.id.desc()).limit(3).all()
    ]
    total_budget_usd = sum(p.budget_cents for p in Project.query.all()) // 100
    tasks_total = Task.query.count()
    tasks_done = Task.query.filter_by(status="completed").count()
    healthy_deploys = Deployment.query.filter_by(status="healthy").count()
    return render_template(
        "public/home.html",
        title="Software Delivery Operating System",
        projects=projects,
        requirements_preview=requirements_preview,
        metrics={
            "projects_count": Project.query.count(),
            "clients_count": Client.query.count(),
            "tasks_total": tasks_total,
            "tasks_done": tasks_done,
            "healthy_deploys": healthy_deploys,
            "portfolio_usd": f"${total_budget_usd:,}",
        },
    )


@web_bp.route("/auth")
@web_bp.route("/login")
def login():
    tab = request.args.get("tab", "login")
    if tab not in {"login", "register", "forgot"}:
        tab = "login"
    next_url = request.args.get("next", "")
    return render_template("auth/portal.html", active_tab=tab, next_url=next_url, title="Identity Portal")


@web_bp.route("/register")
def register():
    return render_template("auth/portal.html", active_tab="register", next_url=request.args.get("next", ""), title="Create Account")


@web_bp.route("/forgot-password")
def forgot_password():
    return render_template("auth/portal.html", active_tab="forgot", next_url="", title="Reset Password")


@web_bp.route("/admin")
def admin_dashboard():
    tab = request.args.get("tab", "overview")
    return render_template("admin/workspace.html", title="Command & Analytics", **_admin_context(tab))


@web_bp.route("/admin/users")
@web_bp.route("/admin/clients")
def admin_directory():
    return render_template("admin/workspace.html", title="Clients & Users", **_admin_context("directory"))


@web_bp.route("/admin/analytics")
def admin_analytics():
    return render_template("admin/workspace.html", title="Velocity Analytics", **_admin_context("analytics"))


@web_bp.route("/client")
def client_dashboard():
    tab = request.args.get("tab", "overview")
    return render_template("client/workspace.html", title="Client & Commercial", **_client_context(tab))


@web_bp.route("/client/profile")
def client_profile():
    return render_template("client/workspace.html", title="Organization & MSA", **_client_context("profile"))


@web_bp.route("/requirements/submit")
def requirement_submit():
    return render_template("client/workspace.html", title="Submit Requirement", **_client_context("submit"))


@web_bp.route("/requirements")
@web_bp.route("/requirements/<int:req_id>")
def requirements_list(req_id=None):
    return render_template("client/workspace.html", title="Requirements Ledger", **_client_context("requirements"))


@web_bp.route("/quotations")
@web_bp.route("/quotations/<int:quote_id>")
@web_bp.route("/quotations/<int:quote_id>/approval")
def quotations_list(quote_id=None):
    return render_template("client/workspace.html", title="Quotations & Sign-off", **_client_context("quotes"))


@web_bp.route("/projects")
@web_bp.route("/projects/<int:project_id>")
def projects_dashboard(project_id=None):
    tab = request.args.get("tab", "directory")
    ctx = _projects_context(project_id, tab)
    return render_template("projects/workspace.html", project_id=project_id or 101, title="Projects & Delivery", **ctx)


@web_bp.route("/projects/<int:project_id>/kanban")
def project_kanban(project_id):
    return render_template("projects/workspace.html", project_id=project_id, title="Sprint Kanban", **_projects_context(project_id, "kanban"))


@web_bp.route("/projects/<int:project_id>/milestones")
def project_milestones(project_id):
    return render_template("projects/workspace.html", project_id=project_id, title="Milestones", **_projects_context(project_id, "milestones"))


@web_bp.route("/projects/<int:project_id>/tasks")
def project_tasks(project_id):
    return render_template("projects/workspace.html", project_id=project_id, title="Task Backlog", **_projects_context(project_id, "tasks"))


@web_bp.route("/projects/<int:project_id>/team")
def project_team(project_id):
    return render_template("projects/workspace.html", project_id=project_id, title="Team Allocation", **_projects_context(project_id, "team"))


@web_bp.route("/developer")
def developer_dashboard():
    tab = request.args.get("tab", "sprint")
    return render_template("developer/workspace.html", title="Engineering & QA", **_developer_context(tab))


@web_bp.route("/developer/github")
def developer_github():
    return render_template("developer/workspace.html", title="GitHub PRs & Commits", **_developer_context("github"))


@web_bp.route("/qa")
@web_bp.route("/qa/bugs")
def qa_dashboard():
    return render_template("developer/workspace.html", title="QA & Defects", **_developer_context("qa"))


@web_bp.route("/qa/test-cases")
def qa_test_cases():
    return render_template("developer/workspace.html", title="Test Suites", **_developer_context("tests"))


@web_bp.route("/operations")
@web_bp.route("/deployment")
def deployment_dashboard():
    tab = request.args.get("tab", "deployments")
    return render_template("operations/workspace.html", title="Cloud Ops & Billing", **_operations_context(tab))


@web_bp.route("/deployment/releases")
def deployment_releases():
    return render_template("operations/workspace.html", title="Release History", **_operations_context("releases"))


@web_bp.route("/maintenance")
@web_bp.route("/maintenance/<int:ticket_id>")
def maintenance_list(ticket_id=None):
    return render_template("operations/workspace.html", title="SLA Support Tickets", **_operations_context("maintenance"))


@web_bp.route("/billing")
@web_bp.route("/billing/<int:invoice_id>")
def billing_list(invoice_id=None):
    return render_template("operations/workspace.html", title="Billing & Invoices", **_operations_context("billing"))


@web_bp.route("/account")
@web_bp.route("/profile")
def profile():
    tab = request.args.get("tab", "profile")
    user = resolve_authenticated_user()
    notifications = (
        [n.to_dict() for n in Notification.query.filter_by(user_id=user.id).order_by(Notification.id.desc()).limit(25).all()]
        if user is not None
        else []
    )
    return render_template("account/workspace.html", active_tab=tab, notifications=notifications, title="Account & Alerts")


@web_bp.route("/notifications")
def notifications_center():
    user = resolve_authenticated_user()
    notifications = (
        [n.to_dict() for n in Notification.query.filter_by(user_id=user.id).order_by(Notification.id.desc()).limit(25).all()]
        if user is not None
        else []
    )
    return render_template("account/workspace.html", active_tab="notifications", notifications=notifications, title="Notification Stream")


@web_bp.post("/api/public/brief")
def api_public_brief():
    """Persist a software project brief from the public landing inquiry form."""
    data = request.get_json(silent=True) or {}
    full_name = (data.get("name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    overview = (data.get("overview") or "").strip()
    if not full_name or "@" not in email or len(overview) < 10:
        return (
            jsonify(
                {
                    "success": False,
                    "message": "Provide a valid name, email, and technical overview (at least 10 characters).",
                }
            ),
            422,
        )

    client_obj = Client.query.filter_by(billing_email=email).first()
    if client_obj is None:
        company = (data.get("company") or full_name).strip()[:180]
        client_obj = Client(
            company_name=company,
            industry="Enterprise Software",
            billing_email=email,
            tier="standard",
            status="onboarding",
        )
        db.session.add(client_obj)
        db.session.flush()

    last_req = ClientRequirement.query.order_by(ClientRequirement.id.desc()).first()
    num = 1050 if last_req is None else 1050 + last_req.id
    code = f"RFP-{num}"
    while ClientRequirement.query.filter_by(code=code).first() is not None:
        num += 1
        code = f"RFP-{num}"

    req = ClientRequirement(
        code=code,
        client_id=client_obj.id,
        title=f"Software Brief: {full_name[:120]}",
        category="saas",
        priority="high",
        budget_band="$50k - $100k",
        overview=overview,
        status="submitted",
    )
    db.session.add(req)
    db.session.commit()
    return (
        jsonify(
            {
                "success": True,
                "code": req.code,
                "message": f"Brief {req.code} saved and routed to engineering leads.",
            }
        ),
        201,
    )


@web_bp.route("/api/requirements", methods=["GET", "POST"])
def compat_api_requirements():
    """DB-backed requirements endpoint scoped to caller session when authenticated."""
    user = resolve_authenticated_user()
    if request.method == "POST":
        if user is None:
            return jsonify({"success": False, "message": "Please sign in to submit requirements."}), 401
        data = request.get_json(silent=True) or {}
        payload = dict(data)
        if not payload.get("overview"):
            payload["overview"] = f"Submitted software requirement: {payload.get('title', 'Untitled')}"
        try:
            req = create_requirement(payload, user)
        except ValidationError as exc:
            return jsonify({"success": False, "message": exc.message}), exc.status
        return (
            jsonify(
                {
                    "success": True,
                    "id": req.id,
                    "code": req.code,
                    "status": req.status.upper(),
                    "requirement": req.to_dict(),
                    "message": f"Requirement {req.code} saved to database.",
                }
            ),
            201,
        )

    rows = ClientRequirement.query.order_by(ClientRequirement.id.desc()).limit(20).all()
    return jsonify({"requirements": [r.to_dict() for r in rows]})


@web_bp.route("/api/kanban/tasks", methods=["GET", "POST", "PUT"])
def compat_api_kanban_tasks():
    """Real DB-backed Kanban endpoint."""
    user = resolve_authenticated_user()
    if request.method in {"POST", "PUT"}:
        if user is None:
            return jsonify({"success": False, "message": "Sign in to modify sprint tasks."}), 401
        data = request.get_json(silent=True) or {}
        task_ident = data.get("id") or data.get("code")
        try:
            task = update_task(task_ident, {"status": data.get("status")}, user)
            return jsonify({"success": True, "task": _serialize_kanban_task(task)})
        except ValidationError as exc:
            return jsonify({"success": False, "message": exc.message}), exc.status

    pid_raw = request.args.get("project_id")
    project_id = int(pid_raw) if pid_raw and pid_raw.isdigit() else None
    columns = get_kanban_columns(user, project_id=project_id) if user is not None else {
        col: [
            _serialize_kanban_task(t)
            for t in (
                Task.query.filter_by(status=col, project_id=project_id)
                if project_id
                else Task.query.filter_by(status=col)
            )
            .order_by(Task.position.asc(), Task.id.desc())
            .all()
        ]
        for col in ("backlog", "in_progress", "code_review", "completed")
    }
    return jsonify({"columns": columns})


@web_bp.route("/api/deployment/trigger", methods=["POST"])
def compat_api_deploy_trigger():
    """Trigger real environment deployment for authenticated authorized users."""
    user = resolve_authenticated_user()
    if user is None:
        return jsonify({"success": False, "message": "Sign in to trigger environment deployments."}), 401
    if not user_has_permissions(user, ("deployments:trigger",)):
        return jsonify({"success": False, "message": "Deployment permission required."}), 403
    data = request.get_json(silent=True) or {}
    env = data.get("environment", "staging")
    pid = data.get("project_id")
    proj = db.session.get(Project, int(pid)) if pid and str(pid).isdigit() else Project.query.order_by(Project.id.asc()).first()
    if proj is None:
        return jsonify({"success": False, "message": "No project available for deployment."}), 404
    try:
        dep = trigger_deployment({"project_id": proj.id, "environment": env}, user)
    except ValidationError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status
    return jsonify(
        {
            "success": True,
            "deployment_id": dep.deploy_code,
            "environment": dep.environment,
            "status": dep.status.upper(),
            "deployment": dep.to_dict(),
            "message": f"Deployment {dep.deploy_code} started for {dep.environment} ({dep.commit_sha}).",
        }
    )
