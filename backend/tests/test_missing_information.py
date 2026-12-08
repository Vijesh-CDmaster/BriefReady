"""Regression tests for Milestone 3: missing information intelligence."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.csrf import CSRF_HEADER_NAME
from app.models import AuditEvent, ScopeFinding
from app.modules.analysis.scope import detect_gaps, gap_importance


TEXT = "Build a modern website quickly. Delivery by 12/03/2026 or 20/03/2026."


def _register(client: TestClient, email: str = "owner@example.com") -> dict:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "correct horse battery", "display_name": "Vijesh"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _project_with_source(client: TestClient) -> tuple[dict, str, str, str, dict]:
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
        json={"raw_text": "Build a modern website quickly."},
        headers=headers,
    )
    assert source.status_code == 201, source.text
    return payload, workspace_id, project_id, source.json()["id"], headers


def _detect(client, project_id, headers):
    r = client.post(f"/api/v1/projects/{project_id}/scope/detect", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


# --- unit tests ---


def test_gap_importance_not_all_required() -> None:
    gaps = detect_gaps("We need a website.", "website", [])
    importances = {g.key: g.importance for g in gaps}
    assert importances.get("pages") == "required"
    assert importances.get("analytics") == "optional" if "analytics" in importances else True
    # not every gap is required
    assert any(g.importance != "required" for g in gaps)


def test_scope_gap_api_includes_actionable_question(api_client: TestClient) -> None:
    _, _, project_id, _, headers = _project_with_source(api_client)
    data = _detect(api_client, project_id, headers)
    gap = next(item for item in data["items"] if item["kind"] == "gap")

    assert gap["detail"]
    assert gap["extra"]["question"].endswith("?")


def test_gap_importance_documented_keys() -> None:
    assert gap_importance("deadline") == "required"
    assert gap_importance("analytics") == "optional"
    assert gap_importance("unknown_key") == "recommended"


def test_not_applicable_is_terminal_transition() -> None:
    from app.modules.analysis.scope_service import VALID_TRANSITIONS

    assert "not_applicable" in VALID_TRANSITIONS["open"]
    assert VALID_TRANSITIONS["not_applicable"] == set()


# --- API tests ---


def test_missing_info_not_applicable_workflow(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)
    data = _detect(api_client, project_id, headers)
    gap = next(f for f in data["items"] if f["kind"] == "gap")
    # mark not applicable
    r = api_client.post(
        f"/api/v1/scope-findings/{gap['id']}/resolve",
        json={"status": "not_applicable", "reason": "Does not apply to this project."},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "not_applicable"
    assert r.json()["resolution_reason"] == "Does not apply to this project."


def test_not_applicable_requires_reason(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)
    data = _detect(api_client, project_id, headers)
    gap = next(f for f in data["items"] if f["kind"] == "gap")
    r = api_client.post(
        f"/api/v1/scope-findings/{gap['id']}/resolve",
        json={"status": "not_applicable", "reason": "ab"},
        headers=headers,
    )
    assert r.status_code == 422


def test_repeated_analysis_preserves_not_applicable(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)
    data = _detect(api_client, project_id, headers)
    gap = next(f for f in data["items"] if f["kind"] == "gap")
    api_client.post(
        f"/api/v1/scope-findings/{gap['id']}/resolve",
        json={"status": "not_applicable", "reason": "Not relevant here."},
        headers=headers,
    )
    data2 = _detect(api_client, project_id, headers)
    found = next((f for f in data2["items"] if f["id"] == gap["id"]), None)
    assert found is not None
    assert found["status"] == "not_applicable"


def test_importance_filter(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)
    _detect(api_client, project_id, headers)
    r = api_client.get(
        f"/api/v1/projects/{project_id}/scope?importance=required", headers=headers
    )
    assert r.status_code == 200
    for item in r.json()["items"]:
        if item.get("importance") is not None:
            assert item["importance"] == "required"


def test_importance_update_endpoint(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)
    data = _detect(api_client, project_id, headers)
    gap = next(f for f in data["items"] if f["kind"] == "gap")
    r = api_client.patch(
        f"/api/v1/scope-findings/{gap['id']}/importance",
        json={"importance": "optional"},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    assert r.json()["importance"] == "optional"


def test_unanswered_count_excludes_not_applicable(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)
    data = _detect(api_client, project_id, headers)
    gap = next(f for f in data["items"] if f["kind"] == "gap")
    api_client.post(
        f"/api/v1/scope-findings/{gap['id']}/resolve",
        json={"status": "not_applicable", "reason": "Not relevant here."},
        headers=headers,
    )
    # remaining open gaps should not include the not_applicable one as open
    r = api_client.get(
        f"/api/v1/projects/{project_id}/scope?status=open", headers=headers
    )
    assert r.status_code == 200
    ids = [f["id"] for f in r.json()["items"]]
    assert gap["id"] not in ids


def test_cross_project_not_applicable_prevented(api_client: TestClient) -> None:
    payload1, workspace_id1, project_id1, source_id1, headers1 = _project_with_source(api_client)
    data = _detect(api_client, project_id1, headers1)
    gap = next(f for f in data["items"] if f["kind"] == "gap")
    api_client.cookies.clear()
    payload2 = _register(api_client, "other2@example.com")
    headers2 = {CSRF_HEADER_NAME: payload2["csrf_token"]}
    r = api_client.post(
        f"/api/v1/scope-findings/{gap['id']}/resolve",
        json={"status": "not_applicable", "reason": "long enough reason"},
        headers=headers2,
    )
    assert r.status_code in {403, 404}


def test_audit_event_on_not_applicable(api_client: TestClient, db: Session) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)
    data = _detect(api_client, project_id, headers)
    gap = next(f for f in data["items"] if f["kind"] == "gap")
    api_client.post(
        f"/api/v1/scope-findings/{gap['id']}/resolve",
        json={"status": "not_applicable", "reason": "Not applicable to scope."},
        headers=headers,
    )
    db.expire_all()
    events = db.scalars(
        select(AuditEvent).where(AuditEvent.entity_id == uuid.UUID(gap["id"]))
    ).all()
    actions = {e.action for e in events}
    assert "finding_marked_not_applicable" in actions


def test_audit_event_on_importance_change(api_client: TestClient, db: Session) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)
    data = _detect(api_client, project_id, headers)
    gap = next(f for f in data["items"] if f["kind"] == "gap")
    api_client.patch(
        f"/api/v1/scope-findings/{gap['id']}/importance",
        json={"importance": "optional"},
        headers=headers,
    )
    db.expire_all()
    events = db.scalars(
        select(AuditEvent).where(AuditEvent.entity_id == uuid.UUID(gap["id"]))
    ).all()
    actions = {e.action for e in events}
    assert "finding_importance_changed" in actions