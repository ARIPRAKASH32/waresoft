"""Application configuration classes for WareSoft / DevNexus backend."""

from datetime import timedelta
import os


class BaseConfig:
    """Base configuration shared across all environments."""

    APP_NAME = "WareSoft"
    API_VERSION = "v1"
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-insecure-waresoft-change-me")
    JSON_SORT_KEYS = False
    MAX_CONTENT_LENGTH = int(os.environ.get("MAX_CONTENT_LENGTH_BYTES", 10 * 1024 * 1024))

    SESSION_COOKIE_NAME = "waresoft_session"
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = False
    PERMANENT_SESSION_LIFETIME = timedelta(days=7)

    RATELIMIT_ENABLED = True
    RATELIMIT_HEADERS_ENABLED = True
    CORS_ALLOWED_ORIGINS = os.environ.get("CORS_ALLOWED_ORIGINS", "http://localhost:5050").split(",")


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
