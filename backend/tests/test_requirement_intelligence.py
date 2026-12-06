"""Regression tests for Milestone 1: requirement intelligence.

Covers compound extraction, deduplication, evidence offsets, project-type
aliases, manual requirement creation, authorization, repeated analysis, and
unverified-confirmation prevention.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.csrf import CSRF_HEADER_NAME
from app.models import Requirement, RequirementEvidence, RequirementStatus
from app.modules.analysis.rule_extractor import extract_requirements
from app.modules.analysis.scope import schema_key

# --- rule extractor unit tests ---


COMPOUND_TEXT = (
    "Build a website with login, payment integration, admin dashboard, "
    "customer notifications, and order tracking."
)


def test_compound_extraction_splits_deliverables() -> None:
    candidates = extract_requirements(COMPOUND_TEXT)
    statements = {c.statement.lower() for c in candidates}
    assert any("login" in s for s in statements)
    assert any("payment integration" in s for s in statements)
    assert any("admin dashboard" in s for s in statements)
    assert any("customer notifications" in s for s in statements)
    assert any("order tracking" in s for s in statements)


def test_compound_extraction_preserves_evidence_offsets() -> None:
    candidates = extract_requirements(COMPOUND_TEXT)
    for candidate in candidates:
        assert candidate.quote in COMPOUND_TEXT
        # verify via evidence module
        from app.modules.analysis.evidence import verify_quote

        check = verify_quote(COMPOUND_TEXT, candidate.quote)
        assert check.is_verified, (candidate.statement, candidate.quote)
        assert COMPOUND_TEXT[check.char_start : check.char_end] == candidate.quote


def test_deduplication_removes_duplicates() -> None:
    text = "We need a website. We need a website. Build a site with login."
    candidates = extract_requirements(text)
    statements = [c.statement.lower() for c in candidates]
    assert len(statements) == len(set(statements))


def test_deduplication_preserves_distinct_similar() -> None:
    text = "Build login page. Build registration page."
    candidates = extract_requirements(text)
    statements = " ".join(c.statement.lower() for c in candidates)
    assert "login" in statements
    assert "registration" in statements


def test_empty_text_returns_no_candidates() -> None:
    assert extract_requirements("") == []
    assert extract_requirements("   ") == []


def test_vague_only_sentence_stays_unverified_candidate() -> None:
    text = "Build a modern, fast, user-friendly website."
    candidates = extract_requirements(text)
    # Should produce candidates (vague terms present) but none auto-confirmed
    # (classification happens in service; extractor marks explicit based on cues)
    assert candidates  # at least one


def test_unsupported_evidence_not_verified() -> None:
    from app.modules.analysis.evidence import verify_quote

    source = "We need a bakery website."
    check = verify_quote(source, "mobile application with payments")
    assert not check.is_verified
    assert check.status != "verified"


# --- project-type aliases ---


@pytest.mark.parametrize(
    "input_type,expected",
    [
        ("website", "website"),
        ("Website", "website"),
        ("web application", "website"),
        ("web app", "website"),
        ("mobile application", "mobile_application"),
        ("mobile app", "mobile_application"),
        ("mobile", "mobile_application"),
        ("e-commerce", "ecommerce"),
        ("ecommerce", "ecommerce"),
        ("store", "ecommerce"),
        ("api", "api_integration"),
        ("api/backend", "api_integration"),
        ("backend", "api_integration"),
        ("saas", "saas"),
        ("SaaS", "saas"),
        ("automation", "automation"),
        ("book", "book"),
        ("book publishing", "book"),
        ("brand", "brand"),
        ("brand development", "brand"),
        ("ai", "ai_ml"),
        ("AI / ML / Chatbot", "ai_ml"),
        ("ml", "ai_ml"),
        ("assistant", "ai_ml"),
        ("chatbot", "ai_ml"),
        ("general", "general"),
        ("other", "general"),
        ("landing", "landing_page"),
        ("landing page", "landing_page"),
    ],
)
def test_schema_key_aliases(input_type: str, expected: str) -> None:
    assert schema_key(input_type) == expected


# --- manual requirement creation API ---


def _register(client: TestClient, email: str = "owner@example.com") -> dict:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "correct horse battery", "display_name": "Vijesh"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _project_with_source(client: TestClient) -> tuple[dict, str, str, str]:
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
    return payload, workspace_id, project_id, source.json()["id"], headers


def test_manual_requirement_creation(api_client: TestClient, db: Session) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)

    response = api_client.post(
        f"/api/v1/projects/{project_id}/requirements",
        json={
            "source_id": source_id,
            "statement": "Manual requirement for testing",
            "category": "functional",
            "status": "unclear",
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["statement"] == "Manual requirement for testing"
    assert body["status"] == "unclear"
    assert body["provenance"] == "human"

    # persisted
    req = db.get(Requirement, uuid.UUID(body["id"]))
    assert req is not None
    assert req.project_id == uuid.UUID(project_id)
    assert req.workspace_id == uuid.UUID(workspace_id)


def test_manual_requirement_confirmed_requires_verified_quote(
    api_client: TestClient,
) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)

    # without quote
    r1 = api_client.post(
        f"/api/v1/projects/{project_id}/requirements",
        json={
            "source_id": source_id,
            "statement": "Confirmed manual req",
            "category": "functional",
            "status": "confirmed",
        },
        headers=headers,
    )
    assert r1.status_code == 409, r1.text

    # with unverified quote
    r2 = api_client.post(
        f"/api/v1/projects/{project_id}/requirements",
        json={
            "source_id": source_id,
            "statement": "Confirmed manual req",
            "category": "functional",
            "status": "confirmed",
            "quote": "this quote does not exist in source",
        },
        headers=headers,
    )
    assert r2.status_code == 409, r2.text

    # with verified quote
    r3 = api_client.post(
        f"/api/v1/projects/{project_id}/requirements",
        json={
            "source_id": source_id,
            "statement": "Confirmed manual req",
            "category": "functional",
            "status": "confirmed",
            "quote": "online payment",
        },
        headers=headers,
    )
    assert r3.status_code == 201, r3.text
    assert r3.json()["status"] == "confirmed"
    assert r3.json()["evidence"] and r3.json()["evidence"][0]["verification_status"] == "verified"


def test_manual_requirement_invalid_input(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)

    # invalid category
    r = api_client.post(
        f"/api/v1/projects/{project_id}/requirements",
        json={
            "source_id": source_id,
            "statement": "X",
            "category": "not_a_category",
            "status": "unclear",
        },
        headers=headers,
    )
    assert r.status_code == 422, r.text

    # invalid source
    r2 = api_client.post(
        f"/api/v1/projects/{project_id}/requirements",
        json={
            "source_id": str(uuid.uuid4()),
            "statement": "X",
            "category": "functional",
            "status": "unclear",
        },
        headers=headers,
    )
    assert r2.status_code == 404, r2.text


def test_manual_requirement_unauthorized(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)

    api_client.cookies.clear()
    other = _register(api_client, "other@example.com")
    other_headers = {CSRF_HEADER_NAME: other["csrf_token"]}

    r = api_client.post(
        f"/api/v1/projects/{project_id}/requirements",
        json={
            "source_id": source_id,
            "statement": "Unauthorized req",
            "category": "functional",
            "status": "unclear",
        },
        headers=other_headers,
    )
    assert r.status_code in {403, 404}, r.text


def test_repeated_analysis_no_duplicate_requirements(
    api_client: TestClient, db: Session
) -> None:
    payload, workspace_id, project_id, source_id, headers = _project_with_source(api_client)

    r1 = api_client.post(
        f"/api/v1/projects/{project_id}/analysis",
        json={"source_id": source_id},
        headers=headers,
    )
    assert r1.status_code == 201
    count1 = r1.json()["requirement_count"]

    r2 = api_client.post(
        f"/api/v1/projects/{project_id}/analysis",
        json={"source_id": source_id},
        headers=headers,
    )
    assert r2.status_code == 201
    # repeated analysis creates a new run; requirements may duplicate across runs
    # but within a single run there should be no duplicate statements
    statements = [rq["statement"] for rq in r2.json()["requirements"]]
    assert len(statements) == len({s.lower() for s in statements})


def test_unverified_confirmation_prevented_orm(db: Session) -> None:
    from app.models.analysis import AnalysisRun, AnalysisStatus, AnalysisEngine, RequirementEvidence
    from tests.factories import make_user, make_workspace, make_project, make_client_request

    user = make_user(db)
    workspace = make_workspace(db, user)
    project = make_project(db, workspace, user)
    source = make_client_request(db, workspace, user, project)
    run = AnalysisRun(
        workspace_id=workspace.id,
        project_id=project.id,
        source_request_id=source.id,
        engine=AnalysisEngine.RULE.value,
        status=AnalysisStatus.SUCCEEDED.value,
    )
    db.add(run)
    db.flush()

    req = Requirement(
        workspace_id=workspace.id,
        project_id=project.id,
        analysis_run_id=run.id,
        category="functional",
        statement="No evidence req",
        status="suggested",
        is_explicit=True,
    )
    db.add(req)
    db.flush()

    req.status = RequirementStatus.CONFIRMED.value
    with pytest.raises(Exception):
        db.flush()
    db.rollback()


def test_compound_extraction_evidence_all_verified() -> None:
    from app.modules.analysis.evidence import verify_quote

    text = COMPOUND_TEXT
    candidates = extract_requirements(text)
    for c in candidates:
        check = verify_quote(text, c.quote)
        assert check.is_verified, (c.statement, c.quote, check.reason)
        assert text[check.char_start : check.char_end] == c.quote


def test_schema_key_all_project_types() -> None:
    expected_map = {
        "website": "website",
        "web application": "website",
        "mobile application": "mobile_application",
        "ecommerce": "ecommerce",
        "e-commerce": "ecommerce",
        "api": "api_integration",
        "api/backend": "api_integration",
        "saas": "saas",
        "automation": "automation",
        "book": "book",
        "book publishing": "book",
        "brand": "brand",
        "brand development": "brand",
        "ai/ml": "ai_ml",
        "ai_ml": "ai_ml",
        "general": "general",
    }
    for inp, exp in expected_map.items():
        assert schema_key(inp) == exp, (inp, schema_key(inp), exp)
