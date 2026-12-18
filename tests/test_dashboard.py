"""Tests for the dashboard, registration form and inventory pages."""

import re
from datetime import date, timedelta

from app.config import TestConfig
from app.models import AuditLog, Equipment
from helpers import register


def stat(html, name):
    """Read the number shown in a dashboard statistic card."""
    match = re.search(rf'data-stat="{name}">(\d+)<', html)
    assert match, f"stat {name} not found"
    return int(match.group(1))


# ---------- Pages load ----------

def test_pages_load(client):
    for url in ("/", "/equipment/new", "/equipment/"):
        response = client.get(url)
        assert response.status_code == 200, url


def test_dashboard_starts_with_zero_statistics(client):
    html = client.get("/").get_data(as_text=True)
    for name in ("total_assets", "duplicates_prevented", "verified_assets", "pending_assets"):
        assert stat(html, name) == 0
    assert "No equipment registered yet" in html


def test_unknown_page_shows_friendly_404(client):
    response = client.get("/does-not-exist")
    assert response.status_code == 404
    assert "Back to dashboard" in response.get_data(as_text=True)


# ---------- Registration ----------

def test_register_valid_asset(client, app, valid_asset):
    response = register(client, valid_asset, follow_redirects=True)
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Unique data: IT-LAP-0001 registered." in html
    assert "5CD1234XYZ" in html  # visible in the inventory table

    with app.app_context():
        item = Equipment.query.one()
        assert item.status == Equipment.STATUS_VERIFIED
        assert item.registration_date == date(2026, 1, 15)


def test_identifiers_are_normalized(client, app, valid_asset):
    valid_asset["asset_id"] = "  it-lap-0001 "
    valid_asset["serial_number"] = "5cd1234xyz"
    register(client, valid_asset)

    with app.app_context():
        item = Equipment.query.one()
        assert item.asset_id == "IT-LAP-0001"
        assert item.serial_number == "5CD1234XYZ"


def test_missing_fields_are_rejected(client, app):
    response = register(client, {})
    html = response.get_data(as_text=True)

    assert response.status_code == 400
    assert "Please correct the highlighted fields." in html
    assert "Asset ID is required." in html
    assert "Serial number is required." in html
    with app.app_context():
        assert Equipment.query.count() == 0


def test_future_registration_date_is_rejected(client, valid_asset):
    valid_asset["registration_date"] = (date.today() + timedelta(days=1)).isoformat()
    response = register(client, valid_asset)
    assert response.status_code == 400
    assert "cannot be in the future" in response.get_data(as_text=True)


def test_invalid_date_is_rejected(client, valid_asset):
    valid_asset["registration_date"] = "15/01/2026"
    response = register(client, valid_asset)
    assert response.status_code == 400
    assert "Enter a valid date" in response.get_data(as_text=True)


def test_form_keeps_values_after_error(client, valid_asset):
    valid_asset["equipment_name"] = ""
    html = register(client, valid_asset).get_data(as_text=True)
    assert 'value="Latitude 5440"' in html


# ---------- Duplicate prevention ----------

def test_reused_asset_id_is_blocked_as_conflict(client, app, valid_asset):
    register(client, valid_asset)

    duplicate = dict(valid_asset, serial_number="DIFFERENT-SERIAL", asset_id="it-lap-0001")
    response = register(client, duplicate)

    assert response.status_code == 409
    html = response.get_data(as_text=True)
    assert "Conflicting data: Asset ID IT-LAP-0001 already belongs to IT-LAP-0001" in html
    with app.app_context():
        assert Equipment.query.count() == 1
        assert AuditLog.query.count() == 1


def test_reused_serial_number_is_blocked_as_conflict(client, app, valid_asset):
    register(client, valid_asset)

    duplicate = dict(valid_asset, asset_id="IT-LAP-0002", serial_number=" 5cd1234xyz ")
    response = register(client, duplicate)

    assert response.status_code == 409
    assert "Serial number 5CD1234XYZ is already registered under IT-LAP-0001" in response.get_data(as_text=True)
    with app.app_context():
        assert Equipment.query.count() == 1


def test_dashboard_reflects_real_data(client, valid_asset):
    register(client, valid_asset)
    register(client, valid_asset)  # blocked duplicate

    html = client.get("/").get_data(as_text=True)
    assert stat(html, "total_assets") == 1
    assert stat(html, "duplicates_prevented") == 1
    assert stat(html, "verified_assets") == 1
    assert stat(html, "pending_assets") == 0
    assert "IT-LAP-0001" in html  # recent registrations list


# ---------- Security ----------

def test_user_input_is_escaped(client, valid_asset):
    valid_asset["equipment_name"] = "<script>alert(1)</script>"
    html = register(client, valid_asset, follow_redirects=True).get_data(as_text=True)
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html


def csrf_client():
    """An app with CSRF protection switched on, plus a client and admin."""
    from app import create_app
    from app.auth import create_admin

    class CsrfTestConfig(TestConfig):
        CSRF_ENABLED = True

    app = create_app(CsrfTestConfig)
    with app.app_context():
        create_admin("csrf-admin", "a-long-test-password-123")
    return app.test_client()


def form_token(html):
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def test_post_without_csrf_token_is_rejected(valid_asset):
    client = csrf_client()
    response = client.post("/login", data={"username": "csrf-admin", "password": "a-long-test-password-123"})
    assert response.status_code == 400
    assert "form session expired" in response.get_data(as_text=True)


def test_post_with_csrf_token_is_accepted(valid_asset):
    client = csrf_client()
    token = form_token(client.get("/login").get_data(as_text=True))
    response = client.post(
        "/login",
        data={"username": "csrf-admin", "password": "a-long-test-password-123", "csrf_token": token},
    )
    assert response.status_code == 302

    # Signing in issues a new token; the old one no longer works.
    stale = register(client, valid_asset, csrf_token=token)
    assert stale.status_code == 400

    token = form_token(client.get("/equipment/new").get_data(as_text=True))
    response = register(client, valid_asset, csrf_token=token)
    assert response.status_code == 302  # redirect to inventory on success
