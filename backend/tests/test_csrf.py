"""CSRF protection for cookie-authenticated state-changing requests."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.config import Settings
from app.core.csrf import (
    CSRF_COOKIE_NAME,
    CSRF_HEADER_NAME,
    SESSION_COOKIE_NAME,
    issue_csrf_token,
    verify_csrf_token,
)
from app.main import create_app

SECRET = "test-secret-key-with-enough-entropy"


def _settings(secret: str | None = SECRET) -> Settings:
    return Settings(
        app_env="test",
        database_url=None,
        security_secret_key=SecretStr(secret) if secret else None,
    )


def _client(settings: Settings | None = None) -> TestClient:
    app: FastAPI = create_app(settings or _settings())

    @app.post("/test-mutate")
    def mutate() -> dict[str, bool]:
        return {"ok": True}

    return TestClient(app)


def test_token_round_trip_and_session_binding() -> None:
    settings = _settings()
    token = issue_csrf_token(settings, session_token="session-a")

    assert verify_csrf_token(token, settings, session_token="session-a")
    assert not verify_csrf_token(token, settings, session_token="session-b")
    assert not verify_csrf_token("forged.value", settings, session_token="session-a")
    assert not verify_csrf_token(None, settings, session_token="session-a")


def test_state_changing_request_without_token_is_rejected() -> None:
    with _client() as client:
        client.cookies.set(SESSION_COOKIE_NAME, "session-a")
        response = client.post("/test-mutate")

    assert response.status_code == 403
    assert "CSRF" in response.json()["detail"]


def test_valid_csrf_token_allows_mutation() -> None:
    settings = _settings()
    with _client(settings) as client:
        client.cookies.set(SESSION_COOKIE_NAME, "session-a")
        token = issue_csrf_token(settings, session_token="session-a")
        client.cookies.set(CSRF_COOKIE_NAME, token)
        response = client.post("/test-mutate", headers={CSRF_HEADER_NAME: token})

    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_mismatched_cookie_and_header_are_rejected() -> None:
    settings = _settings()
    with _client(settings) as client:
        client.cookies.set(SESSION_COOKIE_NAME, "session-a")
        client.cookies.set(CSRF_COOKIE_NAME, issue_csrf_token(settings, "session-a"))
        response = client.post(
            "/test-mutate",
            headers={
                CSRF_HEADER_NAME: issue_csrf_token(settings, session_token="session-a")
            },
        )

    assert response.status_code == 403


def test_token_for_another_session_is_rejected() -> None:
    settings = _settings()
    with _client(settings) as client:
        client.cookies.set(SESSION_COOKIE_NAME, "session-a")
        foreign = issue_csrf_token(settings, session_token="session-b")
        client.cookies.set(CSRF_COOKIE_NAME, foreign)
        response = client.post("/test-mutate", headers={CSRF_HEADER_NAME: foreign})

    assert response.status_code == 403


def test_cross_origin_unsafe_request_is_rejected_even_with_a_valid_token() -> None:
    settings = _settings()
    with _client(settings) as client:
        client.cookies.set(SESSION_COOKIE_NAME, "session-a")
        token = issue_csrf_token(settings, session_token="session-a")
        client.cookies.set(CSRF_COOKIE_NAME, token)
        response = client.post(
            "/test-mutate",
            headers={
                CSRF_HEADER_NAME: token,
                "Origin": "https://attacker.example",
            },
        )

    assert response.status_code == 403
    assert response.json()["detail"] == "Cross-origin unsafe request rejected."


def test_unauthenticated_and_safe_requests_are_not_blocked() -> None:
    with _client() as client:
        assert client.post("/test-mutate").status_code == 200

        client.cookies.set(SESSION_COOKIE_NAME, "session-a")
        assert client.get("/api/v1/health").status_code == 200


def test_production_requires_csrf_secret() -> None:
    settings = Settings(app_env="production", database_url=None, security_secret_key=None)
    with pytest.raises(RuntimeError, match="SECURITY_SECRET_KEY"):
        create_app(settings)
