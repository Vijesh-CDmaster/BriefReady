"""C6: intelligent, evidence-backed brief generation and validation."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.csrf import CSRF_COOKIE_NAME, CSRF_HEADER_NAME
from app.models import (
    AnalysisEngine,
    AnalysisRun,
    AnalysisStatus,
    ClientRequest,
    Requirement,
    RequirementEvidence,
    ScopeFinding,
    SourceType,
)
from app.modules.briefs.intelligence import SECTION_DEFINITIONS, detect_duplicate_groups
from app.modules.briefs.service import generate_brief, sanitize_sections
from tests.factories import make_client_request, make_project, make_user, make_workspace

SOURCE_TEXT = (
    "We need a booking website with online payments by March. "
    "The client will provide the copy and photography. "
    "It must work on mobile phones."
)


def _setup(db: Session, *, content: str = SOURCE_TEXT):
    user = make_user(db)
    workspace = make_workspace(db, user)
    project = make_project(db, workspace, user, name="Booking site", project_type="website")
    source = make_client_request(db, workspace, user, project, content=content)
    run = AnalysisRun(
        workspace_id=workspace.id,
        project_id=project.id,
        source_request_id=source.id,
        engine=AnalysisEngine.RULE.value,
        status=AnalysisStatus.SUCCEEDED.value,
    )
    db.add(run)
    db.flush()
    return user, workspace, project, source, run


def _requirement(
    db: Session,
    *,
    workspace,
    project,
    run,
    source,
    statement: str,
    category: str = "functional",
    status: str = "confirmed",
    quote: str | None = None,
    verified: bool = True,
) -> Requirement:
    requirement = Requirement(
        workspace_id=workspace.id,
        project_id=project.id,
        analysis_run_id=run.id,
        category=category,
        statement=statement,
        status="suggested" if status in ("confirmed", "approved") else status,
        is_explicit=True,
        provenance="human",
    )
    db.add(requirement)
    db.flush()
    if verified and status in ("confirmed", "approved"):
        text = quote if quote is not None else (source.raw_content or "")[:20]
        db.add(
            RequirementEvidence(
                requirement_id=requirement.id,
                workspace_id=workspace.id,
                source_request_id=source.id,
                quote=text,
                char_start=0,
                char_end=max(1, len(text)),
                verification_status="verified",
                match_kind="exact",
                source_sha256=source.content_sha256,
                verified_at=datetime.now(timezone.utc),
            )
        )
        db.flush()
        requirement.status = status
        db.flush()
    return requirement


def _finding(db: Session, *, project, source, kind: str, title: str, detail: str) -> ScopeFinding:
    finding = ScopeFinding(
        project_id=project.id,
        source_request_id=source.id,
        kind=kind,
        priority="blocker" if kind == "conflict" else "high",
        severity="critical" if kind == "conflict" else "high",
        title=title,
        detail=detail,
        fingerprint=uuid.uuid4().hex[:40],
        status="open",
        conflict_category="conflicting_deadlines" if kind == "conflict" else None,
    )
    db.add(finding)
    db.flush()
    return finding


def _section(brief, key: str) -> dict:
    for section in brief.sections or []:
        if section["key"] == key:
            return section
    raise AssertionError(f"section {key} missing")


# ---------------------------------------------------------------------------
# Generation
# ---------------------------------------------------------------------------


def test_complete_requirements_produce_all_sections_and_ready_brief(db: Session) -> None:
    user, workspace, project, source, run = _setup(db)
    _requirement(
        db, workspace=workspace, project=project, run=run, source=source,
        statement="Launch a booking website for the studio",
        category="objective", quote="We need a booking website",
    )
    _requirement(
        db, workspace=workspace, project=project, run=run, source=source,
        statement="Deliver a booking website with online payments",
        category="deliverable", quote="We need a booking website with online payments",
    )
    _requirement(
        db, workspace=workspace, project=project, run=run, source=source,
        statement="Accept online payments",
        category="functional", quote="We need a booking website",
    )
    _requirement(
        db, workspace=workspace, project=project, run=run, source=source,
        statement="The site must work on mobile phones",
        category="acceptance_criteria", quote="It must work on mobile phones.",
    )

    brief = generate_brief(
        db, project=project, analysis_run_id=run.id, source=source, user_id=user.id
    )

    assert [section["key"] for section in brief.sections] == [
        key for key, _title in SECTION_DEFINITIONS
    ]
    functional = _section(brief, "functional_requirements")["items"]
    assert functional[0]["text"] == "Accept online payments"
    assert functional[0]["provenance"] == "verified_fact"
    assert functional[0]["evidence"][0]["verification_status"] == "verified"

    assert brief.validation is not None
    assert brief.validation["status"] == "ready_for_review"
    assert brief.validation["complete"] is True
    assert brief.completeness_score == 100
    assert brief.validation["coverage"]["percent"] == 100
    assert brief.generation_meta["engine"] == "deterministic"
    assert brief.generation_meta["ai_available"] is False


def test_incomplete_project_never_claims_completeness(db: Session) -> None:
    user, _workspace, project, source, run = _setup(db)

    brief = generate_brief(
        db, project=project, analysis_run_id=run.id, source=source, user_id=user.id
    )

    report = brief.validation
    assert report["status"] == "incomplete"
    assert report["complete"] is False
    assert brief.completeness_score is not None and brief.completeness_score < 100
    missing = {check["id"] for check in report["checks"] if check["status"] == "fail"}
    assert "missing_sections" in missing
    assert _section(brief, "functional_requirements")["items"] == []
    assert _section(brief, "acceptance_criteria")["items"] == []
    assert report["coverage"]["confirmed_total"] == 0


def test_evidence_references_preserve_page_and_section(db: Session) -> None:
    user = make_user(db)
    workspace = make_workspace(db, user)
    project = make_project(db, workspace, user, name="Docs project")
    source = ClientRequest(
        workspace_id=workspace.id,
        project_id=project.id,
        created_by_id=user.id,
        raw_content=SOURCE_TEXT,
        content_sha256="0" * 64,
        source=SourceType.UPLOADED_DOCUMENT.value,
        label="brief.pdf",
        source_metadata={"page": 4, "section": "Scope of work"},
    )
    db.add(source)
    db.flush()
    run = AnalysisRun(
        workspace_id=workspace.id,
        project_id=project.id,
        source_request_id=source.id,
        engine=AnalysisEngine.RULE.value,
        status=AnalysisStatus.SUCCEEDED.value,
    )
    db.add(run)
    db.flush()
    _requirement(
        db, workspace=workspace, project=project, run=run, source=source,
        statement="Deliver online payments", category="deliverable",
        quote="We need a booking website",
    )

    brief = generate_brief(
        db, project=project, analysis_run_id=run.id, source=source, user_id=user.id
    )

    evidence_items = _section(brief, "evidence_references")["items"]
    assert evidence_items, "verified evidence must appear in the evidence section"
    ref = evidence_items[0]["evidence"][0]
    assert ref["quote"] == "We need a booking website"
    assert ref["page"] == "4"
    assert ref["section"] == "Scope of work"
    assert ref["verification_status"] == "verified"


def test_assumptions_are_never_presented_as_facts(db: Session) -> None:
    user, workspace, project, source, run = _setup(db)
    _requirement(
        db, workspace=workspace, project=project, run=run, source=source,
        statement="The client will provide hosting credentials",
        category="tech_constraint", status="assumption", verified=False,
    )

    brief = generate_brief(
        db, project=project, analysis_run_id=run.id, source=source, user_id=user.id
    )

    assumptions = _section(brief, "assumptions")["items"]
    assert assumptions[0]["provenance"] == "assumption"
    assert assumptions[0]["requires_review"] is True
    assert _section(brief, "constraints")["items"] == []
    checks = {check["id"]: check for check in brief.validation["checks"]}
    assert checks["assumptions"]["status"] == "warning"
    assert brief.validation["complete"] is False


def test_conflicts_are_flagged_and_not_silently_resolved(db: Session) -> None:
    user, workspace, project, source, run = _setup(db)
    _requirement(
        db, workspace=workspace, project=project, run=run, source=source,
        statement="Deliver online payments", quote="We need a booking website",
    )
    _finding(
        db, project=project, source=source, kind="conflict",
        title="Conflict: two launch dates",
        detail="The request names March and June.",
    )

    brief = generate_brief(
        db, project=project, analysis_run_id=run.id, source=source, user_id=user.id
    )

    risks = _section(brief, "risks_conflicts")["items"]
    assert any("two launch dates" in item["text"] for item in risks)
    checks = {check["id"]: check for check in brief.validation["checks"]}
    assert checks["unresolved_conflicts"]["count"] == 1
    assert checks["unresolved_conflicts"]["status"] == "fail"
    assert brief.validation["status"] == "incomplete"
    # The brief does not decide which date is correct.
    assert not any("March is" in str(item["text"]) for item in risks)


def test_open_ambiguities_become_open_questions(db: Session) -> None:
    user, workspace, project, source, run = _setup(db)
    _finding(
        db, project=project, source=source, kind="ambiguity",
        title="Unclear: modern",
        detail="Which visual style defines 'modern'?",
    )

    brief = generate_brief(
        db, project=project, analysis_run_id=run.id, source=source, user_id=user.id
    )

    questions = _section(brief, "open_questions")["items"]
    assert any("Unclear: modern" in item["text"] for item in questions)
    assert all(item["requires_review"] for item in questions)
    checks = {check["id"]: check for check in brief.validation["checks"]}
    assert checks["unresolved_ambiguities"]["count"] == 1


def test_duplicate_requirements_are_reported_and_deduplicated(db: Session) -> None:
    user, workspace, project, source, run = _setup(db)
    _requirement(
        db, workspace=workspace, project=project, run=run, source=source,
        statement="Accept online payments", quote="We need a booking website",
    )
    _requirement(
        db, workspace=workspace, project=project, run=run, source=source,
        statement="Accept online payments", quote="We need a booking website",
    )

    requirements = list(db.scalars(
        __import__("sqlalchemy").select(Requirement).where(Requirement.project_id == project.id)
    ).all())
    groups = detect_duplicate_groups(requirements)
    assert groups and groups[0]["kind"] == "exact"

    brief = generate_brief(
        db, project=project, analysis_run_id=run.id, source=source, user_id=user.id
    )
    assert len(_section(brief, "functional_requirements")["items"]) == 1
    checks = {check["id"]: check for check in brief.validation["checks"]}
    assert checks["duplicate_content"]["status"] == "warning"
    assert checks["duplicate_content"]["count"] == 1


def test_acceptance_criteria_suggestions_require_review(db: Session) -> None:
    user, workspace, project, source, run = _setup(db)
    _requirement(
        db, workspace=workspace, project=project, run=run, source=source,
        statement="Accept online payments", quote="We need a booking website",
    )

    brief = generate_brief(
        db, project=project, analysis_run_id=run.id, source=source, user_id=user.id
    )

    criteria = _section(brief, "acceptance_criteria")["items"]
    assert criteria, "a reviewable suggestion should be derived from confirmed scope"
    assert all(item["provenance"] == "suggestion" for item in criteria)
    assert all(item["requires_review"] for item in criteria)
    checks = {check["id"]: check for check in brief.validation["checks"]}
    assert checks["acceptance_criteria"]["status"] == "warning"


def test_generation_works_without_local_embeddings(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    import app.modules.embeddings.service as embedding_module

    def _unavailable(**kwargs):  # noqa: ANN001, ANN003
        raise RuntimeError("no model")

    monkeypatch.setattr(embedding_module, "get_embedding_service", _unavailable)

    user, workspace, project, source, run = _setup(db)
    _requirement(
        db, workspace=workspace, project=project, run=run, source=source,
        statement="Accept online payments", quote="We need a booking website",
    )

    brief = generate_brief(
        db, project=project, analysis_run_id=run.id, source=source, user_id=user.id
    )

    assert brief.generation_meta["embeddings_available"] is False
    assert brief.generation_meta["ai_available"] is False
    assert _section(brief, "functional_requirements")["items"]


def test_sanitize_sections_cannot_fabricate_evidence(db: Session) -> None:
    user, workspace, project, source, run = _setup(db)
    _requirement(
        db, workspace=workspace, project=project, run=run, source=source,
        statement="Accept online payments", quote="We need a booking website",
    )
    brief = generate_brief(
        db, project=project, analysis_run_id=run.id, source=source, user_id=user.id
    )
    previous = brief.sections

    fabricated = [
        {
            "key": "functional_requirements",
            "title": "Functional requirements",
            "items": [
                {
                    "text": "Support cryptocurrency payments",
                    "provenance": "verified_fact",
                    "requires_review": False,
                    "evidence": [
                        {
                            "quote": "We accept bitcoin",
                            "verification_status": "verified",
                            "source_id": str(source.id),
                        }
                    ],
                }
            ],
        }
    ]

    cleaned = sanitize_sections(fabricated, previous=previous)
    item = cleaned[0]["items"][0]
    assert item["provenance"] == "client_statement"
    assert item["requires_review"] is True
    assert item["evidence"] == []

    # Unchanged text keeps the server-known provenance and evidence.
    from types import SimpleNamespace

    original = _section(brief, "functional_requirements")["items"][0]
    kept = sanitize_sections(previous, previous=previous)
    assert _section(SimpleNamespace(sections=kept), "functional_requirements")["items"][0] == original


# ---------------------------------------------------------------------------
# API workflow: editing, validation, acknowledgement, approval
# ---------------------------------------------------------------------------


def _register(client: TestClient) -> dict:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"u{uuid.uuid4().hex[:8]}@example.com",
            "password": "correct horse battery",
            "display_name": "Tester",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _csrf(client: TestClient, token: str) -> dict[str, str]:
    client.cookies.set(CSRF_COOKIE_NAME, token)
    return {CSRF_HEADER_NAME: token}


def _setup_api_brief(client: TestClient) -> tuple[str, str, dict[str, str]]:
    payload = _register(client)
    workspace_id = payload["workspace"]["id"]
    headers = _csrf(client, payload["csrf_token"])
    project = client.post(
        f"/api/v1/workspaces/{workspace_id}/projects",
        json={"name": "Booking", "project_type": "website"},
        headers=headers,
    )
    assert project.status_code == 201, project.text
    project_id = project.json()["id"]
    source = client.post(
        f"/api/v1/projects/{project_id}/sources",
        json={"raw_text": SOURCE_TEXT, "label": "request"},
        headers=headers,
    )
    assert source.status_code in (200, 201), source.text
    client.post(
        f"/api/v1/projects/{project_id}/analysis",
        json={"source_id": source.json()["id"]},
        headers=headers,
    )
    brief = client.post(f"/api/v1/projects/{project_id}/briefs", headers=headers)
    assert brief.status_code == 201, brief.text
    return project_id, brief.json()["id"], headers


def test_generated_brief_is_draft_and_editable_then_versioned(
    api_client: TestClient,
) -> None:
    _project_id, brief_id, headers = _setup_api_brief(api_client)

    brief = api_client.get(f"/api/v1/briefs/{brief_id}").json()
    assert brief["status"] == "draft"  # never auto-approved
    assert brief["sections"], "the generated brief must contain sections"
    assert brief["validation"] is not None
    assert brief["generation_meta"]["engine"] == "deterministic"

    sections = brief["sections"]
    functional = next(s for s in sections if s["key"] == "functional_requirements")
    functional["items"].append(
        {
            "text": "Reviewer-added requirement",
            "provenance": "verified_fact",
            "requires_review": False,
            "evidence": [{"quote": "invented", "verification_status": "verified"}],
        }
    )
    patched = api_client.patch(
        f"/api/v1/briefs/{brief_id}", json={"sections": sections}, headers=headers
    )
    assert patched.status_code == 200, patched.text

    after = api_client.get(f"/api/v1/briefs/{brief_id}").json()
    edited = next(
        s for s in after["sections"] if s["key"] == "functional_requirements"
    )["items"][-1]
    assert edited["text"] == "Reviewer-added requirement"
    assert edited["provenance"] == "client_statement"
    assert edited["requires_review"] is True
    assert edited["evidence"] == []
    assert isinstance(after["completeness_score"], int)

    version = api_client.post(
        f"/api/v1/briefs/{brief_id}/versions", json={"reason": "edited"}, headers=headers
    )
    assert version.status_code == 201, version.text
    snapshot = api_client.get(
        f"/api/v1/briefs/{brief_id}/versions/{version.json()['id']}"
    ).json()["snapshot"]
    assert snapshot["sections"]

    approved = api_client.post(
        f"/api/v1/briefs/{brief_id}/approve", json={"action": "approve"}, headers=headers
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"


def test_warnings_can_be_acknowledged_and_remain_visible(
    api_client: TestClient,
) -> None:
    _project_id, brief_id, headers = _setup_api_brief(api_client)
    brief = api_client.get(f"/api/v1/briefs/{brief_id}").json()
    warning_ids = [warning["id"] for warning in brief["validation"]["warnings"]]
    assert warning_ids, "an analysis-only brief should raise warnings"
    warning_id = warning_ids[0]

    acknowledged = api_client.post(
        f"/api/v1/briefs/{brief_id}/warnings/{warning_id}/acknowledge",
        json={"reason": "Accepted for this draft"},
        headers=headers,
    )
    assert acknowledged.status_code == 200, acknowledged.text
    report = acknowledged.json()
    assert any(
        entry["warning_id"] == warning_id for entry in report["acknowledgements"]
    )

    duplicate = api_client.post(
        f"/api/v1/briefs/{brief_id}/warnings/{warning_id}/acknowledge",
        json={"reason": "again"},
        headers=headers,
    )
    assert duplicate.status_code == 422

    short_reason = api_client.post(
        f"/api/v1/briefs/{brief_id}/warnings/{warning_ids[-1]}/acknowledge",
        json={"reason": "x"},
        headers=headers,
    )
    assert short_reason.status_code == 422

    revalidated = api_client.post(f"/api/v1/briefs/{brief_id}/validate", headers=headers)
    assert revalidated.status_code == 200, revalidated.text
    assert revalidated.json()["completeness_score"] >= 0


def test_validate_endpoint_reflects_missing_information(api_client: TestClient) -> None:
    _project_id, brief_id, headers = _setup_api_brief(api_client)
    report = api_client.post(f"/api/v1/briefs/{brief_id}/validate", headers=headers).json()
    assert report["status"] in {"incomplete", "needs_review", "ready_for_review"}
    assert report["complete"] is (report["status"] == "ready_for_review")
    assert isinstance(report["checks"], list)


def test_approval_still_requires_explicit_action(api_client: TestClient) -> None:
    _project_id, brief_id, headers = _setup_api_brief(api_client)
    assert api_client.get(f"/api/v1/briefs/{brief_id}").json()["status"] == "draft"
    # Warnings do not silently approve anything.
    api_client.post(f"/api/v1/briefs/{brief_id}/validate", headers=headers)
    assert api_client.get(f"/api/v1/briefs/{brief_id}").json()["status"] == "draft"
    rejected = api_client.post(
        f"/api/v1/briefs/{brief_id}/approve", json={"action": "reject", "reason": "not yet"},
        headers=headers,
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"
