"""Database models.

The column types used here (Integer, String with a length, Date and
timezone-aware DateTime) work the same on SQLite and PostgreSQL, so the
schema moves to Neon without changes.
"""

from datetime import datetime, timezone

from .extensions import db


def utc_now():
    return datetime.now(timezone.utc)


class Equipment(db.Model):
    """One piece of registered IT equipment.

    Asset ID and serial number are stored normalized (trimmed, uppercase)
    and are UNIQUE in the database. That makes the database the final guard
    against duplicates, even if two requests arrive at the same moment.
    """

    __tablename__ = "equipment"

    STATUS_VERIFIED = "verified"
    STATUS_PENDING = "pending"
    STATUSES = {
        STATUS_VERIFIED: "Verified",
        STATUS_PENDING: "Needs review",
    }

    id = db.Column(db.Integer, primary_key=True)
    asset_id = db.Column(db.String(50), nullable=False, unique=True)
    equipment_name = db.Column(db.String(120), nullable=False)
    manufacturer = db.Column(db.String(80), nullable=False)
    model = db.Column(db.String(80), nullable=False)
    serial_number = db.Column(db.String(100), nullable=False, unique=True)
    department = db.Column(db.String(80), nullable=False, index=True)
    registration_date = db.Column(db.Date, nullable=False)

    # "verified": passed the uniqueness checks.
    # "pending": an administrator flagged it for manual review.
    status = db.Column(db.String(20), nullable=False, default=STATUS_VERIFIED, index=True)

    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    __table_args__ = (
        db.CheckConstraint(
            status.in_(list(STATUSES)), name="status_allowed_values"
        ),
    )

    @property
    def status_label(self):
        return self.STATUSES.get(self.status, self.status)

    def __repr__(self):
        return f"<Equipment {self.asset_id}>"


class DuplicateAttempt(db.Model):
    """Log of registrations or edits that were blocked as duplicates.

    The dashboard counts these rows to show "duplicate attempts prevented".
    """

    __tablename__ = "duplicate_attempts"

    id = db.Column(db.Integer, primary_key=True)
    asset_id = db.Column(db.String(50), nullable=False)
    serial_number = db.Column(db.String(100), nullable=False)
    reason = db.Column(db.String(255), nullable=False)
    attempted_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now)
