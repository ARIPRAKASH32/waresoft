"""Application factory for the WareSoft / DevNexus backend."""

import logging
import os

from flask import Flask
from sqlalchemy import text

from backend.app.config import BACKEND_DIR, get_config, validate_runtime_env
from backend.app.extensions import db, limiter, migrate
from backend.app.utils.responses import ok, register_error_handlers


def _configure_logging(app: Flask) -> None:
    level = logging.DEBUG if app.config.get("DEBUG") else logging.INFO
    if not app.logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter("[%(asctime)s] %(levelname)s in %(module)s: %(message)s")
        )
        app.logger.addHandler(handler)
    app.logger.setLevel(level)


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

    @app.cli.command("seed-rbac")
    def seed_rbac_command():
        """Populate default WareSoft RBAC roles and permissions."""
        from backend.app.services.rbac_service import seed_rbac

        summary = seed_rbac(commit=True)
        print(f"RBAC seeded: {summary}")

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
