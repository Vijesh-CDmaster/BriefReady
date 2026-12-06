"""Password reset token lifecycle."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.csrf import SESSION_COOKIE_NAME
from app.models import PasswordResetToken

EMAIL = "owner@example.com"
OLD_PASSWORD = "correct horse battery"
NEW_PASSWORD = "a completely new password"


def _register(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": EMAIL, "password": OLD_PASSWORD, "display_name": "Vijesh"},
    )
    assert response.status_code == 201, response.text


def _forgot(client: TestClient, email: str = EMAIL) -> dict:
    response = client.post("/api/v1/auth/password/forgot", json={"email": email})
    assert response.status_code == 202, response.text
    return response.json()


def test_reset_token_changes_password_once(api_client: TestClient) -> None:
    _register(api_client)
    api_client.cookies.clear()

    issued = _forgot(api_client)
    assert issued["reset_token"], "development build must return the token"
    token = issued["reset_token"]

    # Wrong token is rejected without revealing anything.
    bad = api_client.post(
        "/api/v1/auth/password/reset",
        json={"token": "x" * 43, "password": NEW_PASSWORD},
    )
    assert bad.status_code == 400
    assert bad.json()["code"] == "PASSWORD_RESET_INVALID"

    changed = api_client.post(
        "/api/v1/auth/password/reset",
        json={"token": token, "password": NEW_PASSWORD},
    )
    assert changed.status_code == 204, changed.text

    stale_login = api_client.post(
        "/api/v1/auth/login", json={"email": EMAIL, "password": OLD_PASSWORD}
    )
    assert stale_login.status_code == 401

    fresh_login = api_client.post(
        "/api/v1/auth/login", json={"email": EMAIL, "password": NEW_PASSWORD}
    )
    assert fresh_login.status_code == 200

    # The fresh login re-established a session cookie, so sign out first:
    # this checks token reuse, not CSRF enforcement.
    api_client.cookies.clear()
    reused = api_client.post(
        "/api/v1/auth/password/reset",
        json={"token": token, "password": "yet another password"},
    )
    assert reused.status_code == 400


def test_unknown_email_gets_no_token(api_client: TestClient) -> None:
    _register(api_client)
    api_client.cookies.clear()

    issued = _forgot(api_client, email="nobody@example.com")
    assert issued["reset_token"] is None


def test_expired_token_is_rejected(api_client: TestClient, db: Session) -> None:
    _register(api_client)
    api_client.cookies.clear()
    token = _forgot(api_client)["reset_token"]

    record = db.scalar(select(PasswordResetToken))
    assert record is not None
    record.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db.flush()

    response = api_client.post(
        "/api/v1/auth/password/reset",
        json={"token": token, "password": NEW_PASSWORD},
    )
    assert response.status_code == 400
    assert response.json()["code"] == "PASSWORD_RESET_INVALID"


def test_reset_revokes_existing_sessions(api_client: TestClient) -> None:
    _register(api_client)
    session_before = api_client.get("/api/v1/auth/me")
    assert session_before.status_code == 200

    # A signed-out client is used for the reset so CSRF does not apply.
    session_cookie = api_client.cookies.get(SESSION_COOKIE_NAME)
    assert session_cookie
    api_client.cookies.clear()
    token = _forgot(api_client)["reset_token"]
    reset = api_client.post(
        "/api/v1/auth/password/reset",
        json={"token": token, "password": NEW_PASSWORD},
    )
    assert reset.status_code == 204, reset.text

    api_client.cookies.set(SESSION_COOKIE_NAME, session_cookie)
    assert api_client.get("/api/v1/auth/me").status_code == 401
