"""Application factory, security middleware, and blueprint registry for WareSoft."""

import logging
import os
from urllib.parse import urlparse

from flask import Flask, request, session
from sqlalchemy import text

from backend.app.config import BACKEND_DIR, get_config, validate_runtime_env
from backend.app.extensions import db, limiter, migrate
from backend.app.utils.responses import err, ok, register_error_handlers
from backend.app.utils.security import verify_csrf_token

STATE_CHANGING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
CSRF_EXEMPT_PATHS = {
    "/api/v1/auth/login",
    "/api/v1/auth/register",
    "/api/v1/auth/forgot-password",
    "/api/v1/auth/reset-password",
    "/api/v1/github/webhook",
    "/api/auth/login",
    "/api/auth/logout",
}


def _configure_logging(app: Flask) -> None:
    level = logging.DEBUG if app.config.get("DEBUG") else logging.INFO
    if not app.logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter("[%(asctime)s] %(levelname)s in %(module)s: %(message)s")
        )
        app.logger.addHandler(handler)
    app.logger.setLevel(level)


def _register_security_hooks(app: Flask) -> None:
    """Attach HTTP security headers, allowlisted CORS, and CSRF guards."""

    @app.before_request
    def enforce_csrf_and_origin():
        if request.method not in STATE_CHANGING_METHODS:
            return None

        # Validate explicit cross-origin requests against CORS_ALLOWED_ORIGINS.
        origin = request.headers.get("Origin")
        if origin and origin != "null":
            allowed = set(app.config.get("CORS_ALLOWED_ORIGINS", []))
            host_origin = f"{request.scheme}://{request.host}"
            if origin not in allowed and origin != host_origin:
                return err("FORBIDDEN", "Cross-origin state-changing request rejected", 403)
        elif request.headers.get("Referer") and session.get("user_id"):
            ref_parsed = urlparse(request.headers["Referer"])
            ref_origin = f"{ref_parsed.scheme}://{ref_parsed.netloc}"
            allowed = set(app.config.get("CORS_ALLOWED_ORIGINS", []))
            host_origin = f"{request.scheme}://{request.host}"
            if ref_origin not in allowed and ref_origin != host_origin:
                return err("FORBIDDEN", "Cross-origin referer rejected", 403)

        # Enforce CSRF token for cookie-session state mutations when enabled (and not Bearer JWT).
        auth_header = request.headers.get("Authorization", "")
        using_bearer = auth_header.startswith("Bearer ")
        if (
            session.get("user_id")
            and not using_bearer
            and request.path not in CSRF_EXEMPT_PATHS
            and app.config.get("ENFORCE_CSRF_TOKEN", not app.config.get("TESTING", False))
        ):
            token = request.headers.get("X-CSRF-Token")
            if not verify_csrf_token(token):
                return err("FORBIDDEN", "Missing or invalid X-CSRF-Token header", 403)
        return None

    @app.after_request
    def apply_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
        if request.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")

        origin = request.headers.get("Origin")
        if origin and origin in set(app.config.get("CORS_ALLOWED_ORIGINS", [])):
            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers["Access-Control-Allow-Credentials"] = "true"
            response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization, X-CSRF-Token"
            response.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, PATCH, DELETE, OPTIONS"
            response.headers["Vary"] = "Origin"
        return response


def create_app(config_name: str | None = None, overrides: dict | None = None) -> Flask:
    """Construct and configure a Flask application instance."""
    repo_root = os.path.abspath(os.path.join(BACKEND_DIR, ".."))
    app = Flask(
        __name__,
        template_folder=os.path.join(repo_root, "frontend", "templates"),
        static_folder=os.path.join(repo_root, "frontend", "static"),
        static_url_path="/static",
    )

    config_cls = get_config(config_name)
    app.config.from_object(config_cls)
    if overrides:
        app.config.update(overrides)

    validate_runtime_env(app)
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    _configure_logging(app)

    db.init_app(app)
    from backend.app import models  # noqa: F401,E402
    migrate.init_app(app, db, directory=os.path.join(BACKEND_DIR, "migrations"))
    limiter.init_app(app)

    from backend.app.routes.analytics import analytics_bp  # noqa: E402
    from backend.app.routes.auth import auth_bp  # noqa: E402
    from backend.app.routes.billing import billing_bp  # noqa: E402
    from backend.app.routes.clients import clients_bp  # noqa: E402
    from backend.app.routes.deployments import deployments_bp  # noqa: E402
    from backend.app.routes.documents import documents_bp  # noqa: E402
    from backend.app.routes.github import github_bp  # noqa: E402
    from backend.app.routes.maintenance import maintenance_bp  # noqa: E402
    from backend.app.routes.milestones import milestones_bp  # noqa: E402
    from backend.app.routes.notifications import notifications_bp  # noqa: E402
    from backend.app.routes.projects import projects_bp  # noqa: E402
    from backend.app.routes.proposals import proposals_bp  # noqa: E402
    from backend.app.routes.qa import qa_bp  # noqa: E402
    from backend.app.routes.quotations import quotations_bp  # noqa: E402
    from backend.app.routes.rbac import rbac_bp  # noqa: E402
    from backend.app.routes.repositories import repositories_bp  # noqa: E402
    from backend.app.routes.requirements import requirements_bp  # noqa: E402
    from backend.app.routes.sla import sla_bp  # noqa: E402
    from backend.app.routes.sprints import sprints_bp  # noqa: E402
    from backend.app.routes.tasks import tasks_bp  # noqa: E402
    from backend.app.routes.teams import teams_bp  # noqa: E402
    from backend.app.routes.users import users_bp  # noqa: E402
    from backend.app.routes.web import web_bp  # noqa: E402

    app.register_blueprint(auth_bp)
    app.register_blueprint(rbac_bp)
    app.register_blueprint(users_bp)
    app.register_blueprint(clients_bp)
    app.register_blueprint(requirements_bp)
    app.register_blueprint(documents_bp)
    app.register_blueprint(quotations_bp)
    app.register_blueprint(proposals_bp)
    app.register_blueprint(projects_bp)
    app.register_blueprint(milestones_bp)
    app.register_blueprint(sprints_bp)
    app.register_blueprint(tasks_bp)
    app.register_blueprint(teams_bp)
    app.register_blueprint(github_bp)
    app.register_blueprint(repositories_bp)
    app.register_blueprint(qa_bp)
    app.register_blueprint(deployments_bp)
    app.register_blueprint(maintenance_bp)
    app.register_blueprint(sla_bp)
    app.register_blueprint(billing_bp)
    app.register_blueprint(notifications_bp)
    app.register_blueprint(analytics_bp)
    app.register_blueprint(web_bp)

    @app.cli.command("seed-rbac")
    def seed_rbac_command():
        """Populate default WareSoft RBAC roles and permissions."""
        from backend.app.services.rbac_service import seed_rbac

        summary = seed_rbac(commit=True)
        print(f"RBAC seeded: {summary}")

    _register_security_hooks(app)
    register_error_handlers(app)

    @app.get("/api/v1/health")
    def health_check():
        db_status = "connected"
        dialect = db.engine.dialect.name
        try:
            db.session.execute(text("SELECT 1"))
        except Exception:
            db_status = "error"
        return ok(
            {
                "status": "ok" if db_status == "connected" else "degraded",
                "service": "waresoft-backend",
                "environment": app.config.get("ENV_NAME", "development"),
                "version": app.config.get("API_VERSION", "v1"),
                "database": {"dialect": dialect, "status": db_status},
            }
        )

    return app
