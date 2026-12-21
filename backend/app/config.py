"""Application configuration and environment loading for WareSoft / DevNexus."""

from datetime import timedelta
import os

from dotenv import load_dotenv

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
REPO_ROOT = os.path.abspath(os.path.join(BACKEND_DIR, ".."))

# Load root .env then backend/.env without overriding explicit shell variables.
load_dotenv(os.path.join(REPO_ROOT, ".env"), override=False)
load_dotenv(os.path.join(BACKEND_DIR, ".env"), override=False)

DEFAULT_DEV_SECRET = "dev-insecure-waresoft-change-me"


class BaseConfig:
    """Base configuration shared across all environments."""

    APP_NAME = "WareSoft"
    API_VERSION = "v1"
    SECRET_KEY = os.environ.get("SECRET_KEY", DEFAULT_DEV_SECRET)
    JSON_SORT_KEYS = False

    UPLOAD_FOLDER = os.environ.get("UPLOAD_FOLDER", os.path.join(BACKEND_DIR, "uploads"))
    MAX_CONTENT_LENGTH = int(os.environ.get("MAX_CONTENT_LENGTH_BYTES", 10 * 1024 * 1024))
    ALLOWED_UPLOAD_EXTENSIONS = {"pdf", "png", "jpg", "jpeg", "docx", "md", "txt", "csv", "json"}

    SESSION_COOKIE_NAME = "waresoft_session"
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = False
    PERMANENT_SESSION_LIFETIME = timedelta(days=7)

    GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")
    GITHUB_WEBHOOK_SECRET = os.environ.get("GITHUB_WEBHOOK_SECRET", "")

    MAIL_SERVER = os.environ.get("MAIL_SERVER", "localhost")
    MAIL_PORT = int(os.environ.get("MAIL_PORT", 587))
    MAIL_USERNAME = os.environ.get("MAIL_USERNAME", "")
    MAIL_PASSWORD = os.environ.get("MAIL_PASSWORD", "")
    MAIL_SENDER = os.environ.get("MAIL_SENDER", "noreply@waresoft.dev")

    RATELIMIT_ENABLED = True
    RATELIMIT_HEADERS_ENABLED = True
    RATELIMIT_STORAGE_URI = os.environ.get("RATELIMIT_STORAGE_URI", "memory://")

    CORS_ALLOWED_ORIGINS = [
        origin.strip()
        for origin in os.environ.get("CORS_ALLOWED_ORIGINS", "http://localhost:5050").split(",")
        if origin.strip()
    ]


class DevelopmentConfig(BaseConfig):
    """Local development configuration."""

    ENV_NAME = "development"
    DEBUG = True
    TESTING = False


class TestingConfig(BaseConfig):
    """Isolated automated test configuration."""

    ENV_NAME = "testing"
    DEBUG = False
    TESTING = True
    RATELIMIT_ENABLED = False
    SECRET_KEY = "test-suite-ephemeral-signing-key-2026"


class ProductionConfig(BaseConfig):
    """Hardened production deployment configuration."""

    ENV_NAME = "production"
    DEBUG = False
    TESTING = False
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "true").lower() == "true"


config_by_name = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
    "default": DevelopmentConfig,
}


def get_config(config_name: str | None = None):
    """Resolve configuration class by explicit name or FLASK_ENV variable."""
    name = (config_name or os.environ.get("FLASK_ENV") or "development").strip().lower()
    return config_by_name.get(name, DevelopmentConfig)


def validate_runtime_env(app) -> None:
    """Enforce production secret hygiene when running outside dev/test."""
    if app.config.get("ENV_NAME") == "production" and not app.config.get("TESTING"):
        secret = app.config.get("SECRET_KEY", "")
        if not secret or secret == DEFAULT_DEV_SECRET or len(secret) < 16:
            raise RuntimeError("Production deployment requires a strong SECRET_KEY (>= 16 chars).")
