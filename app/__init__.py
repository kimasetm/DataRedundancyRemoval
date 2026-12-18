"""Application factory for the IT Asset Management System."""

import os
import secrets

from flask import Flask, abort, render_template, request, session

from .config import Config
from .extensions import db


def create_app(config_class=Config):
    """Create and configure the Flask application."""
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_class)

    # Local development: store the SQLite database in the instance/ folder.
    if not app.config.get("SQLALCHEMY_DATABASE_URI"):
        os.makedirs(app.instance_path, exist_ok=True)
        db_path = os.path.join(app.instance_path, "assets.db")
        app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{db_path}"

    db.init_app(app)
    _register_csrf_protection(app)

    from .commands import register_commands
    from .routes.audit import audit_bp
    from .routes.dashboard import dashboard_bp
    from .routes.equipment import equipment_bp

    app.register_blueprint(dashboard_bp)
    app.register_blueprint(equipment_bp)
    app.register_blueprint(audit_bp)
    register_commands(app)
    _register_error_pages(app)

    # Create any missing tables. This never drops or changes existing tables.
    with app.app_context():
        from . import models  # noqa: F401  (registers the tables)

        db.create_all()

    return app


def _register_error_pages(app):
    """Show friendly pages for common HTTP errors."""
    from werkzeug.exceptions import HTTPException

    @app.errorhandler(HTTPException)
    def handle_http_error(error):
        page = render_template(
            "error.html", code=error.code, name=error.name, description=error.description
        )
        return page, error.code


def _register_csrf_protection(app):
    """Minimal CSRF protection.

    Each session gets a random token. Forms send it back in a hidden field,
    and every POST request without the matching token is rejected.
    """

    def csrf_token():
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_hex(16)
        return session["csrf_token"]

    app.jinja_env.globals["csrf_token"] = csrf_token

    @app.before_request
    def check_csrf_token():
        if not app.config.get("CSRF_ENABLED") or request.method != "POST":
            return
        sent = request.form.get("csrf_token", "")
        expected = session.get("csrf_token", "")
        if not expected or not secrets.compare_digest(sent, expected):
            abort(400, description="Your form session expired. Please try again.")
