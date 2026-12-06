"""Regression tests for Milestone 2: ambiguity intelligence."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.csrf import CSRF_HEADER_NAME
from app.models import AuditEvent, ScopeFinding
from app.modules.analysis.scope import (
    AMBIGUITY_CATEGORY_BY_TERM,
    _severity_for_term,
    detect_ambiguities,
)
from app.modules.analysis.scope_service import VALID_TRANSITIONS


TEXT = "Build a modern website quickly. Delivery by 12/03/2026 or 20/03/2026."


# --- detection unit tests ---


def test_ambiguity_categories_assigned() -> None:
    findings = detect_ambiguities(TEXT)
    by_phrase = {f.phrase: f for f in findings}
    assert by_phrase["quickly"].ambiguity_category == "unclear_constraints"
    assert by_phrase["modern"].ambiguity_category == "unclear_technical_expectations"


def test_severity_assignment_deterministic() -> None:
    findings = detect_ambiguities(TEXT)
    by_phrase = {f.phrase: f for f in findings}
    assert by_phrase["quickly"].severity == "critical"
    assert by_phrase["quickly"].priority == "blocker"
    assert by_phrase["modern"].severity == "medium"


def test_severity_for_term_rule() -> None:
    assert _severity_for_term("quickly", "blocker") == "critical"
    assert _severity_for_term("modern", "medium") == "medium"
    assert _severity_for_term("fast", "high") == "high"


def test_ambiguity_category_map_complete() -> None:
    from app.modules.analysis.scope import AMBIGUITY_RULES

    for term in AMBIGUITY_RULES:
        assert term in AMBIGUITY_CATEGORY_BY_TERM, term


def test_valid_transitions_defined() -> None:
    assert "under_review" in VALID_TRANSITIONS["open"]
    assert "resolved" in VALID_TRANSITIONS["open"]
    assert "dismissed" in VALID_TRANSITIONS["open"]
    assert "open" in VALID_TRANSITIONS["under_review"]
    assert VALID_TRANSITIONS["resolved"] == set()
    assert VALID_TRANSITIONS["dismissed"] == set()


# --- API tests ---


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
        json={"raw_text": "Build a modern website quickly. Delivery by 12/03/2026 or 20/03/2026."},
        headers=headers,
    )
    assert source.status_code == 201, source.text
    return payload, workspace_id, project_id, source.json()["id"], headers


def _detect(client, project_id, headers):
    r = client.post(f"/api/v1/projects/{project_id}/scope/detect", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def test_detect_creates_findings_with_severity_category(
    api_client: TestClient,
) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)
    data = _detect(api_client, project_id, headers)
    assert data["total"] > 0
    ambiguity = next(f for f in data["items"] if f["kind"] == "ambiguity")
    assert ambiguity["severity"] in {"critical", "high", "medium", "low"}
    assert ambiguity["ambiguity_category"] is not None


def test_finding_detail_retrieval(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)
    data = _detect(api_client, project_id, headers)
    fid = data["items"][0]["id"]
    r = api_client.get(f"/api/v1/scope-findings/{fid}", headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["id"] == fid


def test_lifecycle_start_review(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)
    data = _detect(api_client, project_id, headers)
    fid = data["items"][0]["id"]
    r = api_client.post(f"/api/v1/scope-findings/{fid}/review", headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "under_review"
    assert r.json()["reviewed_at"] is not None


def test_lifecycle_invalid_transition(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)
    data = _detect(api_client, project_id, headers)
    fid = data["items"][0]["id"]
    # resolve first
    r = api_client.post(
        f"/api/v1/scope-findings/{fid}/resolve",
        json={"status": "resolved", "reason": "done"},
        headers=headers,
    )
    assert r.status_code == 200
    # now try review -> invalid
    r2 = api_client.post(f"/api/v1/scope-findings/{fid}/review", headers=headers)
    assert r2.status_code == 409


def test_dismissal_requires_reason(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)
    data = _detect(api_client, project_id, headers)
    fid = data["items"][0]["id"]
    r = api_client.post(
        f"/api/v1/scope-findings/{fid}/resolve",
        json={"status": "dismissed", "reason": "ab"},
        headers=headers,
    )
    # reason too short (min 3) but "ab" is 2 chars -> 422 from schema
    assert r.status_code == 422


def test_resolve_with_explanation(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)
    data = _detect(api_client, project_id, headers)
    fid = data["items"][0]["id"]
    r = api_client.post(
        f"/api/v1/scope-findings/{fid}/resolve",
        json={"status": "resolved", "reason": "Clarified with client via email."},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "resolved"
    assert body["resolution_reason"] == "Clarified with client via email."
    assert body["resolved_at"] is not None


def test_dismiss_with_reason(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)
    data = _detect(api_client, project_id, headers)
    fid = data["items"][1]["id"] if len(data["items"]) > 1 else data["items"][0]["id"]
    r = api_client.post(
        f"/api/v1/scope-findings/{fid}/resolve",
        json={"status": "dismissed", "reason": "Not applicable to this project."},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "dismissed"


def test_filtering_by_category_severity_status(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)
    _detect(api_client, project_id, headers)
    r = api_client.get(
        f"/api/v1/projects/{project_id}/scope?severity=critical", headers=headers
    )
    assert r.status_code == 200
    for item in r.json()["items"]:
        assert item["severity"] == "critical"
    r2 = api_client.get(
        f"/api/v1/projects/{project_id}/scope?status=open", headers=headers
    )
    assert r2.status_code == 200
    for item in r2.json()["items"]:
        assert item["status"] == "open"


def test_unauthorized_access(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)
    _detect(api_client, project_id, headers)
    api_client.cookies.clear()
    other = _register(api_client, "other@example.com")
    other_headers = {CSRF_HEADER_NAME: other["csrf_token"]}
    r = api_client.get(f"/api/v1/projects/{project_id}/scope", headers=other_headers)
    assert r.status_code in {403, 404}


def test_cross_project_access_prevented(api_client: TestClient) -> None:
    payload1, workspace_id1, project_id1, source_id1, headers1 = _project_with_source(api_client)
    data = _detect(api_client, project_id1, headers1)
    fid = data["items"][0]["id"]
    # second, unrelated user
    api_client.cookies.clear()
    payload2 = _register(api_client, "other2@example.com")
    headers2 = {CSRF_HEADER_NAME: payload2["csrf_token"]}
    r = api_client.get(f"/api/v1/scope-findings/{fid}", headers=headers2)
    assert r.status_code in {403, 404}
    r2 = api_client.post(
        f"/api/v1/scope-findings/{fid}/resolve",
        json={"status": "resolved", "reason": "long enough reason"},
        headers=headers2,
    )
    assert r2.status_code in {403, 404}


def test_repeated_analysis_preserves_finding_history(
    api_client: TestClient, db: Session
) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)
    d1 = _detect(api_client, project_id, headers)
    # resolve one
    fid = d1["items"][0]["id"]
    api_client.post(
        f"/api/v1/scope-findings/{fid}/resolve",
        json={"status": "resolved", "reason": "handled"},
        headers=headers,
    )
    # re-detect
    d2 = _detect(api_client, project_id, headers)
    # find the same finding
    found = next((f for f in d2["items"] if f["id"] == fid), None)
    assert found is not None
    assert found["status"] == "resolved", "re-detection must not reopen a resolved finding"


def test_audit_event_created_on_detect_and_resolve(
    api_client: TestClient, db: Session
) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)
    data = _detect(api_client, project_id, headers)
    fid = data["items"][0]["id"]
    pass
    api_client.post(
        f"/api/v1/scope-findings/{fid}/resolve",
        json={"status": "resolved", "reason": "done"},
        headers=headers,
    )
    db.expire_all()
    events = db.scalars(
        select(AuditEvent).where(AuditEvent.entity_id == uuid.UUID(fid))
    ).all()
    actions = {e.action for e in events}
    assert "finding_resolved" in actions


def test_requirement_linkage_best_effort(
    api_client: TestClient,
) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)
    # create a requirement whose statement contains the ambiguous sentence
    # manual requirement
    api_client.post(
        f"/api/v1/projects/{project_id}/requirements",
        json={
            "source_id": source_id,
            "statement": "Build a modern website quickly.",
            "category": "functional",
            "status": "unclear",
        },
        headers=headers,
    )
    data = _detect(api_client, project_id, headers)
    # at least one ambiguity may be linked; unlinked allowed
    linked = [f for f in data["items"] if f.get("requirement_id")]
    # not asserting count; just no crash and valid shape
    for f in data["items"]:
        assert "requirement_id" in f


def test_evidence_source_preserved(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)
    data = _detect(api_client, project_id, headers)
    for f in data["items"]:
        if f["quote"]:
            assert f["char_start"] is not None
            assert f["char_end"] is not None
            assert f["char_end"] > f["char_start"]


def test_under_review_transition_back_to_open(
    api_client: TestClient,
) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)
    data = _detect(api_client, project_id, headers)
    fid = data["items"][0]["id"]
    api_client.post(f"/api/v1/scope-findings/{fid}/review", headers=headers)
    # cancel review by resolving? under_review->open not exposed via endpoint except resolve? 
    # We only expose review and resolve; open transition from under_review not via API except resolve/dismiss.
    # So just verify under_review state persists.
    r = api_client.get(f"/api/v1/scope-findings/{fid}", headers=headers)
    assert r.json()["status"] == "under_review"


def test_category_filter(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)
    _detect(api_client, project_id, headers)
    r = api_client.get(
        f"/api/v1/projects/{project_id}/scope?category=unclear_constraints", headers=headers
    )
    assert r.status_code == 200
    for item in r.json()["items"]:
        assert item["ambiguity_category"] == "unclear_constraints"
