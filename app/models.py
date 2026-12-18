"""Database models."""

from datetime import datetime, timezone

from .extensions import db


def utc_now():
    return datetime.now(timezone.utc)


class Asset(db.Model):
    """A piece of registered IT equipment.

    Asset ID and serial number are unique at the database level, so a
    duplicate is rejected even if the application check is skipped.
    """

    __tablename__ = "assets"

    STATUS_VERIFIED = "verified"
    STATUS_PENDING = "pending"

    id = db.Column(db.Integer, primary_key=True)
    asset_id = db.Column(db.String(50), unique=True, nullable=False)
    equipment_name = db.Column(db.String(120), nullable=False)
    manufacturer = db.Column(db.String(80), nullable=False)
    model = db.Column(db.String(80), nullable=False)
    serial_number = db.Column(db.String(100), unique=True, nullable=False)
    department = db.Column(db.String(80), nullable=False)
    registration_date = db.Column(db.Date, nullable=False)

    # "verified": passed the uniqueness checks at registration.
    # "pending": flagged for manual review (reserved for future duplicate rules).
    status = db.Column(db.String(20), nullable=False, default=STATUS_VERIFIED)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now)

    def __repr__(self):
        return f"<Asset {self.asset_id}>"


class DuplicateAttempt(db.Model):
    """Log of registrations that were blocked because they were duplicates.

    The dashboard counts these rows to show "duplicate attempts prevented".
    """

    __tablename__ = "duplicate_attempts"

    id = db.Column(db.Integer, primary_key=True)
    asset_id = db.Column(db.String(50), nullable=False)
    serial_number = db.Column(db.String(100), nullable=False)
    reason = db.Column(db.String(200), nullable=False)
    attempted_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now)
