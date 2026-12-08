"""End-to-end API behaviour for Milestone 2."""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.csrf import CSRF_COOKIE_NAME, CSRF_HEADER_NAME, SESSION_COOKIE_NAME
from app.core.security import hash_session_token
from app.models import AuditEvent, AuthSession, ClientRequest


def _register(client: TestClient, email: str = "owner@example.com") -> dict:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "correct horse battery", "display_name": "Vijesh"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _csrf(client: TestClient, token: str) -> dict[str, str]:
    client.cookies.set(CSRF_COOKIE_NAME, token)
    return {CSRF_HEADER_NAME: token}


def test_registration_creates_one_workspace_and_session(api_client: TestClient, db: Session) -> None:
    payload = _register(api_client)

    assert payload["workspace"]["role"] == "owner"
    assert payload["user"]["email"] == "owner@example.com"
    assert payload["csrf_token"]

    session_cookie = api_client.cookies.get(SESSION_COOKIE_NAME)
    assert session_cookie, "session cookie must be set"

    me = api_client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["workspace"]["id"] == payload["workspace"]["id"]

    # One workspace, one owner membership, one audit event.
    from app.models import Workspace, WorkspaceMember

    assert db.scalar(select(func.count()).select_from(Workspace)) == 1
    assert db.scalar(select(func.count()).select_from(WorkspaceMember)) == 1


def test_duplicate_email_is_rejected(api_client: TestClient) -> None:
    _register(api_client)
    # Registration is unauthenticated; drop the first session so this checks the
    # duplicate-email rule rather than cookie CSRF enforcement.
    api_client.cookies.clear()
    response = api_client.post(
        "/api/v1/auth/register",
        json={"email": "OWNER@example.com", "password": "another password", "display_name": "X"},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "EMAIL_TAKEN"


def test_login_wrong_password_returns_safe_error(api_client: TestClient) -> None:
    _register(api_client)
    api_client.cookies.clear()
    response = api_client.post(
        "/api/v1/auth/login", json={"email": "owner@example.com", "password": "nope"}
    )
    assert response.status_code == 401
    assert response.json()["code"] == "INVALID_CREDENTIALS"
    assert "nope" not in response.text


def test_csrf_required_for_mutations_once_signed_in(api_client: TestClient) -> None:
    payload = _register(api_client)
    workspace_id = payload["workspace"]["id"]

    blocked = api_client.post(
        f"/api/v1/workspaces/{workspace_id}/projects", json={"name": "Blocked"}
    )
    assert blocked.status_code == 403
    assert "CSRF" in blocked.text

    allowed = api_client.post(
        f"/api/v1/workspaces/{workspace_id}/projects",
        json={"name": "Bakery website", "client_label": "ABC Bakery", "project_type": "website"},
        headers={CSRF_HEADER_NAME: payload["csrf_token"]},
    )
    assert allowed.status_code == 201, allowed.text
    body = allowed.json()
    assert body["project_mode"] == "software"
    assert body["status"] == "draft"
    assert body["client_label"] == "ABC Bakery"


def test_source_is_stored_verbatim_with_matching_hash(api_client: TestClient) -> None:
    payload = _register(api_client)
    workspace_id = payload["workspace"]["id"]
    headers = {CSRF_HEADER_NAME: payload["csrf_token"]}
    project = api_client.post(
        f"/api/v1/workspaces/{workspace_id}/projects",
        json={"name": "Bakery", "project_type": "ecommerce"},
        headers=headers,
    ).json()

    text = "Build a modern bakery website with online payment and delivery by March."
    created = api_client.post(
        f"/api/v1/projects/{project['id']}/sources",
        json={"raw_text": text, "label": "Client WhatsApp request"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["raw_content"] == text
    assert body["content_sha256"] == hashlib.sha256(text.encode()).hexdigest()
    assert body["source"] == "original_request"

    listing = api_client.get(f"/api/v1/projects/{project['id']}/sources")
    assert listing.status_code == 200
    assert listing.json()["total"] == 1

    detail = api_client.get(f"/api/v1/projects/{project['id']}")
    assert detail.json()["source_count"] == 1


def test_short_source_is_rejected(api_client: TestClient) -> None:
    payload = _register(api_client)
    workspace_id = payload["workspace"]["id"]
    headers = {CSRF_HEADER_NAME: payload["csrf_token"]}
    project = api_client.post(
        f"/api/v1/workspaces/{workspace_id}/projects", json={"name": "Tiny"}, headers=headers
    ).json()

    response = api_client.post(
        f"/api/v1/projects/{project['id']}/sources",
        json={"raw_text": "too short", "label": None},
        headers=headers,
    )
    assert response.status_code == 422
    assert response.json()["code"] == "SOURCE_EMPTY"


def test_another_users_project_is_not_visible(api_client: TestClient) -> None:
    first = _register(api_client, "a@example.com")
    workspace_id = first["workspace"]["id"]
    project = api_client.post(
        f"/api/v1/workspaces/{workspace_id}/projects",
        json={"name": "Private"},
        headers={CSRF_HEADER_NAME: first["csrf_token"]},
    ).json()

    api_client.cookies.clear()
    second = _register(api_client, "b@example.com")

    assert api_client.get(f"/api/v1/projects/{project['id']}").status_code == 404
    assert api_client.get(f"/api/v1/projects/{project['id']}/sources").status_code == 404
    assert (
        api_client.post(
            f"/api/v1/workspaces/{workspace_id}/projects",
            json={"name": "Intrude"},
            headers={CSRF_HEADER_NAME: second["csrf_token"]},
        ).status_code
        == 404
    )


def test_workspace_scoped_listing_and_audit_trail(api_client: TestClient, db: Session) -> None:
    payload = _register(api_client)
    workspace_id = payload["workspace"]["id"]
    headers = {CSRF_HEADER_NAME: payload["csrf_token"]}

    for name in ("One", "Two"):
        assert (
            api_client.post(
                f"/api/v1/workspaces/{workspace_id}/projects", json={"name": name}, headers=headers
            ).status_code
            == 201
        )

    listing = api_client.get(f"/api/v1/workspaces/{workspace_id}/projects")
    body = listing.json()
    assert body["total"] == 2
    assert len(body["items"]) == 2

    events = db.scalars(select(AuditEvent)).all()
    assert len(events) >= 3  # workspace + two projects
    assert {event.action for event in events} == {"created"}
    assert all(event.actor_user_id is not None for event in events)


def test_evidence_row_rejects_cross_workspace_insert_at_db_level(db: Session) -> None:
    from sqlalchemy.exc import IntegrityError
    import pytest

    from tests.factories import make_project, make_user, make_workspace

    owner = make_user(db)
    workspace = make_workspace(db, owner)
    other = make_workspace(db, owner, name="Other", slug="other")
    project = make_project(db, other, owner)

    with pytest.raises(IntegrityError):
        db.add(
            ClientRequest(
                workspace_id=workspace.id,
                project_id=project.id,
                created_by_id=owner.id,
                raw_content="cross tenant attempt",
                content_sha256="b" * 64,
            )
        )
        db.flush()
    db.rollback()


def test_logout_revokes_session(api_client: TestClient) -> None:
    payload = _register(api_client)
    headers = {CSRF_HEADER_NAME: payload["csrf_token"]}

    response = api_client.post("/api/v1/auth/logout", headers=headers)
    assert response.status_code == 204

    api_client.cookies.clear()
    assert api_client.get("/api/v1/auth/me").status_code == 401


def test_invalid_and_expired_sessions_are_rejected(
    api_client: TestClient, db: Session
) -> None:
    _register(api_client)
    session_cookie = api_client.cookies.get(SESSION_COOKIE_NAME)
    assert session_cookie

    api_client.cookies.set(SESSION_COOKIE_NAME, "invalid-session-token")
    assert api_client.get("/api/v1/auth/me").status_code == 401

    api_client.cookies.set(SESSION_COOKIE_NAME, session_cookie)
    session = db.scalar(
        select(AuthSession).where(
            AuthSession.token_hash == hash_session_token(session_cookie)
        )
    )
    assert session is not None
    session.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db.flush()
    assert api_client.get("/api/v1/auth/me").status_code == 401


def test_login_rotates_the_session_cookie(api_client: TestClient) -> None:
    _register(api_client)
    original_cookie = api_client.cookies.get(SESSION_COOKIE_NAME)
    assert original_cookie

    api_client.cookies.clear()
    response = api_client.post(
        "/api/v1/auth/login",
        json={"email": "owner@example.com", "password": "correct horse battery"},
    )
    assert response.status_code == 200
    rotated_cookie = api_client.cookies.get(SESSION_COOKIE_NAME)

    assert rotated_cookie
    assert rotated_cookie != original_cookie


def test_production_auth_cookies_are_secure() -> None:
    from starlette.responses import Response

    from app.api.v1.endpoints.auth import _set_csrf_cookie, _set_session_cookie

    settings = Settings(
        app_env="production",
        database_url=None,
        security_secret_key=SecretStr("test-secret-key-with-enough-entropy"),
    )
    response = Response()
    _set_session_cookie(response, settings, "session-value", 3600)
    _set_csrf_cookie(response, settings, "csrf-value")
    cookies = response.headers.getlist("set-cookie")

    session_cookie = next(
        cookie for cookie in cookies if cookie.startswith(f"{SESSION_COOKIE_NAME}=")
    )
    csrf_cookie = next(
        cookie for cookie in cookies if cookie.startswith(f"{CSRF_COOKIE_NAME}=")
    )
    assert "HttpOnly" in session_cookie
    assert "Secure" in session_cookie
    assert "SameSite=lax" in session_cookie
    assert "Path=/" in session_cookie
    assert "Domain=" not in session_cookie
    assert "Secure" in csrf_cookie
    assert "HttpOnly" not in csrf_cookie
