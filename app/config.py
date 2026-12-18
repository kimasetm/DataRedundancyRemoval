"""Application settings.

All secrets come from environment variables, never from the code:

    SECRET_KEY     signs session cookies (required in production)
    DATABASE_URL   PostgreSQL connection string (required in production)
    APP_ENV        "production" on Render, anything else means development

python-dotenv loads them from a local .env file during development.
Production values are set in the Render dashboard.
"""

import os
from datetime import timedelta

DEV_SECRET_KEY = "dev-only-insecure-key"


def normalize_database_url(url):
    """Turn a hosted PostgreSQL URL into one SQLAlchemy can use.

    Neon and other providers give "postgresql://..." or "postgres://..."
    URLs. Both are rewritten to "postgresql+psycopg://..." so SQLAlchemy
    uses the psycopg 3 driver from requirements.txt. Query options such as
    "?sslmode=require" are kept. An empty value returns None, which means
    "use local SQLite".
    """
    if not url:
        return None
    url = url.strip()
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def is_production():
    """True on Render, or whenever APP_ENV=production is set.

    Render always sets RENDER=true, so production safety checks apply even
    if APP_ENV is forgotten.
    """
    return (
        os.environ.get("APP_ENV", "").lower() == "production"
        or os.environ.get("RENDER", "").lower() == "true"
    )


class Config:
    """Development settings (also the base for the other configurations)."""

    ENV_NAME = "development"

    # Real values are read from the environment in load_environment(), when
    # the app is created (not when this file is imported).
    SECRET_KEY = DEV_SECRET_KEY
    SQLALCHEMY_DATABASE_URI = None  # None -> instance/assets.db (SQLite)
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Create missing tables when the app starts. Production does this once
    # in the Gunicorn master process instead (see gunicorn.conf.py).
    AUTO_CREATE_TABLES = True

    # Sessions: cookie only readable by the server, not sent on cross-site
    # requests, and expires after 8 hours of inactivity.
    SESSION_COOKIE_NAME = "assetguard_session"
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = False
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)
    SESSION_REFRESH_EACH_REQUEST = True

    CSRF_ENABLED = True
    LOGIN_REQUIRED = True

    # Login protection: lock an account for 15 minutes after 5 failed logins.
    MAX_FAILED_LOGINS = 5
    LOCKOUT_MINUTES = 15
    MIN_PASSWORD_LENGTH = 12
    PASSWORD_HASH_METHOD = "scrypt"  # salted, memory-hard hashing

    @classmethod
    def load_environment(cls, app_config):
        """Copy SECRET_KEY and DATABASE_URL from environment variables."""
        app_config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or cls.SECRET_KEY
        app_config["SQLALCHEMY_DATABASE_URI"] = normalize_database_url(
            os.environ.get("DATABASE_URL")
        )

    @classmethod
    def validate(cls, app_config):
        """Check settings before the app starts. Development accepts defaults."""


class ProductionConfig(Config):
    """Settings for Render + Neon. Refuses to start with unsafe values."""

    ENV_NAME = "production"
    AUTO_CREATE_TABLES = False
    SESSION_COOKIE_SECURE = True  # cookies only travel over HTTPS
    PREFERRED_URL_SCHEME = "https"

    @classmethod
    def validate(cls, app_config):
        secret = app_config.get("SECRET_KEY") or ""
        if secret == DEV_SECRET_KEY or len(secret) < 32:
            raise RuntimeError(
                "SECRET_KEY must be set to a random value of at least 32 characters "
                "in production."
            )
        uri = app_config.get("SQLALCHEMY_DATABASE_URI") or ""
        if not uri.startswith("postgresql"):
            raise RuntimeError(
                "DATABASE_URL must point to PostgreSQL (Neon) in production. "
                "SQLite files on Render are deleted on every deploy or restart."
            )


class TestConfig(Config):
    """Settings for the pytest suite: a fresh in-memory database for each test."""

    ENV_NAME = "testing"
    TESTING = True
    SECRET_KEY = "test-secret-key"
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    CSRF_ENABLED = False
    # Fast hashing so each test does not spend time on scrypt (tests only).
    PASSWORD_HASH_METHOD = "pbkdf2:sha256:1000"

    @classmethod
    def load_environment(cls, app_config):
        """Tests never read real secrets or databases from the environment."""


def get_config():
    return ProductionConfig if is_production() else Config
