"""Administrator authentication, sessions and route protection."""

from datetime import timedelta

import pytest

from app.auth import as_utc, create_admin, is_safe_next_url, set_password, utc_now
from app.extensions import db
from app.models import AdminUser, Equipment
from conftest import TEST_ADMIN_PASSWORD, TEST_ADMIN_USERNAME
from helpers import register

PROTECTED_GET_URLS = [
    "/",
    "/equipment/",
    "/equipment/new",
    "/equipment/1/edit",
    "/equipment/1/delete",
    "/audit-log/",
]


def login(client, username=TEST_ADMIN_USERNAME, password=TEST_ADMIN_PASSWORD, **extra):
    return client.post("/login", data=dict(username=username, password=password, **extra))


def admin():
    return AdminUser.query.filter_by(username=TEST_ADMIN_USERNAME).one()


# ---------------------------------------------------------------------------
# Route protection
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("url", PROTECTED_GET_URLS)
def test_pages_require_login(anon_client, url):
    response = anon_client.get(url)
    assert response.status_code == 302
    assert response.headers["Location"].startswith("/login?next=")


def test_anonymous_post_cannot_change_data(anon_client, app, valid_asset):
    response = register(anon_client, valid_asset)
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]
    with app.app_context():
        assert Equipment.query.count() == 0


def test_login_health_and_static_are_public(anon_client):
    assert anon_client.get("/login").status_code == 200
    assert anon_client.get("/health").status_code == 200
    assert anon_client.get("/static/css/style.css").status_code == 200


def test_signed_in_admin_can_open_every_page(client, valid_asset):
    register(client, valid_asset)
    for url in PROTECTED_GET_URLS:
        assert client.get(url).status_code == 200, url


# ---------------------------------------------------------------------------
# Login and logout
# ---------------------------------------------------------------------------

def test_successful_login_redirects_to_next_page(anon_client):
    response = login(anon_client, next="/equipment/")
    assert response.status_code == 302
    assert response.headers["Location"] == "/equipment/"


def test_username_is_case_insensitive(anon_client):
    assert login(anon_client, username="  TEST-Admin ").status_code == 302


@pytest.mark.parametrize(
    "username, password",
    [(TEST_ADMIN_USERNAME, "wrong-password-123"), ("nobody", "wrong-password-123"), ("", "")],
)
def test_failed_login_shows_the_same_generic_message(anon_client, username, password):
    response = login(anon_client, username=username, password=password)
    assert response.status_code == 401
    assert "Invalid username or password." in response.get_data(as_text=True)
    assert anon_client.get("/").status_code == 302  # still signed out


@pytest.mark.parametrize(
    "target, safe",
    [
        ("/equipment/", True),
        ("/equipment/?q=dell", True),
        ("https://evil.example/", False),
        ("//evil.example/", False),
        ("/\\evil.example", False),
        ("javascript:alert(1)", False),
        ("", False),
    ],
)
def test_next_url_must_stay_on_this_site(target, safe):
    assert is_safe_next_url(target) is safe


def test_open_redirect_is_ignored(anon_client):
    response = login(anon_client, next="https://evil.example/")
    assert response.headers["Location"] == "/"


def test_logout_requires_post_and_ends_the_session(client):
    assert client.get("/logout").status_code == 405
    response = client.post("/logout", follow_redirects=True)
    assert "You have been signed out." in response.get_data(as_text=True)
    assert client.get("/").status_code == 302


# ---------------------------------------------------------------------------
# Session security
# ---------------------------------------------------------------------------

def test_session_cookie_flags(anon_client):
    response = login(anon_client)
    cookie = response.headers["Set-Cookie"]
    assert "assetguard_session=" in cookie
    assert "HttpOnly" in cookie
    assert "SameSite=Lax" in cookie
    assert "Expires=" in cookie  # permanent session with a lifetime


def test_login_starts_a_fresh_session(anon_client):
    with anon_client.session_transaction() as session:
        session["planted"] = "value from before login"
        session["csrf_token"] = "old-token"
    login(anon_client)
    with anon_client.session_transaction() as session:
        assert "planted" not in session
        assert session["csrf_token"] != "old-token"
        assert session.permanent


def test_password_change_signs_out_existing_sessions(client, app):
    assert client.get("/").status_code == 200
    with app.app_context():
        set_password(admin(), "a-brand-new-password-42")
    assert client.get("/").status_code == 302


def test_disabled_admin_is_signed_out(client, app):
    with app.app_context():
        admin().is_active = False
        db.session.commit()
    assert client.get("/").status_code == 302


# ---------------------------------------------------------------------------
# Password storage and brute-force protection
# ---------------------------------------------------------------------------

def test_password_is_stored_as_a_salted_hash(app):
    with app.app_context():
        stored = admin().password_hash
        assert TEST_ADMIN_PASSWORD not in stored
        assert stored.startswith("pbkdf2:sha256")  # TestConfig; production uses scrypt
        other = create_admin("second-admin", TEST_ADMIN_PASSWORD)
        assert other.password_hash != stored  # different random salt


def test_production_uses_scrypt():
    from app.config import ProductionConfig

    assert ProductionConfig.PASSWORD_HASH_METHOD == "scrypt"


def test_account_locks_after_repeated_failures(anon_client, app):
    for _ in range(app.config["MAX_FAILED_LOGINS"] - 1):
        login(anon_client, password="wrong-password-123")
    response = login(anon_client, password="wrong-password-123")
    assert "account is locked" in response.get_data(as_text=True)

    # Even the right password is refused while locked.
    response = login(anon_client)
    assert response.status_code == 401
    assert "Too many failed attempts" in response.get_data(as_text=True)

    # After the lock expires the right password works again.
    with app.app_context():
        admin().locked_until = utc_now() - timedelta(seconds=1)
        db.session.commit()
    assert login(anon_client).status_code == 302
    with app.app_context():
        assert admin().failed_logins == 0


def test_as_utc_handles_naive_datetimes():
    naive = utc_now().replace(tzinfo=None)
    assert as_utc(naive).tzinfo is not None
    assert as_utc(None) is None


@pytest.mark.parametrize(
    "username, password, message",
    [
        ("ab", "a-long-enough-password", "Username must be"),
        ("New Admin", "a-long-enough-password", "Username must be"),
        ("new-admin", "short", "at least 12 characters"),
        ("new-admin", "new-admin-password", "must not contain the username"),
        ("new-admin", "aaaaaaaaaaaaaaaa", "too repetitive"),
        (TEST_ADMIN_USERNAME, "another-long-password", "already exists"),
    ],
)
def test_create_admin_rejects_bad_input(app, username, password, message):
    with app.app_context():
        with pytest.raises(ValueError, match=message):
            create_admin(username, password)


# ---------------------------------------------------------------------------
# Command-line account tools
# ---------------------------------------------------------------------------

def test_create_admin_command(app):
    result = app.test_cli_runner().invoke(
        args=["create-admin", "--username", "Ops-Admin"],
        input="ops-password-2026\nops-password-2026\n",
    )
    assert result.exit_code == 0, result.output
    assert "Administrator 'ops-admin' created." in result.output
    assert "ops-password-2026" not in result.output


def test_create_admin_command_rejects_weak_password(app):
    result = app.test_cli_runner().invoke(
        args=["create-admin", "--username", "weak"], input="short\nshort\n"
    )
    assert result.exit_code != 0
    assert "at least 12 characters" in result.output


def test_reset_admin_password_command(app, anon_client):
    result = app.test_cli_runner().invoke(
        args=["reset-admin-password", "--username", TEST_ADMIN_USERNAME],
        input="a-replacement-password-9\na-replacement-password-9\n",
    )
    assert result.exit_code == 0, result.output
    assert login(anon_client).status_code == 401
    assert login(anon_client, password="a-replacement-password-9").status_code == 302
