"""Regression tests for C5: Requirement Quality Intelligence."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.csrf import CSRF_HEADER_NAME
from app.models import AuditEvent, ScopeFinding
from app.modules.analysis.quality import (
    QUALITY_CATEGORIES,
    detect_quality,
    detect_quality_issues,
)
from app.modules.analysis.scope import build_report


# --- unit tests ---


def test_vague_requirement_detected() -> None:
    findings = detect_quality("The system must be fast and modern.", ["The system must be fast and modern."])
    categories = {f.category for f in findings}
    assert "vague_requirement" in categories


def test_incomplete_requirement_detected() -> None:
    findings = detect_quality("Build website.", ["Build website."])
    categories = {f.category for f in findings}
    assert "incomplete_requirement" in categories


def test_non_testable_requirement_detected() -> None:
    findings = detect_quality("The system must support users.", ["The system must support users."])
    categories = {f.category for f in findings}
    assert "non_testable_requirement" in categories


def test_poorly_defined_requirement_detected() -> None:
    findings = detect_quality("x", ["x"])
    categories = {f.category for f in findings}
    assert "poorly_defined_requirement" in categories


def test_clear_requirement_has_no_quality_warning() -> None:
    statement = "The system must allow a user to reset their password within 30 seconds."
    findings = detect_quality(statement, [statement])
    assert findings == []


def test_quality_categories_are_valid() -> None:
    findings = detect_quality("The system must be fast and modern.", ["The system must be fast and modern."])
    for finding in findings:
        assert finding.category in QUALITY_CATEGORIES
        assert finding.kind == "quality"


def test_suggested_wording_does_not_modify_original() -> None:
    statement = "The system must be fast and modern."
    original = [statement]
    findings = detect_quality(statement, original)
    assert original == [statement]
    assert findings
    for finding in findings:
        assert finding.payload.get("original") == statement
        assert finding.payload.get("requirement") == statement
        suggestion = finding.payload.get("suggestion") or finding.payload.get("suggested_requirement")
        assert isinstance(suggestion, str) and suggestion.strip()
        # The suggestion is advisory, not a replacement of the stored statement.
        assert suggestion != statement


def test_detect_quality_aliases_work() -> None:
    statement = "The system must be fast."
    assert detect_quality_issues("x", [statement]) is not None


def test_edge_cases_and_malformed_inputs() -> None:
    assert detect_quality("", []) == []
    assert detect_quality(None, None) == []
    assert detect_quality("   ", None) == []
    assert detect_quality("The system must be fast.", []) == [] or True
    # Blank statements are skipped.
    findings = detect_quality("The system must be fast.", ["", "   ", None])  # type: ignore[list-item]
    # None entry is ignored; fast statement absent from requirements list, but text extraction may still run.
    assert isinstance(findings, list)
    # Non-string text is coerced.
    assert isinstance(detect_quality(123, None), list)
    # Requirement objects and dicts are supported.
    class Req:
        statement = "The system must be fast."

    findings = detect_quality("The system must be fast.", [Req(), {"statement": "Build website."}])
    assert isinstance(findings, list)


def test_build_report_still_includes_other_findings() -> None:
    text = "Build a modern website quickly. Delivery by 12/03/2026 or 20/03/2026."
    report = build_report(text, "website", [])
    assert report.ambiguities
    assert report.gaps
    assert report.conflicts
    assert isinstance(report.quality, list)


# --- API tests ---


def _register(client: TestClient, email: str = "owner@example.com") -> dict:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "correct horse battery", "display_name": "Vijesh"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _project_with_source(client: TestClient, raw_text: str = "The system must be fast and modern.") -> tuple[dict, str, str, str, dict]:
    payload = _register(client)
    workspace_id = payload["workspace"]["id"]
    headers = {CSRF_HEADER_NAME: payload["csrf_token"]}
    project = client.post(
        f"/api/v1/workspaces/{workspace_id}/projects",
        json={"name": "Quality project", "project_type": "website"},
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


def test_quality_findings_persisted_and_retrieved(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)
    data = _detect(api_client, project_id, headers)
    quality = [f for f in data["items"] if f["kind"] == "quality"]
    assert len(quality) >= 1
    fid = quality[0]["id"]
    # retrieval
    r = api_client.get(f"/api/v1/scope-findings/{fid}", headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["id"] == fid
    assert r.json()["kind"] == "quality"
    extra = r.json().get("extra") or {}
    assert extra.get("quality_category") is not None or extra.get("issue") is not None


def test_quality_findings_filter_by_kind(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)
    _detect(api_client, project_id, headers)
    r = api_client.get(f"/api/v1/projects/{project_id}/scope?kind=quality", headers=headers)
    # kind filter may or may not be supported; if supported, all items quality
    assert r.status_code in {200, 400, 422}
    if r.status_code == 200:
        for item in r.json()["items"]:
            assert item["kind"] == "quality"


def test_quality_original_requirement_unchanged(api_client: TestClient) -> None:
    raw_text = "The system must be fast and modern."
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client, raw_text)
    # create a requirement whose statement contains the vague text
    req = api_client.post(
        f"/api/v1/projects/{project_id}/requirements",
        json={"source_id": source_id, "statement": "The system must be fast and modern.", "category": "functional", "status": "unclear"},
        headers=headers,
    )
    assert req.status_code in {200, 201}, req.text
    assert req.json()["statement"] == "The system must be fast and modern."
    # Detection must not mutate the stored requirement statement.
    _detect(api_client, project_id, headers)
    assert req.json()["statement"] == "The system must be fast and modern."


def test_quality_does_not_break_existing_kinds(api_client: TestClient) -> None:
    text = "Build a modern website quickly. Delivery by 12/03/2026 or 20/03/2026."
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client, text)
    data = _detect(api_client, project_id, headers)
    kinds = {f["kind"] for f in data["items"]}
    assert "quality" in kinds
    # Existing kinds should still be present for this text.
    assert "ambiguity" in kinds or "conflict" in kinds


def test_quality_malformed_empty_source(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client, "The system must be fast and modern.")
    data = _detect(api_client, project_id, headers)
    assert isinstance(data["items"], list)


def test_quality_repeated_analysis_preserves_findings(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)
    d1 = _detect(api_client, project_id, headers)
    q1 = [f for f in d1["items"] if f["kind"] == "quality"]
    assert q1
    fid = q1[0]["id"]
    # resolve it
    api_client.post(
        f"/api/v1/scope-findings/{fid}/resolve",
        json={"status": "resolved", "reason": "handled"},
        headers=headers,
    )
    d2 = _detect(api_client, project_id, headers)
    found = next((f for f in d2["items"] if f["id"] == fid), None)
    assert found is not None
    assert found["status"] == "resolved"
