"""Application settings.

Values come from environment variables, which python-dotenv can load from
a local .env file. Defaults are safe for local development only.
"""

import os


def normalize_database_url(url):
    """Make hosted PostgreSQL URLs usable by SQLAlchemy.

    Some providers hand out "postgres://..." URLs, which SQLAlchemy 2 no
    longer accepts. They are rewritten to "postgresql://...". An empty value
    returns None, so the app falls back to local SQLite.
    """
    if not url:
        return None
    if url.startswith("postgres://"):
        return "postgresql://" + url[len("postgres://"):]
    return url


class Config:
    """Base settings shared by every environment."""

    SECRET_KEY = os.environ.get("SECRET_KEY") or "dev-only-insecure-key"

    # If DATABASE_URL is not set, create_app() uses a local SQLite file
    # inside Flask's instance folder.
    SQLALCHEMY_DATABASE_URI = normalize_database_url(os.environ.get("DATABASE_URL"))
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Check that a pooled connection is still alive before using it. Hosted
    # PostgreSQL (Neon) closes idle connections; this avoids random errors.
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}

    # Protect HTML forms against cross-site request forgery.
    CSRF_ENABLED = True


class TestConfig(Config):
    """Settings for the pytest suite: a fresh in-memory database for each test."""

    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    CSRF_ENABLED = False
