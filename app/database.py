"""Safe database initialization and health checks.

init_database() is safe to run on every start:
- db.create_all() only creates tables that are missing. It never drops a
  table or deletes data, so existing records survive restarts and deploys.
- The first administrator is created from ADMIN_USERNAME / ADMIN_PASSWORD
  only when no administrator exists yet. Existing accounts are never
  changed.

If an existing table is missing a column that the code expects (the code
is newer than the database), startup stops with a clear message instead of
failing later on random pages. Existing tables are never altered
automatically, because that could lose data.

In production it runs once in the Gunicorn master process (gunicorn.conf.py)
before the workers start, so two workers never create tables at once.
"""

import logging
import os

from sqlalchemy import inspect, text

from .extensions import db

log = logging.getLogger(__name__)


def init_database(app):
    """Create missing tables and the first administrator. Returns a summary."""
    from . import models  # noqa: F401  (registers every table)
    from .auth import create_admin

    with app.app_context():
        db.create_all()
        problems = schema_problems()
        if problems:
            raise RuntimeError(
                "The database schema is older than the application code: "
                + "; ".join(problems)
                + ". Existing tables are never changed automatically. Back up the data, "
                "then add the missing columns (or recreate an empty table)."
            )
        summary = {"tables": sorted(db.metadata.tables), "admin_created": False}

        if models.AdminUser.query.count() == 0:
            username = os.environ.get("ADMIN_USERNAME", "").strip()
            password = os.environ.get("ADMIN_PASSWORD", "")
            if username and password:
                create_admin(username, password)  # raises ValueError if too weak
                summary["admin_created"] = True
                log.warning("Created the first administrator '%s'.", username.lower())
            else:
                log.warning(
                    "No administrator exists. Set ADMIN_USERNAME and ADMIN_PASSWORD, "
                    "or run: flask --app run create-admin"
                )
        return summary


def schema_problems():
    """List tables whose database version lacks columns the models define."""
    inspector = inspect(db.engine)
    existing_tables = set(inspector.get_table_names())
    problems = []
    for table in db.metadata.sorted_tables:
        if table.name not in existing_tables:
            continue
        existing_columns = {column["name"] for column in inspector.get_columns(table.name)}
        missing = [column.name for column in table.columns if column.name not in existing_columns]
        if missing:
            problems.append(f"table '{table.name}' is missing {', '.join(missing)}")
    return problems


def database_is_healthy():
    """True if the database answers a trivial query."""
    try:
        db.session.execute(text("SELECT 1"))
        return True
    except Exception:  # noqa: BLE001  (any failure means "not healthy")
        db.session.rollback()
        log.exception("Database health check failed")
        return False


def describe_database(uri):
    """A safe description of the database for logs: no user name or password."""
    if uri.startswith("sqlite"):
        return "SQLite (local file)"
    host = uri.split("@", 1)[-1].split("/", 1)[0].split("?", 1)[0]
    return f"PostgreSQL at {host}"
