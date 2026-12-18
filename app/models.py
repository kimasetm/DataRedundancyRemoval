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


class AuditLog(db.Model):
    """Audit trail of the duplicate-detection decisions.

    Kept separate from the equipment table: rows are only ever added, never
    edited, so it shows what was blocked or approved and when.
    """

    __tablename__ = "audit_log"

    # Blocked: exact duplicate of an existing record (same Asset ID and serial).
    DUPLICATE_BLOCKED = "duplicate_blocked"
    # Blocked: Asset ID and serial number point to different existing records.
    CONFLICT_BLOCKED = "conflict_blocked"
    # Blocked: a reviewer said the "possible duplicate" really was the same item.
    REVIEW_REJECTED = "review_rejected"
    # Saved: a reviewer confirmed a "possible duplicate" is a different device.
    REVIEW_CONFIRMED = "review_confirmed"
    # Ignored: the same form was submitted twice (e.g. a double click).
    RESUBMISSION_IGNORED = "resubmission_ignored"

    EVENTS = {
        DUPLICATE_BLOCKED: "Duplicate blocked",
        CONFLICT_BLOCKED: "Conflict blocked",
        REVIEW_REJECTED: "Rejected after review",
        REVIEW_CONFIRMED: "Confirmed as different equipment",
        RESUBMISSION_IGNORED: "Repeated submission ignored",
    }

    # Events that count as "duplicate attempts prevented" on the dashboard.
    PREVENTED_EVENTS = (DUPLICATE_BLOCKED, CONFLICT_BLOCKED, REVIEW_REJECTED)

    id = db.Column(db.Integer, primary_key=True)
    event = db.Column(db.String(30), nullable=False, index=True)
    action = db.Column(db.String(20), nullable=False)  # "register" or "edit"
    asset_id = db.Column(db.String(50), nullable=False)
    serial_number = db.Column(db.String(100), nullable=False)
    equipment_name = db.Column(db.String(120), nullable=False, default="")
    manufacturer = db.Column(db.String(80), nullable=False, default="")
    model = db.Column(db.String(80), nullable=False, default="")
    # Asset IDs of the existing records this entry matched, e.g. "LT-1001, LT-1003".
    matched_asset_ids = db.Column(db.String(255), nullable=False, default="")
    details = db.Column(db.String(500), nullable=False, default="")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now, index=True)

    __table_args__ = (
        db.CheckConstraint(event.in_(list(EVENTS)), name="event_allowed_values"),
    )

    @property
    def event_label(self):
        return self.EVENTS.get(self.event, self.event)


class SubmissionToken(db.Model):
    """One row per successfully processed registration form.

    Every registration form carries a random one-time token. It is saved in
    the same transaction as the equipment, and the UNIQUE constraint means a
    second request with the same token (a double click, or two tabs) can
    never save the equipment twice. A "same equipment" review decision uses
    up the token the same way, so it is counted only once.
    """

    __tablename__ = "submission_tokens"

    id = db.Column(db.Integer, primary_key=True)
    token = db.Column(db.String(64), nullable=False, unique=True)
    equipment_asset_id = db.Column(db.String(50), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now)


class AdminUser(db.Model):
    """An administrator who can sign in and manage equipment.

    Only a salted password hash is stored (Werkzeug's scrypt), never the
    password itself. failed_logins and locked_until slow down password
    guessing.
    """

    __tablename__ = "admin_users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), nullable=False, unique=True)
    password_hash = db.Column(db.String(255), nullable=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    # Increased on every password change; older sessions stop working.
    session_version = db.Column(db.Integer, nullable=False, default=1)
    failed_logins = db.Column(db.Integer, nullable=False, default=0)
    locked_until = db.Column(db.DateTime(timezone=True), nullable=True)
    last_login_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now)

    def __repr__(self):
        return f"<AdminUser {self.username}>"
