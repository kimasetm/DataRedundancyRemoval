"""Application settings.

Values come from environment variables, which python-dotenv can load from
a local .env file. Defaults are safe for local development only.
"""

import os


class Config:
    """Base settings shared by every environment."""

    SECRET_KEY = os.environ.get("SECRET_KEY") or "dev-only-insecure-key"

    # If DATABASE_URL is not set, create_app() falls back to a local SQLite
    # file inside Flask's instance folder.
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL") or None
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Protect HTML forms against cross-site request forgery.
    CSRF_ENABLED = True


class TestConfig(Config):
    """Settings for the pytest suite: a fresh in-memory database for each test."""

    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    CSRF_ENABLED = False
