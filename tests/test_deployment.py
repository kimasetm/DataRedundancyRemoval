"""Deployment readiness: configuration, health check, headers, initialization."""

import runpy
from pathlib import Path

import pytest

from app import create_app, engine_options
from app.config import Config, ProductionConfig, TestConfig, get_config
from app.database import describe_database, init_database
from app.extensions import db
from app.models import AdminUser, Equipment
from conftest import TEST_ADMIN_PASSWORD, TEST_ADMIN_USERNAME
from helpers import register

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FAKE_POSTGRES = "postgresql://user:secret-pw@127.0.0.1:1/neondb?sslmode=require"
GOOD_SECRET = "x" * 48


@pytest.fixture
def clean_env(monkeypatch):
    """Remove deployment variables so each test sets exactly what it needs."""
    for name in ("APP_ENV", "RENDER", "SECRET_KEY", "DATABASE_URL",
                 "ADMIN_USERNAME", "ADMIN_PASSWORD"):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def file_config(path):
    """A test configuration that stores data in a real SQLite file."""
    class FileConfig(TestConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{path.as_posix()}"
    return FileConfig


# ---------------------------------------------------------------------------
# Choosing the configuration
# ---------------------------------------------------------------------------

def test_development_is_the_default(clean_env):
    assert get_config() is Config


@pytest.mark.parametrize("name, value", [("APP_ENV", "production"), ("RENDER", "true")])
def test_production_is_detected(clean_env, name, value):
    clean_env.setenv(name, value)
    assert get_config() is ProductionConfig


def test_database_url_comes_from_the_environment(clean_env, tmp_path):
    clean_env.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'env.db').as_posix()}")
    app = create_app(Config)
    assert app.config["SQLALCHEMY_DATABASE_URI"].endswith("env.db")


def test_sqlite_is_used_when_database_url_is_empty(clean_env):
    # Checked on the settings only, so the developer's real
    # instance/assets.db file is never opened by the test suite.
    settings = {}
    Config.load_environment(settings)
    assert settings["SQLALCHEMY_DATABASE_URI"] is None  # create_app() -> instance/assets.db
    assert settings["SECRET_KEY"] == "dev-only-insecure-key"


# ---------------------------------------------------------------------------
# Production safety checks
# ---------------------------------------------------------------------------

def test_production_requires_a_strong_secret_key(clean_env):
    clean_env.setenv("DATABASE_URL", FAKE_POSTGRES)
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        create_app(ProductionConfig)
    clean_env.setenv("SECRET_KEY", "too-short")
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        create_app(ProductionConfig)


def test_production_refuses_sqlite(clean_env, tmp_path):
    clean_env.setenv("SECRET_KEY", GOOD_SECRET)
    with pytest.raises(RuntimeError, match="PostgreSQL"):
        create_app(ProductionConfig)
    clean_env.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'x.db').as_posix()}")
    with pytest.raises(RuntimeError, match="PostgreSQL"):
        create_app(ProductionConfig)


@pytest.fixture
def production_app(clean_env):
    """A production app pointed at a PostgreSQL address where nothing listens."""
    clean_env.setenv("SECRET_KEY", GOOD_SECRET)
    clean_env.setenv("DATABASE_URL", FAKE_POSTGRES)
    return create_app(ProductionConfig)


def test_production_uses_psycopg_and_neon_friendly_pool(production_app):
    uri = production_app.config["SQLALCHEMY_DATABASE_URI"]
    assert uri.startswith("postgresql+psycopg://")
    options = production_app.config["SQLALCHEMY_ENGINE_OPTIONS"]
    assert options["pool_pre_ping"] is True
    assert options["pool_recycle"] < 300
    assert options["connect_args"]["prepare_threshold"] is None


def test_production_cookies_and_https_headers(production_app):
    client = production_app.test_client()
    response = client.get("/login", headers={"X-Forwarded-Proto": "https"})
    assert response.status_code == 200
    assert "Secure" in response.headers["Set-Cookie"]
    assert "max-age=31536000" in response.headers["Strict-Transport-Security"]


def test_health_reports_database_failure_without_details(production_app):
    response = production_app.test_client().get("/health")
    assert response.status_code == 503
    assert response.get_json() == {"status": "error", "database": "unavailable"}
    assert "secret-pw" not in response.get_data(as_text=True)


def test_engine_options_for_sqlite():
    assert engine_options("sqlite:///x.db") == {"pool_pre_ping": True}


def test_describe_database_hides_credentials():
    text = describe_database("postgresql+psycopg://user:secret-pw@ep-x.neon.tech/neondb?sslmode=require")
    assert text == "PostgreSQL at ep-x.neon.tech"
    assert "secret-pw" not in text and "user" not in text


# ---------------------------------------------------------------------------
# Health check and security headers
# ---------------------------------------------------------------------------

def test_health_check_is_public_and_healthy(anon_client):
    response = anon_client.get("/health")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok", "database": "ok"}
    assert response.headers["Cache-Control"] == "no-store"


def test_security_headers(anon_client):
    headers = anon_client.get("/login").headers
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["X-Frame-Options"] == "DENY"
    assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
    assert "script-src 'self'" in headers["Content-Security-Policy"]
    assert "Strict-Transport-Security" not in headers  # only over HTTPS in production


# ---------------------------------------------------------------------------
# Safe initialization and persistence
# ---------------------------------------------------------------------------

def test_init_database_is_safe_to_repeat(tmp_path, clean_env):
    app = create_app(file_config(tmp_path / "repeat.db"))
    with app.app_context():
        db.session.add(Equipment(
            asset_id="KEEP-1", equipment_name="Laptop", manufacturer="Nimbus", model="A1",
            serial_number="KEEP-SN-1", department="Finance",
            registration_date=__import__("datetime").date(2026, 1, 1),
        ))
        db.session.commit()

    init_database(app)
    init_database(app)

    with app.app_context():
        assert Equipment.query.count() == 1


def test_first_admin_is_created_from_environment_only_once(tmp_path, clean_env):
    app = create_app(file_config(tmp_path / "admin.db"))
    clean_env.setenv("ADMIN_USERNAME", "Render-Admin")
    clean_env.setenv("ADMIN_PASSWORD", "first-deploy-password-1")
    assert init_database(app)["admin_created"] is True

    # A later start with a different password must not change the account.
    clean_env.setenv("ADMIN_PASSWORD", "attacker-chosen-password-2")
    assert init_database(app)["admin_created"] is False
    with app.app_context():
        assert AdminUser.query.count() == 1
        client = app.test_client()
        ok = client.post("/login", data={"username": "render-admin",
                                         "password": "first-deploy-password-1"})
        assert ok.status_code == 302


def test_weak_bootstrap_password_stops_startup(tmp_path, clean_env):
    app = create_app(file_config(tmp_path / "weak.db"))
    clean_env.setenv("ADMIN_USERNAME", "admin")
    clean_env.setenv("ADMIN_PASSWORD", "short")
    with pytest.raises(ValueError, match="at least 12 characters"):
        init_database(app)


def test_data_persists_after_restart(tmp_path, valid_asset):
    """Register data, throw the app away, start a new one on the same database."""
    config = file_config(tmp_path / "persist.db")

    first = create_app(config)
    with first.app_context():
        from app.auth import create_admin
        create_admin(TEST_ADMIN_USERNAME, TEST_ADMIN_PASSWORD)
    client = first.test_client()
    client.post("/login", data={"username": TEST_ADMIN_USERNAME, "password": TEST_ADMIN_PASSWORD})
    assert register(client, valid_asset).status_code == 302
    with first.app_context():
        db.engine.dispose()  # "stop" the first app

    second = create_app(config)
    client = second.test_client()
    client.post("/login", data={"username": TEST_ADMIN_USERNAME, "password": TEST_ADMIN_PASSWORD})
    assert "IT-LAP-0001" in client.get("/equipment/").get_data(as_text=True)
    with second.app_context():
        db.engine.dispose()


# ---------------------------------------------------------------------------
# Deployment files
# ---------------------------------------------------------------------------

def test_gunicorn_config(clean_env, tmp_path):
    clean_env.setenv("PORT", "12345")
    clean_env.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'gunicorn.db').as_posix()}")
    settings = runpy.run_path(str(PROJECT_ROOT / "gunicorn.conf.py"))
    assert settings["bind"] == "0.0.0.0:12345"
    assert settings["workers"] >= 1

    class FakeServer:
        class log:
            messages = []

            @classmethod
            def info(cls, message, *args):
                cls.messages.append(message % args)

    settings["on_starting"](FakeServer)  # creates tables once, before workers start
    assert "Database ready: SQLite (local file)" in FakeServer.log.messages[0]
    assert (tmp_path / "gunicorn.db").exists()


def test_env_example_contains_placeholders_only():
    text = (PROJECT_ROOT / ".env.example").read_text(encoding="utf-8")
    values = dict(
        line.split("=", 1) for line in text.splitlines()
        if line and not line.startswith("#") and "=" in line
    )
    assert set(values) == {"APP_ENV", "SECRET_KEY", "DATABASE_URL", "ADMIN_USERNAME", "ADMIN_PASSWORD"}
    assert values["SECRET_KEY"] == "replace-with-a-long-random-value"
    assert values["DATABASE_URL"] == values["ADMIN_PASSWORD"] == ""


def test_render_blueprint_keeps_secrets_out_of_the_repo():
    text = (PROJECT_ROOT / "render.yaml").read_text(encoding="utf-8")
    assert "healthCheckPath: /health" in text
    assert "gunicorn -c gunicorn.conf.py wsgi:app" in text
    assert "plan: free" in text
    for key in ("DATABASE_URL", "ADMIN_USERNAME", "ADMIN_PASSWORD"):
        block = text.split(f"key: {key}", 1)[1].split("- key:", 1)[0]
        assert "sync: false" in block and "value:" not in block


def test_outdated_schema_stops_startup_with_a_clear_message(tmp_path):
    """An old table without a newer column must not fail later on random pages."""
    import sqlite3

    path = tmp_path / "old.db"
    connection = sqlite3.connect(path)
    connection.execute(
        "CREATE TABLE admin_users (id INTEGER PRIMARY KEY, username VARCHAR(50), "
        "password_hash VARCHAR(255))"
    )
    connection.commit()
    connection.close()

    with pytest.raises(RuntimeError, match="table 'admin_users' is missing .*session_version"):
        create_app(file_config(path))
