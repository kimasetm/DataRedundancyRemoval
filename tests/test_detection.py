"""Tests for the duplicate-detection algorithm and its classifications.

Categories under test:
    unique, duplicate, possible duplicate (false-positive review),
    conflict, invalid, plus repeated (simultaneous) submissions.
"""

import re
from datetime import date

import pytest

from app.extensions import db
from app.models import AuditLog, Equipment, SubmissionToken
from app.services import detection
from app.services import equipment as service
from helpers import new_token, register

# The example from the project brief.
LT_1001 = {
    "asset_id": "LT-1001",
    "equipment_name": "Laptop",
    "manufacturer": "Dell",
    "model": "Latitude 5440",
    "serial_number": "SN001",
    "department": "Finance",
    "registration_date": "2026-03-01",
}
LT_1002 = dict(LT_1001, asset_id="LT-1002", serial_number="SN002")


def html_of(response):
    return response.get_data(as_text=True)


def stat(html, name):
    return int(re.search(rf'data-stat="{name}">(\d+)<', html).group(1))


def audit_events():
    return [entry.event for entry in AuditLog.query.order_by(AuditLog.id).all()]


@pytest.fixture
def ctx(app):
    with app.app_context():
        yield


@pytest.fixture
def lt_1001(ctx):
    """LT-1001 already registered, saved straight to the database."""
    item = Equipment(
        **{k: v for k, v in LT_1001.items() if k != "registration_date"},
        registration_date=date(2026, 3, 1),
    )
    db.session.add(item)
    db.session.commit()
    return item


def cleaned(data, **changes):
    form, errors = service.clean_form(dict(data, **changes))
    assert errors == {}
    return form


# ---------------------------------------------------------------------------
# Normalization and similarity building blocks
# ---------------------------------------------------------------------------

def test_simplify_ignores_case_spaces_and_punctuation():
    assert detection.simplify("  Latitude-5440 ") == detection.simplify("LATITUDE 5440") == "latitude5440"


def test_manufacturer_company_suffixes_are_ignored():
    assert detection.simplify_manufacturer("Dell Inc.") == detection.simplify_manufacturer("DELL")


def test_clean_form_normalizes_spaces_and_identifiers():
    form, errors = service.clean_form(
        dict(LT_1001, asset_id="  lt-1001 ", equipment_name="  Laptop   Computer ")
    )
    assert errors == {}
    assert form["asset_id"] == "LT-1001"
    assert form["equipment_name"] == "Laptop Computer"


@pytest.mark.parametrize(
    "changes",
    [
        {},                                                      # identical
        {"manufacturer": "DELL INC.", "model": "latitude-5440"},  # formatting only
        {"model": "Lattitude 5440"},                             # typo in the model name
        {"equipment_name": "Notebook"},                          # different name, same model
    ],
)
def test_similar_equipment_is_detected(lt_1001, changes):
    assert detection.is_similar(cleaned(LT_1002, **changes), lt_1001) is not None


@pytest.mark.parametrize(
    "changes",
    [
        {"model": "Latitude 5450"},           # different model number
        {"manufacturer": "Nimbus Computing"},  # different manufacturer
        {"model": "Precision 3580"},          # different model line
    ],
)
def test_different_equipment_is_not_similar(lt_1001, changes):
    assert detection.is_similar(cleaned(LT_1002, **changes), lt_1001) is None


# ---------------------------------------------------------------------------
# classify(): one test per category
# ---------------------------------------------------------------------------

def test_classify_unique_when_database_is_empty(ctx):
    result = detection.classify(cleaned(LT_1001), {})
    assert result.category == detection.UNIQUE
    assert result.matches == []


def test_classify_duplicate_when_both_identifiers_match_same_record(lt_1001):
    result = detection.classify(cleaned(LT_1001, asset_id="lt-1001 ", serial_number=" sn001"), {})
    assert result.category == detection.DUPLICATE
    assert result.matched_asset_ids == "LT-1001"


def test_classify_conflict_when_asset_id_is_reused(lt_1001):
    result = detection.classify(cleaned(LT_1001, serial_number="SN999"), {})
    assert result.category == detection.CONFLICT
    assert "Asset ID LT-1001 already belongs to LT-1001" in result.message


def test_classify_conflict_when_serial_is_reused(lt_1001):
    result = detection.classify(cleaned(LT_1001, asset_id="LT-9999"), {})
    assert result.category == detection.CONFLICT
    assert "Serial number SN001 is already registered under LT-1001" in result.message


def test_classify_conflict_when_identifiers_belong_to_two_records(lt_1001):
    other = Equipment(
        asset_id="LT-2000", equipment_name="Monitor", manufacturer="Clearview", model="CV-27",
        serial_number="SN777", department="Sales", registration_date=date(2026, 1, 1),
    )
    db.session.add(other)
    db.session.commit()

    result = detection.classify(cleaned(LT_1001, serial_number="SN777"), {})
    assert result.category == detection.CONFLICT
    assert sorted(m.equipment.asset_id for m in result.matches) == ["LT-1001", "LT-2000"]


def test_classify_invalid_data(ctx):
    form, errors = service.clean_form(dict(LT_1001, serial_number="SN 001", model=""))
    result = detection.classify(form, errors)
    assert result.category == detection.INVALID
    assert set(result.errors) == {"serial_number", "model"}


def test_classify_possible_duplicate_for_same_model(lt_1001):
    result = detection.classify(cleaned(LT_1002), {})
    assert result.category == detection.POSSIBLE_DUPLICATE
    assert result.matched_ids == [lt_1001.id]
    assert result.matches[0].score == pytest.approx(1.0)


def test_review_confirmation_makes_it_unique(lt_1001):
    result = detection.classify(cleaned(LT_1002), {}, reviewed_ids=[lt_1001.id])
    assert result.category == detection.UNIQUE
    assert result.matched_asset_ids == "LT-1001"


def test_new_similar_record_requires_a_new_review(lt_1001):
    newer = Equipment(
        asset_id="LT-1003", equipment_name="Laptop", manufacturer="Dell", model="Latitude 5440",
        serial_number="SN003", department="Sales", registration_date=date(2026, 3, 2),
    )
    db.session.add(newer)
    db.session.commit()

    # The user only reviewed LT-1001, but LT-1003 is similar too.
    result = detection.classify(cleaned(LT_1002), {}, reviewed_ids=[lt_1001.id])
    assert result.category == detection.POSSIBLE_DUPLICATE
    assert {m.equipment.asset_id for m in result.matches} == {"LT-1001", "LT-1003"}


def test_review_can_never_override_identifier_rules(lt_1001):
    """Even a confirmed review is blocked if the serial number is taken."""
    result = detection.classify(
        cleaned(LT_1002, serial_number="SN001"), {}, reviewed_ids=[lt_1001.id]
    )
    assert result.category == detection.CONFLICT


# ---------------------------------------------------------------------------
# The full example from the brief, through the web form
# ---------------------------------------------------------------------------

def test_example_end_to_end(client, ctx):
    # 1. LT-1001 is unique and registered.
    response = register(client, LT_1001, follow_redirects=True)
    assert "Unique data: LT-1001 registered." in html_of(response)

    # 2. The same equipment again is blocked as a duplicate.
    response = register(client, LT_1001)
    assert response.status_code == 409
    assert "Duplicate data:" in html_of(response)
    assert "already registered as LT-1001" in html_of(response)

    # 3. Another Dell Latitude 5440 needs verification and is NOT saved yet.
    token = new_token()
    response = register(client, LT_1002, token=token)
    html = html_of(response)
    assert response.status_code == 200
    assert "Possible false positive:" in html
    assert "Please review before saving" in html
    assert "Confirm and register" in html
    assert Equipment.query.count() == 1
    reviewed = re.search(r'name="reviewed_ids" value="([^"]*)"', html).group(1)

    # 4. After confirmation it is saved.
    response = register(
        client, LT_1002, token=token, action="confirm",
        reviewed_ids=reviewed, confirm_different="yes", follow_redirects=True,
    )
    assert "Verified unique: LT-1002 registered." in html_of(response)
    assert Equipment.query.count() == 2
    assert db.session.execute(
        db.select(Equipment.status).filter_by(asset_id="LT-1002")
    ).scalar() == Equipment.STATUS_VERIFIED

    assert audit_events() == [AuditLog.DUPLICATE_BLOCKED, AuditLog.REVIEW_CONFIRMED]


def test_confirm_without_ticking_the_box_is_not_saved(client, lt_1001):
    response = register(client, LT_1002, action="confirm", reviewed_ids=str(lt_1001.id))
    assert response.status_code == 200
    assert "Tick the confirmation box" in html_of(response)
    assert Equipment.query.count() == 1


def test_reviewer_can_reject_a_possible_duplicate(client, lt_1001):
    response = register(
        client, LT_1002, action="reject", reviewed_ids=str(lt_1001.id), follow_redirects=True
    )
    assert "was not registered because you marked it as the same equipment" in html_of(response)
    assert Equipment.query.count() == 1

    entry = AuditLog.query.one()
    assert entry.event == AuditLog.REVIEW_REJECTED
    assert entry.matched_asset_ids == "LT-1001"


def test_different_model_is_registered_without_review(client, lt_1001):
    response = register(client, dict(LT_1002, model="Latitude 5450"), follow_redirects=True)
    assert "Unique data: LT-1002 registered." in html_of(response)


def test_conflict_shows_matching_record_and_is_logged(client, lt_1001):
    response = register(client, dict(LT_1002, serial_number="sn001"))
    html = html_of(response)
    assert response.status_code == 409
    assert "Conflicting data:" in html
    assert "Same serial number, different Asset ID" in html
    assert audit_events() == [AuditLog.CONFLICT_BLOCKED]


def test_invalid_data_is_not_logged(client, ctx):
    response = register(client, dict(LT_1001, asset_id="LT 1001"))
    assert response.status_code == 400
    assert "Invalid data:" in html_of(response)
    assert AuditLog.query.count() == 0


# ---------------------------------------------------------------------------
# Repeated and simultaneous submissions
# ---------------------------------------------------------------------------

def test_same_form_submitted_twice_saves_once(client, ctx):
    token = new_token()
    register(client, LT_1001, token=token)
    response = register(client, LT_1001, token=token, follow_redirects=True)

    assert "already submitted, so it was not processed again" in html_of(response)
    assert Equipment.query.count() == 1
    assert SubmissionToken.query.count() == 1
    assert audit_events() == [AuditLog.RESUBMISSION_IGNORED]


def test_simultaneous_submissions_are_caught_by_the_database(client, ctx, monkeypatch):
    """Both requests pass every check before either one commits.

    The UNIQUE constraint on the token rejects the second request, which is
    then reported as a repeated submission (not as a new duplicate).
    """
    token = new_token()
    register(client, LT_1001, token=token)

    real_token_check = service.token_already_used
    calls = []

    def first_check_misses(value):
        calls.append(value)
        return False if len(calls) == 1 else real_token_check(value)

    monkeypatch.setattr(service, "token_already_used", first_check_misses)
    monkeypatch.setattr(detection, "check_identifiers", lambda *a, **k: None)
    monkeypatch.setattr(detection, "find_similar", lambda *a, **k: [])

    response = register(client, LT_1001, token=token, follow_redirects=True)
    assert "already submitted" in html_of(response)
    assert Equipment.query.count() == 1


def test_missing_submission_token_is_rejected(client, ctx):
    response = client.post("/equipment/new", data=LT_1001, follow_redirects=True)
    assert "This form has expired" in html_of(response)
    assert Equipment.query.count() == 0


def test_register_page_issues_a_fresh_token(client):
    first = re.search(r'name="submission_token" value="([^"]+)"', html_of(client.get("/equipment/new")))
    second = re.search(r'name="submission_token" value="([^"]+)"', html_of(client.get("/equipment/new")))
    assert first and second and first.group(1) != second.group(1)


# ---------------------------------------------------------------------------
# Edits use the same identifier rules
# ---------------------------------------------------------------------------

def test_edit_cannot_create_a_conflict(client, lt_1001):
    other = Equipment(
        asset_id="LT-2000", equipment_name="Laptop", manufacturer="Dell", model="Latitude 5440",
        serial_number="SN002", department="Sales", registration_date=date(2026, 1, 1),
    )
    db.session.add(other)
    db.session.commit()

    form = dict(LT_1001, asset_id="LT-2000", serial_number="SN002", status="verified")
    response = client.post(f"/equipment/{lt_1001.id}/edit", data=form)
    assert response.status_code == 409
    assert "Conflicting data:" in html_of(response) or "Duplicate data:" in html_of(response)
    assert AuditLog.query.one().action == "edit"


# ---------------------------------------------------------------------------
# Dashboard statistics and audit log page
# ---------------------------------------------------------------------------

def test_dashboard_counts_come_from_the_audit_log(client, lt_1001):
    register(client, LT_1001)                                   # duplicate -> prevented
    register(client, dict(LT_1002, serial_number="SN001"))      # conflict  -> prevented
    register(client, LT_1002, action="reject", reviewed_ids=str(lt_1001.id))  # rejected -> prevented
    register(client, LT_1002, action="confirm", reviewed_ids=str(lt_1001.id),
             confirm_different="yes")                           # confirmed -> saved
    token = new_token()
    register(client, dict(LT_1002, asset_id="LT-1005", serial_number="SN005", model="Latitude 7440"), token=token)
    register(client, dict(LT_1002, asset_id="LT-1005", serial_number="SN005", model="Latitude 7440"), token=token)  # ignored

    html = html_of(client.get("/"))
    assert stat(html, "total_assets") == 3
    assert stat(html, "duplicates_prevented") == 3   # resubmissions are not counted
    assert stat(html, "verified_assets") == 3
    assert 'data-activity="review_confirmed">1<' in html
    assert 'data-activity="resubmission_ignored">1<' in html


def test_audit_log_page_lists_and_filters_entries(client, lt_1001):
    register(client, LT_1001)
    register(client, dict(LT_1002, serial_number="SN001"))

    html = html_of(client.get("/audit-log/"))
    assert "Duplicate blocked" in html and "Conflict blocked" in html

    html = html_of(client.get("/audit-log/?event=conflict_blocked"))
    assert "SN001" in html
    assert html.count('class="event-badge event-duplicate_blocked"') == 1  # only the filter tile


# ---------------------------------------------------------------------------
# Consistent capitalization of stored values
# ---------------------------------------------------------------------------

def test_existing_spelling_is_reused(client, lt_1001):
    register(
        client,
        dict(LT_1002, manufacturer="dell", model="LATITUDE  5440", department="finance"),
        action="confirm", reviewed_ids=str(lt_1001.id), confirm_different="yes",
    )
    saved = Equipment.query.filter_by(asset_id="LT-1002").one()
    assert (saved.manufacturer, saved.model, saved.department) == ("Dell", "Latitude 5440", "Finance")


# ---------------------------------------------------------------------------
# Regression tests for bugs found in the final review
# ---------------------------------------------------------------------------

def test_repeated_reject_is_counted_once(client, lt_1001):
    token = new_token()
    register(client, LT_1002, token=token, action="reject")
    response = register(client, LT_1002, token=token, action="reject", follow_redirects=True)

    assert "already submitted, so it was not recorded again" in html_of(response)
    assert audit_events() == [AuditLog.REVIEW_REJECTED, AuditLog.RESUBMISSION_IGNORED]
    assert stat(html_of(client.get("/")), "duplicates_prevented") == 1


def test_reject_without_a_possible_duplicate_is_not_counted(client, ctx):
    """A hand-made "reject" request for a unique record must not inflate stats."""
    response = register(client, LT_1001, action="reject")
    assert response.status_code == 200
    assert "Nothing to reject" in html_of(response)
    assert AuditLog.query.count() == 0
    assert Equipment.query.count() == 0


def test_reject_reports_the_real_category_for_a_duplicate(client, lt_1001):
    response = register(client, LT_1001, action="reject")
    assert response.status_code == 409
    assert "Duplicate data:" in html_of(response)
    assert audit_events() == [AuditLog.DUPLICATE_BLOCKED]


def test_rejected_entry_lists_the_matched_record(client, lt_1001):
    register(client, LT_1002, action="reject")
    entry = AuditLog.query.one()
    assert entry.event == AuditLog.REVIEW_REJECTED
    assert entry.matched_asset_ids == "LT-1001"


def test_edit_can_correct_its_own_capitalization(client, ctx):
    item = Equipment(
        asset_id="LT-3000", equipment_name="laptop", manufacturer="dell", model="latitude 5440",
        serial_number="SN3000", department="finance", registration_date=date(2026, 1, 1),
    )
    db.session.add(item)
    db.session.commit()

    form = dict(LT_1001, asset_id="LT-3000", serial_number="SN3000", status="verified")
    response = client.post(f"/equipment/{item.id}/edit", data=form)
    assert response.status_code == 302

    db.session.expire_all()
    saved = db.session.get(Equipment, item.id)
    assert (saved.manufacturer, saved.model, saved.department) == ("Dell", "Latitude 5440", "Finance")


def test_find_similar_returns_full_records_best_first(lt_1001):
    other = Equipment(
        asset_id="LT-1004", equipment_name="Notebook", manufacturer="Dell", model="Latitude 5440",
        serial_number="SN004", department="Sales", registration_date=date(2026, 1, 1),
    )
    db.session.add(other)
    db.session.commit()

    matches = detection.find_similar(cleaned(LT_1002))
    assert [m.equipment.asset_id for m in matches] == ["LT-1001", "LT-1004"]
    assert matches[0].score > matches[1].score
    assert matches[0].equipment.serial_number == "SN001"
