"""Asset business logic: validation, duplicate checks and dashboard stats.

Route functions stay short because the rules live here, and the rules can be
tested without going through HTTP.
"""

from datetime import date

from sqlalchemy.exc import IntegrityError

from ..extensions import db
from ..models import Asset, DuplicateAttempt

# Form field name -> (label shown to the user, maximum length)
FIELDS = {
    "asset_id": ("Asset ID", 50),
    "equipment_name": ("Equipment name", 120),
    "manufacturer": ("Manufacturer", 80),
    "model": ("Model", 80),
    "serial_number": ("Serial number", 100),
    "department": ("Department", 80),
}


def normalize_identifier(value):
    """Make IDs comparable: trim spaces and uppercase.

    "  sn-123 " and "SN-123" become the same value.
    """
    return value.strip().upper()


def clean_form(form):
    """Read and validate the registration form.

    Returns (data, errors). data holds cleaned values; errors maps a field
    name to a message for the user.
    """
    data, errors = {}, {}

    for name, (label, max_len) in FIELDS.items():
        value = " ".join(form.get(name, "").split())  # trim and collapse spaces
        if not value:
            errors[name] = f"{label} is required."
        elif len(value) > max_len:
            errors[name] = f"{label} must be {max_len} characters or fewer."
        data[name] = value

    data["asset_id"] = normalize_identifier(data["asset_id"])
    data["serial_number"] = normalize_identifier(data["serial_number"])

    raw_date = form.get("registration_date", "").strip()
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

    return data, errors


def find_duplicates(asset_id, serial_number):
    """Return a list of messages about existing assets with the same identifiers."""
    problems = []
    if Asset.query.filter_by(asset_id=asset_id).first():
        problems.append(f"Asset ID {asset_id} is already registered.")
    if Asset.query.filter_by(serial_number=serial_number).first():
        problems.append(f"Serial number {serial_number} is already registered.")
    return problems


def record_duplicate_attempt(asset_id, serial_number, reason):
    db.session.add(
        DuplicateAttempt(asset_id=asset_id, serial_number=serial_number, reason=reason[:200])
    )
    db.session.commit()


def register_asset(data):
    """Save a validated asset unless it is a duplicate.

    Returns (asset, problems). On success problems is empty; otherwise asset
    is None and the blocked attempt is logged.
    """
    problems = find_duplicates(data["asset_id"], data["serial_number"])
    if problems:
        record_duplicate_attempt(data["asset_id"], data["serial_number"], " ".join(problems))
        return None, problems

    asset = Asset(
        asset_id=data["asset_id"],
        equipment_name=data["equipment_name"],
        manufacturer=data["manufacturer"],
        model=data["model"],
        serial_number=data["serial_number"],
        department=data["department"],
        registration_date=date.fromisoformat(data["registration_date"]),
        status=Asset.STATUS_VERIFIED,
    )
    db.session.add(asset)
    try:
        db.session.commit()
    except IntegrityError:
        # Another request saved the same identifiers a moment earlier.
        db.session.rollback()
        reason = "This asset was registered by another user at the same time."
        record_duplicate_attempt(data["asset_id"], data["serial_number"], reason)
        return None, [reason]
    return asset, []


def dashboard_stats():
    """Real counts from the database. All zero until data exists."""
    return {
        "total_assets": Asset.query.count(),
        "duplicates_prevented": DuplicateAttempt.query.count(),
        "verified_assets": Asset.query.filter_by(status=Asset.STATUS_VERIFIED).count(),
        "pending_assets": Asset.query.filter_by(status=Asset.STATUS_PENDING).count(),
    }
