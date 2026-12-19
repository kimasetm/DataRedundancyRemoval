"""Shared pytest fixtures."""

import pytest

from app import create_app
from app.auth import create_admin
from app.config import TestConfig
from app.extensions import db

# Test-only credentials for the in-memory database (never used elsewhere).
TEST_ADMIN_USERNAME = "test-admin"
TEST_ADMIN_PASSWORD = "correct-horse-battery-staple"


@pytest.fixture
def app():
    """A fresh app with an empty in-memory database and one administrator."""
    app = create_app(TestConfig)
    with app.app_context():
        create_admin(TEST_ADMIN_USERNAME, TEST_ADMIN_PASSWORD)
    yield app
    with app.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture
def anon_client(app):
    """A browser that is not signed in."""
    return app.test_client()


@pytest.fixture
def client(app):
    """A browser signed in as the test administrator."""
    client = app.test_client()
    response = client.post(
        "/login", data={"username": TEST_ADMIN_USERNAME, "password": TEST_ADMIN_PASSWORD}
    )
    assert response.status_code == 302, "test login failed"
    return client


@pytest.fixture
def valid_asset():
    """Form data for a valid registration."""
    return {
        "asset_id": "IT-LAP-0001",
        "equipment_name": "Laptop",
        "manufacturer": "Dell",
        "model": "Latitude 5440",
        "serial_number": "5CD1234XYZ",
        "department": "Finance",
        "registration_date": "2026-01-15",
    }
