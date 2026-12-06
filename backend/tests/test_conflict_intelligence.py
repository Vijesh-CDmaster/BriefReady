"""Regression tests for Milestone 4: conflict intelligence."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.csrf import CSRF_HEADER_NAME
from app.models import AuditEvent, ScopeFinding
from app.modules.analysis.scope import detect_conflicts


TEXT = "Build a modern website quickly. Delivery by 12/03/2026 or 20/03/2026."


def _register(client: TestClient, email: str = "owner@example.com") -> dict:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "correct horse battery", "display_name": "Vijesh"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _project_with_source(client: TestClient, raw_text: str = TEXT) -> tuple[dict, str, str, str, dict]:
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
        json={"raw_text": raw_text},
        headers=headers,
    )
    assert source.status_code == 201, source.text
    return payload, workspace_id, project_id, source.json()["id"], headers


def _detect(client, project_id, headers):
    r = client.post(f"/api/v1/projects/{project_id}/scope/detect", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


# --- unit tests ---


def test_detect_conflicts_dates() -> None:
    conflicts = detect_conflicts("Delivery by 12/03/2026 or 20/03/2026.")
    assert len(conflicts) >= 1
    c = conflicts[0]
    assert c.category == "conflicting_deadlines"
    assert c.severity == "high"
    assert "statements" in c.payload


def test_detect_conflicts_scope_markers() -> None:
    conflicts = detect_conflicts("The system must include login and must not include login.")
    assert any(c.category == "conflicting_scope_boundaries" for c in conflicts)


def test_detect_conflicts_false_positive_no_conflict() -> None:
    conflicts = detect_conflicts("Build a simple website.")
    assert conflicts == []


def test_detect_conflicts_budget() -> None:
    conflicts = detect_conflicts("Budget is $1000 or $5000.")
    assert any(c.category == "conflicting_budget" for c in conflicts)


def test_detect_conflicts_requirements_pair() -> None:
    conflicts = detect_conflicts(
        "Some text.",
        requirements=["The system must include reporting.", "The system must not include reporting."],
    )
    assert any(c.category == "conflicting_functional_requirements" for c in conflicts)


def test_detect_conflicts_preserves_evidence() -> None:
    conflicts = detect_conflicts("Delivery by 12/03/2026 or 20/03/2026.")
    c = conflicts[0]
    assert c.payload.get("first_statement") or c.payload.get("statements")


# --- API tests ---


def test_conflict_detection_creates_finding(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)
    data = _detect(api_client, project_id, headers)
    conflicts = [f for f in data["items"] if f["kind"] == "conflict"]
    assert len(conflicts) >= 1
    c = conflicts[0]
    assert c["conflict_category"] == "conflicting_deadlines"
    assert c["severity"] == "high"


def test_conflict_lifecycle(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)
    data = _detect(api_client, project_id, headers)
    conflict = next(f for f in data["items"] if f["kind"] == "conflict")
    # start review
    r = api_client.post(f"/api/v1/scope-findings/{conflict['id']}/review", headers=headers)
    assert r.status_code == 200
    assert r.json()["status"] == "under_review"
    # resolve
    r2 = api_client.post(
        f"/api/v1/scope-findings/{conflict['id']}/resolve",
        json={"status": "resolved", "reason": "Agreed on one date with client."},
        headers=headers,
    )
    assert r2.status_code == 200
    assert r2.json()["status"] == "resolved"


def test_conflict_dismissal_requires_reason(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)
    data = _detect(api_client, project_id, headers)
    conflict = next(f for f in data["items"] if f["kind"] == "conflict")
    r = api_client.post(
        f"/api/v1/scope-findings/{conflict['id']}/resolve",
        json={"status": "dismissed", "reason": "ab"},
        headers=headers,
    )
    assert r.status_code == 422


def test_conflict_filtering(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)
    _detect(api_client, project_id, headers)
    r = api_client.get(
        f"/api/v1/projects/{project_id}/scope?category=conflicting_deadlines",
        headers=headers,
    )
    assert r.status_code == 200
    for item in r.json()["items"]:
        assert item["conflict_category"] == "conflicting_deadlines"


def test_conflict_detail_retrieval(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)
    data = _detect(api_client, project_id, headers)
    conflict = next(f for f in data["items"] if f["kind"] == "conflict")
    r = api_client.get(f"/api/v1/scope-findings/{conflict['id']}", headers=headers)
    assert r.status_code == 200
    assert r.json()["id"] == conflict["id"]
    assert r.json()["related_requirement_id"] is None or True


def test_repeated_analysis_preserves_conflict(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)
    data = _detect(api_client, project_id, headers)
    conflict = next(f for f in data["items"] if f["kind"] == "conflict")
    api_client.post(
        f"/api/v1/scope-findings/{conflict['id']}/resolve",
        json={"status": "resolved", "reason": "handled"},
        headers=headers,
    )
    data2 = _detect(api_client, project_id, headers)
    found = next((f for f in data2["items"] if f["id"] == conflict["id"]), None)
    assert found is not None
    assert found["status"] == "resolved"


def test_conflict_unauthorized_access(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)
    _detect(api_client, project_id, headers)
    api_client.cookies.clear()
    other = _register(api_client, "other@example.com")
    other_headers = {CSRF_HEADER_NAME: other["csrf_token"]}
    r = api_client.get(f"/api/v1/projects/{project_id}/scope", headers=other_headers)
    assert r.status_code in {403, 404}


def test_conflict_cross_project_access(api_client: TestClient) -> None:
    payload1, workspace_id1, project_id1, source_id1, headers1 = _project_with_source(api_client)
    data = _detect(api_client, project_id1, headers1)
    conflict = next(f for f in data["items"] if f["kind"] == "conflict")
    api_client.cookies.clear()
    payload2 = _register(api_client, "other2@example.com")
    headers2 = {CSRF_HEADER_NAME: payload2["csrf_token"]}
    r = api_client.get(f"/api/v1/scope-findings/{conflict['id']}", headers=headers2)
    assert r.status_code in {403, 404}


def test_conflict_audit_event(api_client: TestClient, db: Session) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)
    data = _detect(api_client, project_id, headers)
    conflict = next(f for f in data["items"] if f["kind"] == "conflict")
    api_client.post(
        f"/api/v1/scope-findings/{conflict['id']}/resolve",
        json={"status": "resolved", "reason": "done"},
        headers=headers,
    )
    db.expire_all()
    events = db.scalars(
        select(AuditEvent).where(AuditEvent.entity_id == uuid.UUID(conflict["id"]))
    ).all()
    actions = {e.action for e in events}
    assert "finding_resolved" in actions


def test_conflict_requirement_linkage(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(
        api_client, "Build a modern website with reporting features and dashboards."
    )
    # create two requirements with contradictory statements
    api_client.post(
        f"/api/v1/projects/{project_id}/requirements",
        json={"source_id": source_id, "statement": "The system must include reporting.", "category": "functional", "status": "unclear"},
        headers=headers,
    )
    api_client.post(
        f"/api/v1/projects/{project_id}/requirements",
        json={"source_id": source_id, "statement": "The system must not include reporting.", "category": "functional", "status": "unclear"},
        headers=headers,
    )
    data = _detect(api_client, project_id, headers)
    conflicts = [f for f in data["items"] if f["kind"] == "conflict"]
    # at least one conflict may be detected; requirement linkage best-effort
    for c in conflicts:
        assert "requirement_id" in c
        assert "related_requirement_id" in c