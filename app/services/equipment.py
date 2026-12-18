"""Equipment business logic: validation, duplicate checks, saving and queries.

Routes stay short because the rules live here, and the rules can be tested
without going through HTTP.

Every write follows the same transaction pattern:
    add/change/delete -> commit -> on error: rollback, log, return a message
so a failed request never leaves half-saved data behind.
"""

import logging
import re
from datetime import date

from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from ..extensions import db
from ..models import DuplicateAttempt, Equipment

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
# Duplicate checks
# ---------------------------------------------------------------------------

def find_duplicates(asset_id, serial_number, exclude_id=None):
    """Return messages about *other* equipment that uses the same identifiers.

    exclude_id skips the record being edited, so saving an item without
    changing its IDs is not reported as a duplicate of itself.
    """
    def taken(column, value):
        query = Equipment.query.filter(column == value)
        if exclude_id is not None:
            query = query.filter(Equipment.id != exclude_id)
        return db.session.query(query.exists()).scalar()

    problems = []
    if taken(Equipment.asset_id, asset_id):
        problems.append(f"Asset ID {asset_id} is already registered.")
    if taken(Equipment.serial_number, serial_number):
        problems.append(f"Serial number {serial_number} is already registered.")
    return problems


def record_duplicate_attempt(asset_id, serial_number, reason):
    """Log a blocked duplicate. Logging failures never hide the original error."""
    db.session.add(
        DuplicateAttempt(
            asset_id=asset_id[:50], serial_number=serial_number[:100], reason=reason[:255]
        )
    )
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        log.exception("Could not record duplicate attempt")


def _block_duplicate(data, problems):
    record_duplicate_attempt(data["asset_id"], data["serial_number"], " ".join(problems))
    return problems


# ---------------------------------------------------------------------------
# Create, update, delete (each one is a single transaction)
# ---------------------------------------------------------------------------

def _commit(data):
    """Commit the current transaction. Returns a list of problems (empty = OK)."""
    try:
        db.session.commit()
        return []
    except IntegrityError:
        # The UNIQUE constraint caught a duplicate that slipped past the
        # check above, e.g. two users saving the same item at once.
        db.session.rollback()
        return _block_duplicate(
            data, ["This Asset ID or serial number was just registered by another user."]
        )
    except SQLAlchemyError:
        db.session.rollback()
        log.exception("Database error while saving equipment")
        return [DATABASE_ERROR]


def register_equipment(data):
    """Save new, validated equipment unless it is a duplicate.

    Returns (equipment, problems). On success problems is empty.
    """
    problems = find_duplicates(data["asset_id"], data["serial_number"])
    if problems:
        return None, _block_duplicate(data, problems)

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
    db.session.add(item)
    problems = _commit(data)
    return (None if problems else item), problems


def update_equipment(item, data):
    """Apply validated changes to existing equipment. Returns a list of problems."""
    problems = find_duplicates(data["asset_id"], data["serial_number"], exclude_id=item.id)
    if problems:
        return _block_duplicate(data, problems)

    item.asset_id = data["asset_id"]
    item.equipment_name = data["equipment_name"]
    item.manufacturer = data["manufacturer"]
    item.model = data["model"]
    item.serial_number = data["serial_number"]
    item.department = data["department"]
    item.registration_date = date.fromisoformat(data["registration_date"])
    item.status = data["status"]
    return _commit(data)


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
        "duplicates_prevented": DuplicateAttempt.query.count(),
        "verified_assets": Equipment.query.filter_by(status=Equipment.STATUS_VERIFIED).count(),
        "pending_assets": Equipment.query.filter_by(status=Equipment.STATUS_PENDING).count(),
    }


def department_breakdown():
    """[(department, count), ...] largest first, for the dashboard."""
    count = func.count(Equipment.id)
    return (
        db.session.query(Equipment.department, count)
        .group_by(Equipment.department)
        .order_by(count.desc(), Equipment.department)
        .all()
    )
