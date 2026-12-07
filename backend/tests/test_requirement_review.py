"""Tests for Milestone 1A: requirement review decisions and audit history."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.csrf import CSRF_HEADER_NAME
from app.models import Requirement, RequirementDecision, AuditEvent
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


def _create_verified_requirement(client, project_id, source_id, headers, status="confirmed"):
    r = client.post(
        f"/api/v1/projects/{project_id}/requirements",
        json={
            "source_id": source_id,
            "statement": "Verified requirement",
            "category": "functional",
            "status": status,
            "quote": "online payment",
        },
        headers=headers,
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_approve_with_verified_evidence(api_client: TestClient, db: Session) -> None:
    payload, ws, project_id, source_id, headers = _setup(api_client)
    # create as suggested by downgrading a confirmed requirement
    rid = _create_verified_requirement(api_client, project_id, source_id, headers, "confirmed")
    # move to suggested to exercise approval transition
    api_client.patch(
        f"/api/v1/requirements/{rid}",
        json={"status": "suggested", "version": 1},
        headers=headers,
    )
    r = api_client.post(
        f"/api/v1/requirements/{rid}/review",
        json={"action": "approve", "note": "looks good", "version": 2},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "approved"
    assert r.json()["reviewed_by_id"] is not None
    assert r.json()["review_note"] == "looks good"

    decisions = api_client.get(f"/api/v1/requirements/{rid}/decisions", headers=headers)
    assert decisions.status_code == 200
    items = decisions.json()
    assert len(items) == 1
    assert items[0]["action"] == "approve"
    assert items[0]["previous_status"] == "suggested"
    assert items[0]["new_status"] == "approved"
    assert items[0]["note"] == "looks good"
    assert items[0]["actor"] is not None


def test_reject_requirement(api_client: TestClient) -> None:
    payload, ws, project_id, source_id, headers = _setup(api_client)
    rid = _create_verified_requirement(api_client, project_id, source_id, headers, "unclear")
    # unclear manual creation has no evidence; make a non-evidence requirement via manual unclear
    r = api_client.post(
        f"/api/v1/requirements/{rid}/review",
        json={"action": "reject", "note": "no", "version": 1},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "rejected"


def test_approve_without_evidence_returns_409(api_client: TestClient) -> None:
    payload, ws, project_id, source_id, headers = _setup(api_client)
    # manual unclear requirement (no evidence)
    r = api_client.post(
        f"/api/v1/projects/{project_id}/requirements",
        json={"source_id": source_id, "statement": "No evidence", "category": "functional", "status": "unclear"},
        headers=headers,
    )
    assert r.status_code == 201
    rid = r.json()["id"]
    r2 = api_client.post(
        f"/api/v1/requirements/{rid}/review",
        json={"action": "approve", "version": 1},
        headers=headers,
    )
    assert r2.status_code == 409, r2.text


def test_approve_conflicting_returns_409(api_client: TestClient) -> None:
    payload, ws, project_id, source_id, headers = _setup(api_client)
    rid = _create_verified_requirement(api_client, project_id, source_id, headers, "confirmed")
    api_client.patch(f"/api/v1/requirements/{rid}", json={"status": "conflicting", "version": 1}, headers=headers)
    r = api_client.post(
        f"/api/v1/requirements/{rid}/review",
        json={"action": "approve", "version": 2},
        headers=headers,
    )
    assert r.status_code == 409, r.text


def test_accept_assumption(api_client: TestClient) -> None:
    payload, ws, project_id, source_id, headers = _setup(api_client)
    rid = _create_verified_requirement(api_client, project_id, source_id, headers, "unclear")
    # unclear manual has no evidence; use suggested? create manual suggested
    r = api_client.post(
        f"/api/v1/projects/{project_id}/requirements",
        json={"source_id": source_id, "statement": "Assumption candidate", "category": "functional", "status": "suggested"},
        headers=headers,
    )
    assert r.status_code == 201
    rid = r.json()["id"]
    r2 = api_client.post(
        f"/api/v1/requirements/{rid}/review",
        json={"action": "accept_assumption", "version": 1},
        headers=headers,
    )
    assert r2.status_code == 200, r2.text
    assert r2.json()["status"] == "assumption"


def test_reject_assumption(api_client: TestClient) -> None:
    payload, ws, project_id, source_id, headers = _setup(api_client)
    r = api_client.post(
        f"/api/v1/projects/{project_id}/requirements",
        json={"source_id": source_id, "statement": "Assumption req", "category": "functional", "status": "assumption"},
        headers=headers,
    )
    assert r.status_code == 201
    rid = r.json()["id"]
    r2 = api_client.post(
        f"/api/v1/requirements/{rid}/review",
        json={"action": "reject_assumption", "version": 1},
        headers=headers,
    )
    assert r2.status_code == 200, r2.text
    assert r2.json()["status"] == "rejected"


def test_chronological_history_and_earlier_remain(api_client: TestClient) -> None:
    payload, ws, project_id, source_id, headers = _setup(api_client)
    rid = _create_verified_requirement(api_client, project_id, source_id, headers, "confirmed")
    api_client.patch(f"/api/v1/requirements/{rid}", json={"status": "suggested", "version": 1}, headers=headers)
    api_client.post(f"/api/v1/requirements/{rid}/review", json={"action": "mark_unclear", "version": 2}, headers=headers)
    api_client.post(f"/api/v1/requirements/{rid}/review", json={"action": "mark_conflicting", "version": 3}, headers=headers)
    decisions = api_client.get(f"/api/v1/requirements/{rid}/decisions", headers=headers)
    assert decisions.status_code == 200
    items = decisions.json()
    assert len(items) == 2
    assert [d["action"] for d in items] == ["mark_unclear", "mark_conflicting"]
    # earlier remains
    assert items[0]["new_status"] == "unclear"


def test_repeated_transition_returns_409(api_client: TestClient) -> None:
    payload, ws, project_id, source_id, headers = _setup(api_client)
    r = api_client.post(
        f"/api/v1/projects/{project_id}/requirements",
        json={"source_id": source_id, "statement": "X", "category": "functional", "status": "unclear"},
        headers=headers,
    )
    rid = r.json()["id"]
    r2 = api_client.post(f"/api/v1/requirements/{rid}/review", json={"action": "mark_unclear", "version": 1}, headers=headers)
    assert r2.status_code == 409, r2.text


def test_workspace_authorization(api_client: TestClient) -> None:
    payload, ws, project_id, source_id, headers = _setup(api_client)
    rid = _create_verified_requirement(api_client, project_id, source_id, headers, "unclear")
    other_client = TestClient(api_client.app)  # type: ignore[attr-defined]
    other = _register(other_client, "other@example.com")
    other_headers = {CSRF_HEADER_NAME: other["csrf_token"]}
    r = other_client.post(
        f"/api/v1/requirements/{rid}/review",
        json={"action": "reject", "version": 1},
        headers=other_headers,
    )
    assert r.status_code in {403, 404}, r.text


def test_rollback_on_failure(api_client: TestClient, db: Session) -> None:
    # Simulate failure by invalid action after a valid? Instead verify transaction: approve without evidence leaves no decision
    payload, ws, project_id, source_id, headers = _setup(api_client)
    r = api_client.post(
        f"/api/v1/projects/{project_id}/requirements",
        json={"source_id": source_id, "statement": "No ev", "category": "functional", "status": "unclear"},
        headers=headers,
    )
    rid = r.json()["id"]
    before = db.scalar(select(RequirementDecision).where(RequirementDecision.requirement_id == uuid.UUID(rid)))  # may be None
    # count decisions before
    from sqlalchemy import func
    cnt_before = db.scalar(select(func.count()).select_from(RequirementDecision).where(RequirementDecision.requirement_id == uuid.UUID(rid)))
    api_client.post(f"/api/v1/requirements/{rid}/review", json={"action": "approve", "version": 1}, headers=headers)
    db.expire_all()
    cnt_after = db.scalar(select(func.count()).select_from(RequirementDecision).where(RequirementDecision.requirement_id == uuid.UUID(rid)))
    assert cnt_before == cnt_after == 0


def test_existing_analysis_still_works(api_client: TestClient) -> None:
    payload, ws, project_id, source_id, headers = _setup(api_client)
    r = api_client.post(
        f"/api/v1/projects/{project_id}/analysis",
        json={"source_id": source_id},
        headers=headers,
    )
    assert r.status_code == 201, r.text
    assert r.json()["requirements"]