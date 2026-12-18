"""Database tests: schema, constraints, CRUD, search, transactions and demo data."""

from datetime import date

import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.commands import DEMO_EQUIPMENT
from app.config import normalize_database_url
from app.extensions import db
from app.models import AuditLog, Equipment
from app.services import detection
from app.services import equipment as service
from helpers import register


def make_equipment(**overrides):
    """Build an Equipment row with sensible fictional defaults."""
    values = dict(
        asset_id="IT-LAP-0001",
        equipment_name="Laptop",
        manufacturer="Nimbus Computing",
        model="AeroBook 14",
        serial_number="NMB-14A-00001",
        department="Finance",
        registration_date=date(2026, 1, 15),
    )
    values.update(overrides)
    return Equipment(**values)


def add(*items):
    db.session.add_all(items)
    db.session.commit()
    return items[0] if len(items) == 1 else items


@pytest.fixture
def ctx(app):
    """Run the test inside an application context."""
    with app.app_context():
        yield


# ---------------------------------------------------------------------------
# Schema and constraints
# ---------------------------------------------------------------------------

def test_tables_exist(ctx):
    tables = inspect(db.engine).get_table_names()
    assert {"equipment", "audit_log", "submission_tokens"} <= set(tables)


def test_unique_constraints_have_portable_names(ctx):
    names = {uc["name"] for uc in inspect(db.engine).get_unique_constraints("equipment")}
    assert {"uq_equipment_asset_id", "uq_equipment_serial_number"} <= names


def test_database_rejects_duplicate_asset_id(ctx):
    add(make_equipment())
    db.session.add(make_equipment(serial_number="OTHER-SERIAL"))
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()
    assert Equipment.query.count() == 1


def test_database_rejects_duplicate_serial_number(ctx):
    add(make_equipment())
    db.session.add(make_equipment(asset_id="IT-LAP-0002"))
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()


def test_database_rejects_unknown_status(ctx):
    db.session.add(make_equipment(status="lost"))
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()


def test_defaults_and_timestamps(ctx):
    item = add(make_equipment())
    assert item.status == Equipment.STATUS_VERIFIED
    assert item.created_at is not None
    first_update = item.updated_at

    item.department = "Sales"
    db.session.commit()
    assert item.updated_at >= first_update


@pytest.mark.parametrize(
    "url, expected",
    [
        ("postgres://u:p@host/db", "postgresql+psycopg://u:p@host/db"),
        ("postgresql://u:p@host/db?sslmode=require", "postgresql+psycopg://u:p@host/db?sslmode=require"),
        (" postgresql://u:p@host/db ", "postgresql+psycopg://u:p@host/db"),
        ("sqlite:///local.db", "sqlite:///local.db"),
        ("", None),
        (None, None),
    ],
)
def test_database_url_normalization(url, expected):
    assert normalize_database_url(url) == expected


# ---------------------------------------------------------------------------
# Server-side validation
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "field, value, message",
    [
        ("asset_id", "IT LAP 01", "may only contain"),
        ("serial_number", "SN#123", "may only contain"),
        ("asset_id", "A" * 51, "50 characters or fewer"),
        ("equipment_name", "   ", "is required"),
        ("registration_date", "1985-06-01", "1990 or later"),
    ],
)
def test_invalid_values_are_rejected(client, valid_asset, field, value, message):
    valid_asset[field] = value
    response = register(client, valid_asset)
    assert response.status_code == 400
    assert message in response.get_data(as_text=True)


def test_clean_form_rejects_invalid_status(valid_asset):
    data, errors = service.clean_form(dict(valid_asset, status="lost"), include_status=True)
    assert errors == {"status": "Choose a valid status."}


# ---------------------------------------------------------------------------
# Search and filtering
# ---------------------------------------------------------------------------

@pytest.fixture
def sample_items(ctx):
    add(
        make_equipment(),
        make_equipment(
            asset_id="IT-PRN-0001", equipment_name="Laser Printer", manufacturer="Inkwell Imaging",
            model="LaserPro 400", serial_number="IWI-LP4-00001", department="Operations",
            status=Equipment.STATUS_PENDING,
        ),
        make_equipment(
            asset_id="IT-LAP-0002", equipment_name="Laptop", manufacturer="Nimbus Computing",
            model="AeroBook 16", serial_number="NMB-16B-00002", department="Operations",
        ),
    )


def asset_ids(items):
    return sorted(item.asset_id for item in items)


def test_search_is_partial_and_case_insensitive(sample_items):
    assert asset_ids(service.search_equipment("laserpro")) == ["IT-PRN-0001"]
    assert asset_ids(service.search_equipment("nimbus")) == ["IT-LAP-0001", "IT-LAP-0002"]
    assert asset_ids(service.search_equipment("16b")) == ["IT-LAP-0002"]


def test_filter_by_department_and_status(sample_items):
    assert asset_ids(service.search_equipment(department="Operations")) == [
        "IT-LAP-0002", "IT-PRN-0001"
    ]
    assert asset_ids(service.search_equipment(status="pending")) == ["IT-PRN-0001"]
    assert asset_ids(
        service.search_equipment("laptop", department="Operations", status="verified")
    ) == ["IT-LAP-0002"]


def test_search_treats_wildcards_as_text(sample_items):
    assert service.search_equipment("%") == []
    assert service.search_equipment("_") == []


def test_sort_by_asset_id(sample_items):
    items = service.search_equipment(sort="asset_id")
    assert [i.asset_id for i in items] == ["IT-LAP-0001", "IT-LAP-0002", "IT-PRN-0001"]


def test_inventory_page_applies_filters(client, sample_items):
    html = client.get("/equipment/?q=printer").get_data(as_text=True)
    assert "IT-PRN-0001" in html
    assert "IT-LAP-0001" not in html
    assert "Showing 1 of 3 items" in html

    html = client.get("/equipment/?q=nothing-matches").get_data(as_text=True)
    assert "No equipment matches your search" in html


def test_list_departments_and_breakdown(sample_items):
    assert service.list_departments() == ["Finance", "Operations"]
    assert service.department_breakdown() == [("Operations", 2), ("Finance", 1)]


# ---------------------------------------------------------------------------
# Editing
# ---------------------------------------------------------------------------

def edit_form(item, **changes):
    form = {
        "asset_id": item.asset_id,
        "equipment_name": item.equipment_name,
        "manufacturer": item.manufacturer,
        "model": item.model,
        "serial_number": item.serial_number,
        "department": item.department,
        "registration_date": item.registration_date.isoformat(),
        "status": item.status,
    }
    form.update(changes)
    return form


def test_edit_page_is_prefilled(client, sample_items):
    html = client.get("/equipment/1/edit").get_data(as_text=True)
    assert 'value="IT-LAP-0001"' in html
    assert 'value="AeroBook 14"' in html


def test_edit_saves_changes(client, sample_items):
    item = db.session.get(Equipment, 1)
    response = client.post(
        "/equipment/1/edit",
        data=edit_form(item, department="Sales", status="pending"),
        follow_redirects=True,
    )
    assert "Equipment IT-LAP-0001 updated successfully." in response.get_data(as_text=True)

    db.session.expire_all()
    item = db.session.get(Equipment, 1)
    assert item.department == "Sales"
    assert item.status == Equipment.STATUS_PENDING


def test_saving_without_changing_ids_is_not_a_duplicate(client, sample_items):
    item = db.session.get(Equipment, 1)
    response = client.post("/equipment/1/edit", data=edit_form(item, model="AeroBook 14 Gen 2"))
    assert response.status_code == 302
    assert AuditLog.query.count() == 0


def test_edit_cannot_take_another_items_serial(client, sample_items):
    item = db.session.get(Equipment, 1)
    response = client.post(
        "/equipment/1/edit", data=edit_form(item, serial_number="iwi-lp4-00001")
    )
    assert response.status_code == 409
    assert "Serial number IWI-LP4-00001 is already registered under IT-PRN-0001" in response.get_data(as_text=True)

    db.session.expire_all()
    assert db.session.get(Equipment, 1).serial_number == "NMB-14A-00001"
    assert AuditLog.query.count() == 1


def test_edit_missing_item_returns_404(client):
    assert client.get("/equipment/999/edit").status_code == 404


# ---------------------------------------------------------------------------
# Deletion
# ---------------------------------------------------------------------------

def test_delete_requires_confirmation(client, sample_items):
    response = client.get("/equipment/1/delete")
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "Yes, delete permanently" in html
    assert Equipment.query.count() == 3  # viewing the page deletes nothing


def test_confirmed_delete_removes_item(client, sample_items):
    response = client.post("/equipment/1/delete", follow_redirects=True)
    assert "Equipment IT-LAP-0001 was deleted." in response.get_data(as_text=True)
    assert db.session.get(Equipment, 1) is None
    assert Equipment.query.count() == 2


def test_delete_missing_item_returns_404(client):
    assert client.post("/equipment/999/delete").status_code == 404


# ---------------------------------------------------------------------------
# Transactions and error handling
# ---------------------------------------------------------------------------

def failing_commit():
    raise SQLAlchemyError("simulated database outage")


def test_failed_save_rolls_back_and_shows_error(client, app, valid_asset, monkeypatch):
    with app.app_context():
        monkeypatch.setattr(db.session, "commit", failing_commit)
        response = register(client, valid_asset)
        monkeypatch.undo()

        assert response.status_code == 500
        assert "A database error occurred and nothing was saved." in response.get_data(as_text=True)
        assert Equipment.query.count() == 0


def test_failed_delete_keeps_item(client, sample_items, monkeypatch):
    monkeypatch.setattr(db.session, "commit", failing_commit)
    response = client.post("/equipment/1/delete", follow_redirects=True)
    monkeypatch.undo()

    assert "A database error occurred" in response.get_data(as_text=True)
    db.session.expire_all()
    assert Equipment.query.count() == 3


def test_unique_constraint_catches_race_condition(client, sample_items, valid_asset, monkeypatch):
    """Simulate two users saving the same item at once: the app check passes,
    but the database UNIQUE constraint still blocks the duplicate."""
    monkeypatch.setattr(detection, "check_identifiers", lambda *args, **kwargs: None)
    duplicate = dict(valid_asset, asset_id="IT-LAP-0001", serial_number="NEW-SERIAL")

    response = register(client, duplicate)

    assert response.status_code == 409
    assert "just registered by another user" in response.get_data(as_text=True)
    assert Equipment.query.count() == 3
    assert AuditLog.query.count() == 1


# ---------------------------------------------------------------------------
# Demo data commands
# ---------------------------------------------------------------------------

def test_seed_demo_is_repeatable_and_removable(app):
    runner = app.test_cli_runner()

    result = runner.invoke(args=["seed-demo"])
    assert f"Added {len(DEMO_EQUIPMENT)} sample equipment record(s)." in result.output

    result = runner.invoke(args=["seed-demo"])
    assert "Added 0 sample equipment record(s)." in result.output

    with app.app_context():
        assert Equipment.query.count() == len(DEMO_EQUIPMENT)
        assert Equipment.query.filter_by(status=Equipment.STATUS_PENDING).count() == 1
        add(make_equipment())  # real data must survive remove-demo

    result = runner.invoke(args=["remove-demo"])
    assert f"Removed {len(DEMO_EQUIPMENT)} sample equipment record(s)." in result.output

    with app.app_context():
        assert asset_ids(Equipment.query.all()) == ["IT-LAP-0001"]
