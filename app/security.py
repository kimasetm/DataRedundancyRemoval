"""CSRF protection and HTTP security headers."""

import secrets

from flask import abort, request, session

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def csrf_token():
    """The CSRF token for this session (created on first use)."""
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)
    return session["csrf_token"]


def register_security(app):
    app.jinja_env.globals["csrf_token"] = csrf_token

    @app.before_request
    def check_csrf_token():
        """Reject state-changing requests that lack this session's token.

        Another website can make a browser send a form to this app, but it
        cannot read the token, so the forged request is rejected.
        """
        if not app.config.get("CSRF_ENABLED") or request.method not in UNSAFE_METHODS:
            return
        sent = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token", "")
        expected = session.get("csrf_token", "")
        if not expected or not secrets.compare_digest(sent, expected):
            abort(400, description="Your form session expired. Please try again.")

    @app.after_request
    def add_security_headers(response):
        headers = response.headers
        headers.setdefault("X-Content-Type-Options", "nosniff")
        headers.setdefault("X-Frame-Options", "DENY")
        headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        # Only this site's own scripts, styles and forms. Inline styles are
        # allowed for the small dashboard bar widths; inline scripts are not.
        headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; form-action 'self'; frame-ancestors 'none'; base-uri 'self'",
        )
        if app.config.get("SESSION_COOKIE_SECURE"):
            headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        # Pages show live data and may be personal to the logged-in admin.
        if request.endpoint != "static":
            headers.setdefault("Cache-Control", "no-store")
        return response
