"""Equipment business logic: validation, saving, audit logging and queries.

The duplicate-detection algorithm itself lives in detection.py.

Routes stay short because the rules live here, and the rules can be tested
without going through HTTP.

Every write follows the same transaction pattern:
    add/change/delete -> commit -> on error: rollback, log, return a message
so a failed request never leaves half-saved data behind.
"""

import logging
import re
import secrets
from dataclasses import dataclass
from datetime import date

from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from ..extensions import db
from ..models import AuditLog, Equipment, SubmissionToken
from . import detection

log = logging.getLogger(__name__)

DATABASE_ERROR = "A database error occurred and nothing was saved. Please try again."

# Form field name -> (label shown to the user, maximum length)
FIELDS = {
    "asset_id": ("Asset ID", 50),
    "equipment_name": ("Equipment name", 120),
    "manufacturer": ("Manufacturer", 80),
    "model": ("Model", 80),
    "serial_number": ("Serial number", 100),
    "department": ("Department", 80),
}

# IDs: letters, digits and the separators - _ . /  (no spaces), e.g. IT-LAP-0001
IDENTIFIER_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9\-_./]*$")
EARLIEST_DATE = date(1990, 1, 1)


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

def normalize_identifier(value):
    """Make IDs comparable: trim spaces and uppercase.

    "  sn-123 " and "SN-123" become the same value.
    """
    return value.strip().upper()


def clean_form(form, include_status=False):
    """Read and validate the equipment form on the server.

    Never trust the browser: this runs even if JavaScript validation is
    bypassed. Returns (data, errors). data holds cleaned values; errors maps
    a field name to a message for the user.
    """
    data, errors = {}, {}

    for name, (label, max_len) in FIELDS.items():
        value = " ".join(str(form.get(name, "")).split())  # trim, collapse spaces
        if not value:
            errors[name] = f"{label} is required."
        elif len(value) > max_len:
            errors[name] = f"{label} must be {max_len} characters or fewer."
        data[name] = value

    for name in ("asset_id", "serial_number"):
        data[name] = normalize_identifier(data[name])
        if name not in errors and not IDENTIFIER_PATTERN.match(data[name]):
            errors[name] = (
                f"{FIELDS[name][0]} may only contain letters, numbers and - _ . / "
                "(no spaces)."
            )

    raw_date = str(form.get("registration_date", "")).strip()
    data["registration_date"] = raw_date
    if not raw_date:
        errors["registration_date"] = "Registration date is required."
    else:
        try:
            parsed = date.fromisoformat(raw_date)
        except ValueError:
            errors["registration_date"] = "Enter a valid date (YYYY-MM-DD)."
        else:
            if parsed > date.today():
                errors["registration_date"] = "Registration date cannot be in the future."
            elif parsed < EARLIEST_DATE:
                errors["registration_date"] = "Registration date must be 1990 or later."

    if include_status:
        data["status"] = str(form.get("status", ""))
        if data["status"] not in Equipment.STATUSES:
            errors["status"] = "Choose a valid status."

    return data, errors


# ---------------------------------------------------------------------------
# Consistent spelling
# ---------------------------------------------------------------------------

CANONICAL_FIELDS = ("equipment_name", "manufacturer", "model", "department")


def use_existing_spelling(data, exclude_id=None):
    """Reuse the spelling already stored for the same value.

    If "Dell" is already in the database, "dell" or "DELL" is saved as
    "Dell". This keeps one spelling per value, so filters and reports do
    not split "Sales" and "sales" into two groups. exclude_id skips the
    record being edited, so an edit can still correct its own spelling.
    """
    for name in CANONICAL_FIELDS:
        column = getattr(Equipment, name)
        query = db.session.query(column).filter(func.lower(column) == data[name].lower())
        if exclude_id is not None:
            query = query.filter(Equipment.id != exclude_id)
        existing = query.order_by(Equipment.id).first()
        if existing:
            data[name] = existing[0]
    return data


# ---------------------------------------------------------------------------
# Audit log
# ---------------------------------------------------------------------------

def audit_entry(event, action, data, classification=None, details=""):
    """Build (but do not save) an audit log row."""
    return AuditLog(
        event=event,
        action=action,
        asset_id=data.get("asset_id", "")[:50],
        serial_number=data.get("serial_number", "")[:100],
        equipment_name=data.get("equipment_name", "")[:120],
        manufacturer=data.get("manufacturer", "")[:80],
        model=data.get("model", "")[:80],
        matched_asset_ids=(classification.matched_asset_ids if classification else "")[:255],
        details=(details or (classification.message if classification else ""))[:500],
    )


def record_audit(event, action, data, classification=None, details=""):
    """Add a row to the audit log in its own transaction.

    Called after the main transaction was committed or rolled back, so a
    logging failure can never undo or hide the real result.
    """
    db.session.add(audit_entry(event, action, data, classification, details))
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        log.exception("Could not write audit log entry")


BLOCK_EVENTS = {
    detection.DUPLICATE: AuditLog.DUPLICATE_BLOCKED,
    detection.CONFLICT: AuditLog.CONFLICT_BLOCKED,
}


def _audit_block(classification, action, data):
    event = BLOCK_EVENTS.get(classification.category)
    if event:
        record_audit(event, action, data, classification)


# ---------------------------------------------------------------------------
# Repeated-submission protection
# ---------------------------------------------------------------------------

TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{16,64}$")


def new_submission_token():
    return secrets.token_urlsafe(24)


def is_valid_token(token):
    return bool(token) and bool(TOKEN_PATTERN.match(token))


def token_already_used(token):
    return db.session.query(
        SubmissionToken.query.filter_by(token=token).exists()
    ).scalar()


# ---------------------------------------------------------------------------
# Registration (runs the detection algorithm)
# ---------------------------------------------------------------------------

@dataclass
class RegistrationResult:
    classification: detection.Classification
    equipment: Equipment = None
    resubmitted: bool = False   # this form was already processed earlier
    database_error: bool = False

    @property
    def saved(self):
        return self.equipment is not None


def register_equipment(data, errors, token, reviewed_ids=(), confirmed=False):
    """Classify a new record and save it only if it is unique or verified.

    reviewed_ids + confirmed=True mean the user compared the similar records
    with ids in reviewed_ids and confirmed this is a different device.
    """
    if token_already_used(token):
        _resubmission(data, "The same registration form was submitted more than once.")
        return RegistrationResult(
            detection.Classification(detection.DUPLICATE, "This form was already submitted."),
            resubmitted=True,
        )

    result = detection.classify(data, errors, reviewed_ids if confirmed else ())
    if result.category != detection.UNIQUE:
        _audit_block(result, "register", data)
        return RegistrationResult(result)

    use_existing_spelling(data)
    item = Equipment(
        asset_id=data["asset_id"],
        equipment_name=data["equipment_name"],
        manufacturer=data["manufacturer"],
        model=data["model"],
        serial_number=data["serial_number"],
        department=data["department"],
        registration_date=date.fromisoformat(data["registration_date"]),
        status=Equipment.STATUS_VERIFIED,
    )
    # Equipment and token are saved in ONE transaction: both or neither.
    db.session.add(item)
    db.session.add(SubmissionToken(token=token, equipment_asset_id=item.asset_id))

    try:
        db.session.commit()
    except IntegrityError:
        # A UNIQUE constraint fired: another request saved the same token or
        # the same identifiers a moment ago. Never retry or override it.
        db.session.rollback()
        if token_already_used(token):
            _resubmission(data, "Two identical submissions arrived at the same time.")
            return RegistrationResult(
                detection.Classification(detection.DUPLICATE, "This form was already submitted."),
                resubmitted=True,
            )
        blocked = detection.check_identifiers(data["asset_id"], data["serial_number"])
        blocked = blocked or detection.Classification(
            detection.CONFLICT, "This Asset ID or serial number was just registered by another user."
        )
        _audit_block(blocked, "register", data)
        return RegistrationResult(blocked)
    except SQLAlchemyError:
        db.session.rollback()
        log.exception("Database error while registering equipment")
        return RegistrationResult(result, database_error=True)

    if result.matches:  # saved after the user reviewed similar equipment
        record_audit(AuditLog.REVIEW_CONFIRMED, "register", data, result)
    return RegistrationResult(result, equipment=item)


@dataclass
class RejectionResult:
    classification: detection.Classification
    rejected: bool = False      # logged as "rejected after review"
    resubmitted: bool = False   # this form was already processed earlier


def _resubmission(data, details):
    record_audit(AuditLog.RESUBMISSION_IGNORED, "register", data, details=details)


def reject_possible_duplicate(data, errors, token):
    """The reviewer decided the incoming record IS the same as a similar one.

    The server checks again that the record really is a possible duplicate
    (so a repeated or hand-made request cannot inflate the statistics), then
    logs the decision and uses up the form's one-time token in a single
    transaction. Nothing is added to the equipment table.
    """
    if token_already_used(token):
        _resubmission(data, "The same review decision was submitted more than once.")
        return RejectionResult(None, resubmitted=True)

    result = detection.classify(data, errors)
    if result.category != detection.POSSIBLE_DUPLICATE:
        # Nothing similar to reject (any more): report the real category.
        _audit_block(result, "register", data)
        return RejectionResult(result)

    rejected = detection.Classification(
        detection.DUPLICATE,
        "Marked as the same equipment by the reviewer. It was not registered.",
        result.matches,
    )
    db.session.add(audit_entry(AuditLog.REVIEW_REJECTED, "register", data, rejected))
    db.session.add(SubmissionToken(token=token, equipment_asset_id=data["asset_id"]))
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        _resubmission(data, "Two identical review decisions arrived at the same time.")
        return RejectionResult(None, resubmitted=True)
    except SQLAlchemyError:
        db.session.rollback()
        log.exception("Database error while recording a review decision")
        raise
    return RejectionResult(rejected, rejected=True)


# ---------------------------------------------------------------------------
# Update and delete (each one is a single transaction)
# ---------------------------------------------------------------------------

def update_equipment(item, data):
    """Apply validated changes. Returns (classification or None, database_error).

    Edits are checked for duplicate or conflicting identifiers against every
    *other* record, and are blocked the same way as registrations.
    """
    blocked = detection.check_identifiers(data["asset_id"], data["serial_number"], exclude_id=item.id)
    if blocked:
        _audit_block(blocked, "edit", data)
        return blocked, False

    use_existing_spelling(data, exclude_id=item.id)
    item.asset_id = data["asset_id"]
    item.equipment_name = data["equipment_name"]
    item.manufacturer = data["manufacturer"]
    item.model = data["model"]
    item.serial_number = data["serial_number"]
    item.department = data["department"]
    item.registration_date = date.fromisoformat(data["registration_date"])
    item.status = data["status"]
    try:
        db.session.commit()
        return None, False
    except IntegrityError:
        db.session.rollback()
        blocked = detection.check_identifiers(
            data["asset_id"], data["serial_number"], exclude_id=item.id
        ) or detection.Classification(
            detection.CONFLICT, "This Asset ID or serial number was just registered by another user."
        )
        _audit_block(blocked, "edit", data)
        return blocked, False
    except SQLAlchemyError:
        db.session.rollback()
        log.exception("Database error while updating equipment")
        return None, True


def delete_equipment(item):
    """Delete equipment. Returns True on success."""
    db.session.delete(item)
    try:
        db.session.commit()
        return True
    except SQLAlchemyError:
        db.session.rollback()
        log.exception("Database error while deleting equipment")
        return False


# ---------------------------------------------------------------------------
# Queries
# ---------------------------------------------------------------------------

SORT_OPTIONS = {
    "newest": ("Newest first", Equipment.created_at.desc()),
    "oldest": ("Oldest first", Equipment.created_at.asc()),
    "asset_id": ("Asset ID (A–Z)", Equipment.asset_id.asc()),
    "registration_date": ("Registration date", Equipment.registration_date.desc()),
}


def _escape_like(text):
    """Treat % and _ typed by the user as normal characters, not wildcards."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def search_equipment(text="", department="", status="", sort="newest"):
    """Search and filter equipment. All arguments are optional.

    text       matches Asset ID, name, manufacturer, model, serial or department
    department exact department name
    status     "verified" or "pending"
    """
    query = Equipment.query

    text = " ".join(text.split())
    if text:
        pattern = f"%{_escape_like(text)}%"
        query = query.filter(
            or_(
                *(
                    column.ilike(pattern, escape="\\")
                    for column in (
                        Equipment.asset_id,
                        Equipment.equipment_name,
                        Equipment.manufacturer,
                        Equipment.model,
                        Equipment.serial_number,
                        Equipment.department,
                    )
                )
            )
        )
    if department:
        query = query.filter(Equipment.department == department)
    if status in Equipment.STATUSES:
        query = query.filter(Equipment.status == status)

    order = SORT_OPTIONS.get(sort, SORT_OPTIONS["newest"])[1]
    return query.order_by(order, Equipment.id.desc()).all()


def list_departments():
    """Distinct departments currently in use, for the filter dropdown."""
    rows = db.session.query(Equipment.department).distinct().order_by(Equipment.department)
    return [department for (department,) in rows]


def recent_equipment(limit=5):
    return (
        Equipment.query.order_by(Equipment.created_at.desc(), Equipment.id.desc())
        .limit(limit)
        .all()
    )


def dashboard_stats():
    """Real counts from the database. All zero until data exists."""
    return {
        "total_assets": Equipment.query.count(),
        "duplicates_prevented": AuditLog.query.filter(
            AuditLog.event.in_(AuditLog.PREVENTED_EVENTS)
        ).count(),
        "verified_assets": Equipment.query.filter_by(status=Equipment.STATUS_VERIFIED).count(),
        "pending_assets": Equipment.query.filter_by(status=Equipment.STATUS_PENDING).count(),
    }


def detection_activity():
    """How many times each detection outcome happened: {event: count}."""
    counts = dict(
        db.session.query(AuditLog.event, func.count(AuditLog.id)).group_by(AuditLog.event).all()
    )
    return {event: counts.get(event, 0) for event in AuditLog.EVENTS}


def audit_entries(event="", limit=200):
    """Newest audit log entries first, optionally for one event type."""
    query = AuditLog.query
    if event in AuditLog.EVENTS:
        query = query.filter(AuditLog.event == event)
    return query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(limit).all()


def department_breakdown():
    """[(department, count), ...] largest first, for the dashboard."""
    count = func.count(Equipment.id)
    return (
        db.session.query(Equipment.department, count)
        .group_by(Equipment.department)
        .order_by(count.desc(), Equipment.department)
        .all()
    )
