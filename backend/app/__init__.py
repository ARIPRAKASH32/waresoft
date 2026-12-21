"""Application factory for the WareSoft / DevNexus backend."""

import logging
import os

from flask import Flask

from backend.app.config import get_config, validate_runtime_env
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
    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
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
    register_error_handlers(app)

    @app.get("/api/v1/health")
    def health_check():
        return ok(
            {
                "status": "ok",
                "service": "waresoft-backend",
                "environment": app.config.get("ENV_NAME", "development"),
                "version": app.config.get("API_VERSION", "v1"),
            }
        )

    return app
