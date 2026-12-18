"""Shared pytest fixtures."""

import pytest

from app import create_app
from app.config import TestConfig
from app.extensions import db


@pytest.fixture
def app():
    """A fresh app with an empty in-memory database for every test."""
    app = create_app(TestConfig)
    yield app
    with app.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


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
