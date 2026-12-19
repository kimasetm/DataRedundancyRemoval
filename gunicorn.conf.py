"""Gunicorn settings for Render.

Start command:  gunicorn -c gunicorn.conf.py wsgi:app
"""

import os

# Render tells the app which port to listen on through $PORT.
bind = f"0.0.0.0:{os.environ.get('PORT', '10000')}"

# Two workers fit comfortably in the 512 MB of Render's free instance.
workers = int(os.environ.get("WEB_CONCURRENCY", "2"))
threads = int(os.environ.get("GUNICORN_THREADS", "2"))
timeout = 60            # seconds before a stuck request's worker is restarted
graceful_timeout = 30
keepalive = 5

# Render's load balancer is the only client; trust its X-Forwarded-* headers.
forwarded_allow_ips = "*"

# Log to stdout/stderr so the logs appear in the Render dashboard.
accesslog = "-"
errorlog = "-"
loglevel = os.environ.get("LOG_LEVEL", "info")


def on_starting(server):
    """Runs once in the master process before any worker starts.

    Creates missing tables (never drops anything) and the first
    administrator, so workers never race to create tables at the same time.
    If the database is unreachable or misconfigured, Gunicorn stops here and
    the failed deploy is visible in Render instead of serving errors.
    """
    from app import create_app
    from app.database import describe_database, init_database

    app = create_app()
    summary = init_database(app)
    server.log.info(
        "Database ready: %s (%d tables)",
        describe_database(app.config["SQLALCHEMY_DATABASE_URI"]),
        len(summary["tables"]),
    )
