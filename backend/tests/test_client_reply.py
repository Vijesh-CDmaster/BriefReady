"""Regression tests for the client reply endpoint."""

from __future__ import annotations

import hashlib
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.csrf import CSRF_COOKIE_NAME, CSRF_HEADER_NAME
from app.models import ClientRequest


def _register(client: TestClient, email: str = "owner@example.com") -> dict:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "correct horse battery", "display_name": "Vijesh"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _project(client: TestClient, headers: dict, workspace_id: str) -> dict:
    response = client.post(
        f"/api/v1/workspaces/{workspace_id}/projects",
        json={"name": "Bakery website", "project_type": "website"},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_valid_client_reply_is_saved_and_retrievable(api_client: TestClient, db: Session) -> None:
    payload = _register(api_client)
    workspace_id = payload["workspace"]["id"]
    headers = {CSRF_HEADER_NAME: payload["csrf_token"]}
    project = _project(api_client, headers, workspace_id)

    text = "Here is the client reply with enough detail to be accepted by validation."
    response = api_client.post(
        f"/api/v1/projects/{project['id']}/replies",
        json={"text": text},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert "source_id" in body
    assert "analysis_id" in body

    record = db.get(ClientRequest, uuid.UUID(body["source_id"]))
    assert record is not None
    assert record.project_id == uuid.UUID(project["id"])
    assert record.workspace_id == uuid.UUID(workspace_id)
    assert record.source == "client_reply"
    assert record.raw_content == text
    assert record.content_sha256 == hashlib.sha256(text.encode()).hexdigest()

    listing = api_client.get(f"/api/v1/projects/{project['id']}/sources")
    assert listing.status_code == 200
    items = listing.json()["items"]
    assert any(item["id"] == body["source_id"] and item["source"] == "client_reply" for item in items)

    detail = api_client.get(f"/api/v1/sources/{body['source_id']}")
    assert detail.status_code == 200
    assert detail.json()["source"] == "client_reply"


def test_empty_reply_is_rejected(api_client: TestClient) -> None:
    payload = _register(api_client)
    workspace_id = payload["workspace"]["id"]
    headers = {CSRF_HEADER_NAME: payload["csrf_token"]}
    project = _project(api_client, headers, workspace_id)

    response = api_client.post(
        f"/api/v1/projects/{project['id']}/replies",
        json={"text": "too short"},
        headers=headers,
    )
    assert response.status_code == 422


def test_reply_for_invalid_project_returns_error(api_client: TestClient) -> None:
    payload = _register(api_client)
    headers = {CSRF_HEADER_NAME: payload["csrf_token"]}
    import uuid

    response = api_client.post(
        f"/api/v1/projects/{uuid.uuid4()}/replies",
        json={"text": "This is a sufficiently long reply text for validation purposes."},
        headers=headers,
    )
    assert response.status_code in {403, 404}


def test_reply_without_workspace_access_is_denied(api_client: TestClient) -> None:
    first = _register(api_client, "a@example.com")
    workspace_id = first["workspace"]["id"]
    headers = {CSRF_HEADER_NAME: first["csrf_token"]}
    project = _project(api_client, headers, workspace_id)

    api_client.cookies.clear()
    second = _register(api_client, "b@example.com")
    second_headers = {CSRF_HEADER_NAME: second["csrf_token"]}

    response = api_client.post(
        f"/api/v1/projects/{project['id']}/replies",
        json={"text": "This is a sufficiently long reply text for validation purposes."},
        headers=second_headers,
    )
    assert response.status_code in {403, 404}


def test_multiple_replies_are_stored(api_client: TestClient, db: Session) -> None:
    payload = _register(api_client)
    workspace_id = payload["workspace"]["id"]
    headers = {CSRF_HEADER_NAME: payload["csrf_token"]}
    project = _project(api_client, headers, workspace_id)

    text1 = "First client reply with enough characters to pass the minimum length check."
    text2 = "Second client reply with enough characters to pass the minimum length check."

    r1 = api_client.post(
        f"/api/v1/projects/{project['id']}/replies", json={"text": text1}, headers=headers
    )
    r2 = api_client.post(
        f"/api/v1/projects/{project['id']}/replies", json={"text": text2}, headers=headers
    )
    assert r1.status_code == 201 and r2.status_code == 201

    rows = db.scalars(
        select(ClientRequest).where(ClientRequest.project_id == uuid.UUID(project["id"]))
    ).all()
    assert len(rows) >= 2
    contents = {r.raw_content for r in rows}
    assert text1 in contents and text2 in contents
