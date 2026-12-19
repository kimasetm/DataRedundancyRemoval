"""Optional tests against a real PostgreSQL database (for example a Neon branch).

They are skipped unless TEST_DATABASE_URL is set. Because they create and
DROP every table, the database name must contain "test", so they can never
run against the production database by accident:

    $env:TEST_DATABASE_URL = "postgresql://USER:PASSWORD@HOST/assetguard_test?sslmode=require"
    python -m pytest tests/test_postgres.py -v
"""

import os
from datetime import date
from urllib.parse import urlsplit

import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from app import create_app
from app.auth import create_admin
from app.config import TestConfig, normalize_database_url
from app.database import init_database
from app.extensions import db
from app.models import Equipment
from helpers import register

RAW_URL = os.environ.get("TEST_DATABASE_URL", "")
DATABASE_NAME = urlsplit(RAW_URL).path.lstrip("/") if RAW_URL else ""

pytestmark = [
    pytest.mark.skipif(not RAW_URL, reason="TEST_DATABASE_URL is not set"),
    pytest.mark.skipif(
        bool(RAW_URL) and "test" not in DATABASE_NAME.lower(),
        reason="Refusing to run: the TEST_DATABASE_URL database name must contain 'test'",
    ),
]


class PostgresTestConfig(TestConfig):
    SQLALCHEMY_DATABASE_URI = normalize_database_url(RAW_URL)


@pytest.fixture
def pg_app():
    app = create_app(PostgresTestConfig)
    with app.app_context():
        db.drop_all()
        db.create_all()
        create_admin("pg-admin", "postgres-test-password-1")
    yield app
    with app.app_context():
        db.session.remove()
        db.drop_all()
        db.engine.dispose()


def make(**overrides):
    values = dict(asset_id="PG-0001", equipment_name="Laptop", manufacturer="Dell",
                  model="Latitude 5440", serial_number="PG-SN-1", department="Finance",
                  registration_date=date(2026, 1, 1))
    values.update(overrides)
    return Equipment(**values)


def test_tables_and_constraints_exist(pg_app):
    with pg_app.app_context():
        inspector = inspect(db.engine)
        assert {"equipment", "audit_log", "submission_tokens", "admin_users"} <= set(
            inspector.get_table_names()
        )
        names = {c["name"] for c in inspector.get_unique_constraints("equipment")}
        assert {"uq_equipment_asset_id", "uq_equipment_serial_number"} <= names


def test_unique_constraint_is_enforced_by_postgres(pg_app):
    with pg_app.app_context():
        db.session.add(make())
        db.session.commit()
        db.session.add(make(asset_id="PG-0002"))
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()


def test_full_registration_flow_and_persistence(pg_app, valid_asset):
    client = pg_app.test_client()
    client.post("/login", data={"username": "pg-admin", "password": "postgres-test-password-1"})
    assert register(client, valid_asset).status_code == 302
    assert register(client, valid_asset).status_code == 409  # duplicate blocked

    # A second app instance (a "restart") sees the same data.
    restarted = create_app(PostgresTestConfig)
    init_database(restarted)
    with restarted.app_context():
        assert Equipment.query.filter_by(asset_id="IT-LAP-0001").count() == 1
        db.engine.dispose()


def test_health_check_on_postgres(pg_app):
    assert pg_app.test_client().get("/health").get_json() == {"status": "ok", "database": "ok"}
