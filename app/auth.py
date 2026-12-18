"""Administrator authentication: passwords, login, logout and sessions.

How it works:
- Passwords are stored as salted scrypt hashes (werkzeug.security).
- On login the old session is cleared and a new one is started, so a session
  ID planted before login can't be reused (session fixation).
- The session cookie is signed with SECRET_KEY, HttpOnly, SameSite=Lax,
  Secure in production, and expires after 8 hours without activity.
- Every page except /login, /health and static files requires a login.
- 5 wrong passwords lock the account for 15 minutes.
"""

import re
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from flask import (
    Blueprint, current_app, flash, g, redirect, render_template, request, session, url_for,
)
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.security import check_password_hash, generate_password_hash

from .extensions import db
from .models import AdminUser

auth_bp = Blueprint("auth", __name__)

GENERIC_LOGIN_ERROR = "Invalid username or password."
USERNAME_PATTERN = re.compile(r"^[a-z0-9._-]{3,50}$")

# Pages anyone may open without logging in.
PUBLIC_ENDPOINTS = {"auth.login", "health", "static"}

# Checked when a username does not exist, so a failed login takes the same
# time whether or not the username is real.
_DUMMY_HASH = generate_password_hash(secrets.token_urlsafe(16))


def utc_now():
    return datetime.now(timezone.utc)


def as_utc(value):
    """SQLite returns timezone-naive datetimes; treat them as UTC."""
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


# ---------------------------------------------------------------------------
# Account management (used by the CLI commands and the startup bootstrap)
# ---------------------------------------------------------------------------

def normalize_username(username):
    return (username or "").strip().lower()


def hash_password(password):
    return generate_password_hash(password, method=current_app.config["PASSWORD_HASH_METHOD"])


def password_problems(password, username=""):
    """Return a list of reasons the password is too weak (empty = OK)."""
    min_length = current_app.config["MIN_PASSWORD_LENGTH"]
    problems = []
    if len(password) < min_length:
        problems.append(f"Password must be at least {min_length} characters long.")
    if username and username.lower() in password.lower():
        problems.append("Password must not contain the username.")
    if len(set(password)) < 6:
        problems.append("Password is too repetitive.")
    return problems


def create_admin(username, password):
    """Create an administrator. Raises ValueError with a readable message."""
    username = normalize_username(username)
    if not USERNAME_PATTERN.match(username):
        raise ValueError(
            "Username must be 3-50 characters: lowercase letters, numbers, dots, "
            "dashes or underscores."
        )
    problems = password_problems(password, username)
    if problems:
        raise ValueError(" ".join(problems))
    if AdminUser.query.filter_by(username=username).first():
        raise ValueError(f"Administrator '{username}' already exists.")

    user = AdminUser(username=username, password_hash=hash_password(password))
    db.session.add(user)
    db.session.commit()
    return user


def set_password(user, password):
    """Change a password and sign out every existing session of that user."""
    problems = password_problems(password, user.username)
    if problems:
        raise ValueError(" ".join(problems))
    user.password_hash = hash_password(password)
    user.session_version += 1
    user.failed_logins = 0
    user.locked_until = None
    db.session.commit()


# ---------------------------------------------------------------------------
# Login checks
# ---------------------------------------------------------------------------

def authenticate(username, password):
    """Check a username and password. Returns (user, None) or (None, message)."""
    config = current_app.config
    user = AdminUser.query.filter_by(username=normalize_username(username)).first()

    if user is None or not user.is_active:
        check_password_hash(_DUMMY_HASH, password or "")  # same timing as a real check
        return None, GENERIC_LOGIN_ERROR

    now = utc_now()
    locked_until = as_utc(user.locked_until)
    if locked_until and locked_until > now:
        minutes = max(1, int((locked_until - now).total_seconds() // 60) + 1)
        return None, f"Too many failed attempts. Try again in {minutes} minute(s)."

    if check_password_hash(user.password_hash, password or ""):
        user.failed_logins = 0
        user.locked_until = None
        user.last_login_at = now
        db.session.commit()
        return user, None

    user.failed_logins += 1
    message = GENERIC_LOGIN_ERROR
    if user.failed_logins >= config["MAX_FAILED_LOGINS"]:
        user.failed_logins = 0
        user.locked_until = now + timedelta(minutes=config["LOCKOUT_MINUTES"])
        message = (
            f"Too many failed attempts. The account is locked for "
            f"{config['LOCKOUT_MINUTES']} minutes."
        )
    db.session.commit()
    return None, message


def login_user(user):
    """Start a fresh session for the user (prevents session fixation)."""
    session.clear()
    session.permanent = True  # expires after PERMANENT_SESSION_LIFETIME
    session["user_id"] = user.id
    session["session_version"] = user.session_version
    session["csrf_token"] = secrets.token_urlsafe(32)


def logout_user():
    session.clear()


def current_user():
    """The logged-in AdminUser, or None. Cached for the current request."""
    if "current_user" not in g:
        user = None
        user_id = session.get("user_id")
        if user_id is not None:
            candidate = db.session.get(AdminUser, user_id)
            if (
                candidate is not None
                and candidate.is_active
                and candidate.session_version == session.get("session_version")
            ):
                user = candidate
        g.current_user = user
    return g.current_user


def is_safe_next_url(target):
    """Only allow redirects to pages on this site (stops open redirects)."""
    if not target or not target.startswith("/") or target.startswith("//"):
        return False
    parts = urlsplit(target)
    return not parts.scheme and not parts.netloc and "\\" not in target


# ---------------------------------------------------------------------------
# Wiring into the app
# ---------------------------------------------------------------------------

def register_auth(app):
    app.register_blueprint(auth_bp)
    app.jinja_env.globals["current_user"] = current_user

    @app.before_request
    def require_login():
        if not app.config.get("LOGIN_REQUIRED"):
            return None
        if request.endpoint in PUBLIC_ENDPOINTS or request.endpoint is None:
            return None
        if current_user() is not None:
            return None
        if session.get("user_id"):
            session.clear()  # stale session (password changed or user disabled)
        flash("Please sign in to continue.", "info")
        next_url = request.full_path if request.method == "GET" else request.path
        return redirect(url_for("auth.login", next=next_url.rstrip("?")))


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user() is not None:
        return redirect(url_for("dashboard.index"))

    next_url = request.values.get("next", "")
    username = ""
    status = 200

    if request.method == "POST":
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        try:
            user, error = authenticate(username, password)
        except SQLAlchemyError:
            db.session.rollback()
            current_app.logger.exception("Database error during login")
            user, error = None, "Sign-in is temporarily unavailable. Please try again."

        if user is not None:
            login_user(user)
            flash(f"Welcome back, {user.username}.", "success")
            return redirect(next_url if is_safe_next_url(next_url) else url_for("dashboard.index"))

        flash(error, "error")
        status = 401

    page = render_template(
        "login.html", username=username,
        next_url=next_url if is_safe_next_url(next_url) else "",
    )
    return page, status


@auth_bp.route("/logout", methods=["POST"])
def logout():
    logout_user()
    flash("You have been signed out.", "success")
    return redirect(url_for("auth.login"))
