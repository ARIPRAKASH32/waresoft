"""Unified SSR workspace routes and frontend DevNexus compatibility bridges."""

from flask import Blueprint, jsonify, render_template, request, session

from backend.app.models.clients import ClientRequirement
from backend.app.models.delivery import Project, Task
from backend.app.routes.auth import resolve_authenticated_user
from backend.app.services.deployment_service import trigger_deployment
from backend.app.services.requirement_service import create_requirement
from backend.app.services.task_service import get_kanban_columns

web_bp = Blueprint("web_pages", __name__)


@web_bp.app_context_processor
def inject_global_data():
    """Populate global template variables expected across Ari's Jinja2 workspaces."""
    return {
        "app_name": "WareSoft",
        "platform_codename": "WareSoft",
        "current_user": session.get(
            "user",
            {
                "name": "Ari Prakash",
                "email": "ariprakash32@gmail.com",
                "role": "Frontend Lead",
                "avatar": "AP",
                "active_project": "WareSoft Core",
            },
        ),
        "system_status": {
            "env": "PROD",
            "version": "v2.4.2",
            "commit": "9b10618",
            "uptime": "99.98%",
        },
    }


@web_bp.route("/")
@web_bp.route("/about")
@web_bp.route("/services")
@web_bp.route("/portfolio")
@web_bp.route("/contact")
@web_bp.route("/careers")
def home():
    return render_template("public/home.html", title="Software Delivery Operating System")


@web_bp.route("/auth")
@web_bp.route("/login")
def login():
    tab = request.args.get("tab", "login")
    return render_template("auth/portal.html", active_tab=tab, title="Identity Portal")


@web_bp.route("/register")
def register():
    return render_template("auth/portal.html", active_tab="register", title="Create Account")


@web_bp.route("/forgot-password")
def forgot_password():
    return render_template("auth/portal.html", active_tab="forgot", title="Reset Password")


@web_bp.route("/admin")
def admin_dashboard():
    tab = request.args.get("tab", "overview")
    return render_template("admin/workspace.html", active_tab=tab, title="Command & Analytics")


@web_bp.route("/admin/users")
@web_bp.route("/admin/clients")
def admin_directory():
    return render_template("admin/workspace.html", active_tab="directory", title="Clients & Users")


@web_bp.route("/admin/analytics")
def admin_analytics():
    return render_template("admin/workspace.html", active_tab="analytics", title="Velocity Analytics")


@web_bp.route("/client")
def client_dashboard():
    tab = request.args.get("tab", "overview")
    return render_template("client/workspace.html", active_tab=tab, title="Client & Commercial")


@web_bp.route("/client/profile")
def client_profile():
    return render_template("client/workspace.html", active_tab="profile", title="Organization & MSA")


@web_bp.route("/requirements/submit")
def requirement_submit():
    return render_template("client/workspace.html", active_tab="submit", title="Submit Requirement")


@web_bp.route("/requirements")
@web_bp.route("/requirements/<int:req_id>")
def requirements_list(req_id=None):
    return render_template("client/workspace.html", active_tab="requirements", title="Requirements Ledger")


@web_bp.route("/quotations")
@web_bp.route("/quotations/<int:quote_id>")
@web_bp.route("/quotations/<int:quote_id>/approval")
def quotations_list(quote_id=None):
    return render_template("client/workspace.html", active_tab="quotes", title="Quotations & Sign-off")


@web_bp.route("/projects")
@web_bp.route("/projects/<int:project_id>")
def projects_dashboard(project_id=101):
    tab = request.args.get("tab", "directory")
    return render_template(
        "projects/workspace.html",
        project_id=project_id,
        active_tab=tab,
        title="Projects & Delivery",
    )


@web_bp.route("/projects/<int:project_id>/kanban")
def project_kanban(project_id):
    return render_template(
        "projects/workspace.html",
        project_id=project_id,
        active_tab="kanban",
        title="Sprint Kanban",
    )


@web_bp.route("/projects/<int:project_id>/milestones")
def project_milestones(project_id):
    return render_template(
        "projects/workspace.html",
        project_id=project_id,
        active_tab="milestones",
        title="Milestones",
    )


@web_bp.route("/projects/<int:project_id>/tasks")
def project_tasks(project_id):
    return render_template(
        "projects/workspace.html",
        project_id=project_id,
        active_tab="tasks",
        title="Task Backlog",
    )


@web_bp.route("/projects/<int:project_id>/team")
def project_team(project_id):
    return render_template(
        "projects/workspace.html",
        project_id=project_id,
        active_tab="team",
        title="Team Allocation",
    )


@web_bp.route("/developer")
def developer_dashboard():
    tab = request.args.get("tab", "sprint")
    return render_template("developer/workspace.html", active_tab=tab, title="Engineering & QA")


@web_bp.route("/developer/github")
def developer_github():
    return render_template("developer/workspace.html", active_tab="github", title="GitHub PRs & Commits")


@web_bp.route("/qa")
@web_bp.route("/qa/bugs")
def qa_dashboard():
    return render_template("developer/workspace.html", active_tab="qa", title="QA & Defects")


@web_bp.route("/qa/test-cases")
def qa_test_cases():
    return render_template("developer/workspace.html", active_tab="tests", title="Test Suites")


@web_bp.route("/operations")
@web_bp.route("/deployment")
def deployment_dashboard():
    tab = request.args.get("tab", "deployments")
    return render_template("operations/workspace.html", active_tab=tab, title="Cloud Ops & Billing")


@web_bp.route("/deployment/releases")
def deployment_releases():
    return render_template("operations/workspace.html", active_tab="releases", title="Release History")


@web_bp.route("/maintenance")
@web_bp.route("/maintenance/<int:ticket_id>")
def maintenance_list(ticket_id=None):
    return render_template(
        "operations/workspace.html",
        active_tab="maintenance",
        title="SLA Support Tickets",
    )


@web_bp.route("/billing")
@web_bp.route("/billing/<int:invoice_id>")
def billing_list(invoice_id=None):
    return render_template("operations/workspace.html", active_tab="billing", title="Billing & Invoices")


@web_bp.route("/account")
@web_bp.route("/profile")
def profile():
    tab = request.args.get("tab", "profile")
    return render_template("account/workspace.html", active_tab=tab, title="Account & Alerts")


@web_bp.route("/notifications")
def notifications_center():
    return render_template(
        "account/workspace.html",
        active_tab="notifications",
        title="Notification Stream",
    )


@web_bp.route("/api/requirements", methods=["GET", "POST"])
def compat_api_requirements():
    """Frontend compatibility bridge backed by DB when authenticated, else showcase fixtures."""
    user = resolve_authenticated_user()
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        if user is not None:
            payload = dict(data)
            if not payload.get("overview"):
                payload["overview"] = f"Submitted requirement: {payload.get('title', 'Untitled')}"
            req = create_requirement(payload, user)
            return (
                jsonify(
                    {
                        "success": True,
                        "id": req.id,
                        "code": req.code,
                        "status": req.status.upper(),
                        "message": f"Requirement {req.code} successfully registered.",
                    }
                ),
                201,
            )
        return (
            jsonify(
                {
                    "success": True,
                    "id": 1042,
                    "status": "SUBMITTED",
                    "message": "Requirement RFP-1042 successfully registered.",
                }
            ),
            201,
        )

    rows = ClientRequirement.query.order_by(ClientRequirement.id.desc()).limit(20).all()
    if rows:
        return jsonify({"requirements": [r.to_dict() for r in rows]})
    return jsonify(
        {
            "requirements": [
                {
                    "id": 1041,
                    "title": "Cloud Native Payment Gateway",
                    "client": "FinTech Global",
                    "budget": "$45,000",
                    "status": "Under Review",
                    "priority": "High",
                    "created_at": "2026-11-20",
                },
                {
                    "id": 1040,
                    "title": "Warehouse IoT Telemetry Hub",
                    "client": "Logix Logistics",
                    "budget": "$78,000",
                    "status": "Approved",
                    "priority": "Critical",
                    "created_at": "2026-11-18",
                },
            ]
        }
    )


@web_bp.route("/api/kanban/tasks", methods=["GET", "POST", "PUT"])
def compat_api_kanban_tasks():
    """Frontend Kanban compatibility bridge reading live DB tasks or showcase columns."""
    user = resolve_authenticated_user()
    if Task.query.count() > 0 and user is not None:
        return jsonify({"columns": get_kanban_columns(user)})
    return jsonify(
        {
            "columns": {
                "backlog": [
                    {
                        "id": "T-204",
                        "title": "Webhook Retry Exponential Backoff",
                        "priority": "high",
                        "assignee": "AP",
                        "points": 5,
                    },
                    {
                        "id": "T-209",
                        "title": "Optimize Jinja2 SSR Cache Headers",
                        "priority": "medium",
                        "assignee": "AP",
                        "points": 3,
                    },
                ],
                "in_progress": [
                    {
                        "id": "T-198",
                        "title": "Blend Design Tokens & Workspace Tabs",
                        "priority": "critical",
                        "assignee": "AP",
                        "points": 8,
                    },
                    {
                        "id": "T-201",
                        "title": "Three.js Service Fabric Visualizer",
                        "priority": "high",
                        "assignee": "AP",
                        "points": 8,
                    },
                ],
                "code_review": [
                    {
                        "id": "T-195",
                        "title": "Admin RBAC Middleware",
                        "priority": "high",
                        "assignee": "Datcha",
                        "points": 5,
                    }
                ],
                "completed": [
                    {
                        "id": "T-185",
                        "title": "Architecture Blueprint & Schema",
                        "priority": "low",
                        "assignee": "AP",
                        "points": 3,
                    }
                ],
            }
        }
    )


@web_bp.route("/api/deployment/trigger", methods=["POST"])
def compat_api_deploy_trigger():
    """Frontend deployment panel compatibility bridge."""
    data = request.get_json(silent=True) or {}
    env = data.get("environment", "staging")
    user = resolve_authenticated_user()
    if user is not None and Project.query.first() is not None:
        proj = Project.query.order_by(Project.id.asc()).first()
        dep = trigger_deployment({"project_id": proj.id, "environment": env}, user)
        return jsonify(
            {
                "success": True,
                "deployment_id": dep.deploy_code,
                "environment": dep.environment,
                "status": "BUILDING",
                "message": f"Build triggered for {dep.environment} from commit {dep.commit_sha}",
            }
        )
    return jsonify(
        {
            "success": True,
            "deployment_id": "dep-8841",
            "environment": env,
            "status": "BUILDING",
            "message": f"Build triggered for {env} from commit 9b10618",
        }
    )
