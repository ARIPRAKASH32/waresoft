"""Application configuration and environment loading for WareSot / DevNexus."""

from datetime import timedelta
import os
from urllib.parse import quote_plus

from dotenv import load_dotenv

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
REPO_ROOT = os.path.abspath(os.path.join(BACKEND_DIR, ".."))

# Load root .env then backend/.env without overriding explicit shell variables.
load_dotenv(os.path.join(REPO_ROOT, ".env"), override=False)
load_dotenv(os.path.join(BACKEND_DIR, ".env"), override=False)

DEFAULT_DEV_SECRET = "dev-insecure-waresot-change-me"


def build_mysql_uri(env: dict | None = None) -> str:
    """Build a safe MySQL + PyMySQL SQLAlchemy URI from environment variables."""
    src = env if env is not None else os.environ
    user = quote_plus(src.get("MYSQL_USER", "waresot_user"))
    password = quote_plus(src.get("MYSQL_PASSWORD", ""))
    host = src.get("MYSQL_HOST", "127.0.0.1")
    port = src.get("MYSQL_PORT", "3306")
    database = src.get("MYSQL_DATABASE", "waresot_db")
    return f"mysql+pymysql://{user}:{password}@{host}:{port}/{database}?charset=utf8mb4"


class BaseConfig:
    """Base configuration shared across all environments."""

    APP_NAME = "WareSot"
    API_VERSION = "v1"
    SECRET_KEY = os.environ.get("SECRET_KEY", DEFAULT_DEV_SECRET)
    JSON_SORT_KEYS = False
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    UPLOAD_FOLDER = os.environ.get("UPLOAD_FOLDER", os.path.join(BACKEND_DIR, "uploads"))
    MAX_CONTENT_LENGTH = int(os.environ.get("MAX_CONTENT_LENGTH_BYTES", 10 * 1024 * 1024))
    ALLOWED_UPLOAD_EXTENSIONS = {"pdf", "png", "jpg", "jpeg", "docx", "md", "txt", "csv", "json"}

    SESSION_COOKIE_NAME = "waresot_session"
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
    MAIL_SENDER = os.environ.get("MAIL_SENDER", "noreply@waresot.dev")

    RATELIMIT_ENABLED = True
    RATELIMIT_HEADERS_ENABLED = True
    RATELIMIT_STORAGE_URI = os.environ.get("RATELIMIT_STORAGE_URI", "memory://")

    CORS_ALLOWED_ORIGINS = [
        origin.strip()
        for origin in os.environ.get("CORS_ALLOWED_ORIGINS", "http://localhost:5050").split(",")
        if origin.strip()
    ]


class DevelopmentConfig(BaseConfig):
    """Local development configuration (SQLite by default or DATABASE_URL)."""

    ENV_NAME = "development"
    DEBUG = True
    TESTING = False
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL") or (
        f"sqlite:///{os.path.join(BACKEND_DIR, 'waresot_dev.db')}"
    )


class TestingConfig(BaseConfig):
    """Isolated automated test configuration (in-memory SQLite)."""

    ENV_NAME = "testing"
    DEBUG = False
    TESTING = True
    RATELIMIT_ENABLED = False
    SECRET_KEY = "test-suite-ephemeral-signing-key-2026"
    SQLALCHEMY_DATABASE_URI = os.environ.get("TEST_DATABASE_URL", "sqlite:///:memory:")


class ProductionConfig(BaseConfig):
    """Hardened production deployment configuration (MySQL 8.0 primary)."""

    ENV_NAME = "production"
    DEBUG = False
    TESTING = False
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "true").lower() == "true"
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL") or build_mysql_uri()
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        "pool_recycle": 1800,
        "pool_size": 10,
        "max_overflow": 20,
    }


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

# Application configuration settings
