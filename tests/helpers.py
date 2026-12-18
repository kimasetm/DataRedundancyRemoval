"""Small helpers shared by the test modules."""

import secrets


def new_token():
    return secrets.token_urlsafe(24)


def register(client, data, token=None, follow_redirects=False, **extra):
    """POST the registration form the way a browser would.

    Every real form carries its own one-time submission token, so each call
    gets a fresh token unless one is passed in (to simulate a resubmission).
    """
    form = dict(data, submission_token=token or new_token(), **extra)
    return client.post("/equipment/new", data=form, follow_redirects=follow_redirects)
