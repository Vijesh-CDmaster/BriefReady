"""Tests for Milestone 1B: assumption management and evidence-backed conversion."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.csrf import CSRF_HEADER_NAME
from app.models import Requirement, RequirementDecision, ClarificationQuestion
from app.models.enums import RequirementStatus


def _register(client: TestClient, email: str = "owner@example.com") -> dict:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "correct horse battery", "display_name": "Vijesh"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _setup(client: TestClient) -> tuple[dict, str, str, str, dict]:
    payload = _register(client)
    workspace_id = payload["workspace"]["id"]
    headers = {CSRF_HEADER_NAME: payload["csrf_token"]}
    project = client.post(
        f"/api/v1/workspaces/{workspace_id}/projects",
        json={"name": "Bakery website", "project_type": "website"},
        headers=headers,
    )
    assert project.status_code == 201, project.text
    project_id = project.json()["id"]
    source = client.post(
        f"/api/v1/projects/{project_id}/sources",
        json={"raw_text": "We need a modern bakery website with online payment. Delivery by March."},
        headers=headers,
    )
    assert source.status_code == 201, source.text
    source_id = source.json()["id"]
    return payload, workspace_id, project_id, source_id, headers


def _create_assumption(client, project_id, source_id, headers, statement="Assumption req"):
    r = client.post(
        f"/api/v1/projects/{project_id}/requirements",
        json={"source_id": source_id, "statement": statement, "category": "functional", "status": "assumption"},
        headers=headers,
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_create_assumption(api_client: TestClient) -> None:
    payload, ws, project_id, source_id, headers = _setup(api_client)
    rid = _create_assumption(api_client, project_id, source_id, headers)
    r = api_client.get(f"/api/v1/requirements/{rid}", headers=headers) if False else None
    # read via analysis? fetch requirement through decisions endpoint existence
    decisions = api_client.get(f"/api/v1/requirements/{rid}/decisions", headers=headers)
    assert decisions.status_code == 200


def test_accept_assumption(api_client: TestClient) -> None:
    payload, ws, project_id, source_id, headers = _setup(api_client)
    rid = _create_assumption(api_client, project_id, source_id, headers)
    # accept_assumption requires current not already assumption; move to suggested first
    api_client.patch(f"/api/v1/requirements/{rid}", json={"status": "suggested", "version": 1}, headers=headers)
    r = api_client.post(f"/api/v1/requirements/{rid}/review", json={"action": "accept_assumption", "version": 2}, headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "assumption"


def test_reject_assumption(api_client: TestClient) -> None:
    payload, ws, project_id, source_id, headers = _setup(api_client)
    rid = _create_assumption(api_client, project_id, source_id, headers)
    r = api_client.post(f"/api/v1/requirements/{rid}/review", json={"action": "reject_assumption", "version": 1}, headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "rejected"


def test_reconsider_rejected_assumption(api_client: TestClient) -> None:
    payload, ws, project_id, source_id, headers = _setup(api_client)
    rid = _create_assumption(api_client, project_id, source_id, headers)
    api_client.post(f"/api/v1/requirements/{rid}/review", json={"action": "reject_assumption", "version": 1}, headers=headers)
    r = api_client.post(f"/api/v1/requirements/{rid}/review", json={"action": "reconsider_assumption", "version": 2}, headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "assumption"


def test_conversion_without_evidence_returns_409(api_client: TestClient) -> None:
    payload, ws, project_id, source_id, headers = _setup(api_client)
    rid = _create_assumption(api_client, project_id, source_id, headers)
    r = api_client.post(
        f"/api/v1/requirements/{rid}/convert",
        json={"version": 1},
        headers=headers,
    )
    assert r.status_code == 409, r.text


def test_conversion_invalid_quote_returns_409(api_client: TestClient) -> None:
    payload, ws, project_id, source_id, headers = _setup(api_client)
    rid = _create_assumption(api_client, project_id, source_id, headers)
    r = api_client.post(
        f"/api/v1/requirements/{rid}/convert",
        json={"quote": "this quote does not exist", "source_id": source_id, "version": 1},
        headers=headers,
    )
    assert r.status_code == 409, r.text


def test_conversion_with_verified_evidence(api_client: TestClient, db: Session) -> None:
    payload, ws, project_id, source_id, headers = _setup(api_client)
    rid = _create_assumption(api_client, project_id, source_id, headers)
    # count decisions before
    from sqlalchemy import func
    cnt_before = db.scalar(select(func.count()).select_from(RequirementDecision).where(RequirementDecision.requirement_id == uuid.UUID(rid)))
    r = api_client.post(
        f"/api/v1/requirements/{rid}/convert",
        json={"quote": "online payment", "source_id": source_id, "note": "supported", "version": 1},
        headers=headers,
    )
    assert r.status_code == 201, r.text
    converted = r.json()
    assert converted["status"] == "confirmed"
    assert converted["converted_from_id"] == rid
    assert converted["evidence"][0]["verification_status"] == "verified"
    # original assumption preserved
    original = db.get(Requirement, uuid.UUID(rid))
    assert original is not None
    assert original.status == RequirementStatus.ASSUMPTION.value
    # decision recorded on original
    db.expire_all()
    cnt_after = db.scalar(select(func.count()).select_from(RequirementDecision).where(RequirementDecision.requirement_id == uuid.UUID(rid)))
    assert cnt_after == cnt_before + 1
    decisions = api_client.get(f"/api/v1/requirements/{rid}/decisions", headers=headers)
    assert decisions.status_code == 200
    last = decisions.json()[-1]
    assert last["action"] == "converted_to_confirmed"


def test_conversion_actor_timestamp_evidence(api_client: TestClient) -> None:
    payload, ws, project_id, source_id, headers = _setup(api_client)
    rid = _create_assumption(api_client, project_id, source_id, headers)
    r = api_client.post(
        f"/api/v1/requirements/{rid}/convert",
        json={"quote": "online payment", "source_id": source_id, "version": 1},
        headers=headers,
    )
    assert r.status_code == 201, r.text
    converted = r.json()
    assert converted["evidence"][0]["source_id"] == source_id
    # actor/timestamp on decision
    decisions = api_client.get(f"/api/v1/requirements/{rid}/decisions", headers=headers)
    last = decisions.json()[-1]
    assert last["actor"] is not None
    assert last["created_at"] is not None


def test_clarification_linkage(api_client: TestClient, db: Session) -> None:
    payload, ws, project_id, source_id, headers = _setup(api_client)
    rid = _create_assumption(api_client, project_id, source_id, headers)
    r = api_client.post(
        f"/api/v1/requirements/{rid}/clarify",
        json={"question": "Do you need delivery?", "priority": "high"},
        headers=headers,
    )
    assert r.status_code == 201, r.text
    qid = r.json()["id"]
    # verify linkage in DB
    q = db.get(ClarificationQuestion, uuid.UUID(qid))
    assert q is not None
    assert str(q.requirement_id) == rid


def test_unauthorized_conversion(api_client: TestClient) -> None:
    payload, ws, project_id, source_id, headers = _setup(api_client)
    rid = _create_assumption(api_client, project_id, source_id, headers)
    other_client = TestClient(api_client.app)  # type: ignore[attr-defined]
    other = _register(other_client, "other@example.com")
    other_headers = {CSRF_HEADER_NAME: other["csrf_token"]}
    r = other_client.post(
        f"/api/v1/requirements/{rid}/convert",
        json={"quote": "online payment", "source_id": source_id, "version": 1},
        headers=other_headers,
    )
    assert r.status_code in {403, 404}, r.text


def test_conversion_non_assumption_returns_409(api_client: TestClient) -> None:
    payload, ws, project_id, source_id, headers = _setup(api_client)
    # create a suggested requirement (not assumption)
    r = api_client.post(
        f"/api/v1/projects/{project_id}/requirements",
        json={"source_id": source_id, "statement": "X", "category": "functional", "status": "suggested"},
        headers=headers,
    )
    rid = r.json()["id"]
    r2 = api_client.post(
        f"/api/v1/requirements/{rid}/convert",
        json={"quote": "online payment", "source_id": source_id, "version": 1},
        headers=headers,
    )
    assert r2.status_code == 409, r2.text