"""Application factory for the IT Asset Management System."""

import logging
import os

from flask import Flask, jsonify, render_template
from werkzeug.middleware.proxy_fix import ProxyFix

from .config import get_config
from .extensions import db

log = logging.getLogger(__name__)


def create_app(config_class=None):
    """Create and configure the Flask application.

    Without an argument the configuration is chosen from the environment:
    production on Render (APP_ENV=production or RENDER=true), otherwise
    development.
    """
    config_class = config_class or get_config()
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_class)
    config_class.load_environment(app.config)

    # Local development without DATABASE_URL: SQLite file in instance/.
    if not app.config.get("SQLALCHEMY_DATABASE_URI"):
        os.makedirs(app.instance_path, exist_ok=True)
        db_path = os.path.join(app.instance_path, "assets.db")
        app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{db_path}"

    config_class.validate(app.config)  # production refuses unsafe settings
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = engine_options(
        app.config["SQLALCHEMY_DATABASE_URI"]
    )

    if config_class.ENV_NAME == "production":
        # Render's proxy terminates HTTPS. Trust its X-Forwarded-* headers
        # (one proxy hop) so Flask knows the original request was HTTPS.
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    db.init_app(app)

    from .auth import register_auth
    from .commands import register_commands
    from .routes.audit import audit_bp
    from .routes.dashboard import dashboard_bp
    from .routes.equipment import equipment_bp
    from .security import register_security

    register_security(app)  # CSRF check runs before the login check
    register_auth(app)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(equipment_bp)
    app.register_blueprint(audit_bp)
    register_commands(app)
    _register_health_check(app)
    _register_error_pages(app)

    if app.config.get("AUTO_CREATE_TABLES"):
        from .database import init_database

        init_database(app)

    return app


def engine_options(uri):
    """Connection-pool settings for the chosen database."""
    options = {"pool_pre_ping": True}  # test a pooled connection before using it
    if uri.startswith("postgresql"):
        # Neon closes idle connections after a few minutes. Recycle them
        # before that, and turn off server-side prepared statements, which
        # do not work through connection poolers such as Neon's PgBouncer.
        options["pool_recycle"] = 280
        options["connect_args"] = {"prepare_threshold": None, "connect_timeout": 10}
    return options


def _register_health_check(app):
    from .database import database_is_healthy

    @app.route("/health")
    def health():
        """Used by Render to check the service. Public and without details."""
        if database_is_healthy():
            return jsonify(status="ok", database="ok"), 200
        return jsonify(status="error", database="unavailable"), 503


def _register_error_pages(app):
    """Show friendly pages for common HTTP errors."""
    from werkzeug.exceptions import HTTPException

    @app.errorhandler(HTTPException)
    def handle_http_error(error):
        page = render_template(
            "error.html", code=error.code, name=error.name, description=error.description
        )
        return page, error.code
