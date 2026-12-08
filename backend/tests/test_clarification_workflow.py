"""C7: intelligent clarification generation and the client review workflow."""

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
    RequirementDependency,
    RequirementEvidence,
    ScopeFinding,
)
from app.modules.briefs.questions import generate_questions
from tests.factories import make_client_request, make_project, make_user, make_workspace

SOURCE_TEXT = (
    "We need a modern booking website with online payments by March. "
    "Launch by June instead. The budget is 50000 and also 80000. "
    "It should be fast and simple."
)


# ---------------------------------------------------------------------------
# Service-level generation
# ---------------------------------------------------------------------------


def _setup(db: Session):
    user = make_user(db)
    workspace = make_workspace(db, user)
    project = make_project(db, workspace, user, name="Booking", project_type="website")
    source = make_client_request(db, workspace, user, project, content=SOURCE_TEXT)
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


def _requirement(db, *, workspace, project, run, source, statement, category="functional", status="suggested"):
    # Insert with a non-committing status: confirmed requires verified evidence.
    requirement = Requirement(
        workspace_id=workspace.id,
        project_id=project.id,
        analysis_run_id=run.id,
        category=category,
        statement=statement,
        status="suggested",
        is_explicit=True,
        provenance="rule",
    )
    db.add(requirement)
    db.flush()
    if status != "confirmed":
        requirement.status = status
        db.flush()
        return requirement
    if status == "confirmed":
        quote = (source.raw_content or "")[:20]
        db.add(
            RequirementEvidence(
                requirement_id=requirement.id,
                workspace_id=workspace.id,
                source_request_id=source.id,
                quote=quote,
                char_start=0,
                char_end=len(quote),
                verification_status="verified",
                match_kind="exact",
                source_sha256=source.content_sha256,
                verified_at=datetime.now(timezone.utc),
            )
        )
        db.flush()
        requirement.status = "confirmed"
        db.flush()
    return requirement


def _finding(db, *, project, source, kind, title, detail, priority="high", extra=None):
    finding = ScopeFinding(
        project_id=project.id,
        source_request_id=source.id,
        kind=kind,
        priority=priority,
        severity="high",
        title=title,
        detail=detail,
        fingerprint=uuid.uuid4().hex[:40],
        status="open",
        extra=extra,
    )
    db.add(finding)
    db.flush()
    return finding


def _keys(questions) -> set[str]:
    return {question.source_key.split(":")[0] for question in questions if question.source_key}


def test_questions_generated_for_every_finding_type(db: Session) -> None:
    user, workspace, project, source, run = _setup(db)
    _finding(db, project=project, source=source, kind="ambiguity", title="Unclear: modern", detail="Define modern.", extra={"phrase": "modern", "suggestion": "Which references?"})
    _finding(db, project=project, source=source, kind="gap", title="Missing decision: Budget", detail="No budget was given.")
    _finding(db, project=project, source=source, kind="conflict", title="Conflict: deadlines", detail="March and June.", priority="blocker")
    _finding(db, project=project, source=source, kind="quality", title="Quality: requirement", detail="Not testable.", priority="medium")
    _requirement(db, workspace=workspace, project=project, run=run, source=source, statement="Use a CDN", status="assumption")
    _requirement(db, workspace=workspace, project=project, run=run, source=source, statement="Accept online payments", status="confirmed")
    _requirement(db, workspace=workspace, project=project, run=run, source=source, statement="Support bookings", category="feature")

    first = _requirement(db, workspace=workspace, project=project, run=run, source=source, statement="Admins can export bookings", status="confirmed")
    second = _requirement(db, workspace=workspace, project=project, run=run, source=source, statement="Exports are emailed to the client")
    db.add(
        RequirementDependency(
            workspace_id=workspace.id,
            project_id=project.id,
            source_requirement_id=first.id,
            target_requirement_id=second.id,
            dependency_type="depends_on",
            status="suggested",
            explanation="Export depends on the email integration.",
            is_system_suggested=True,
        )
    )
    db.flush()

    questions = generate_questions(db, project=project, analysis_run_id=run.id, created_by_id=user.id)

    kinds = _keys(questions)
    assert {"finding", "assumption", "dependency", "acceptance"} <= kinds
    # One question per finding, and never two questions for the same requirement.
    assert len([q for q in questions if q.finding_id is not None]) == 4
    assert len({q.source_key for q in questions}) == len(questions)
    assert len(questions) >= 7
    for question in questions:
        assert question.why_clarification
        assert question.impact_if_unanswered
        assert question.priority in {"blocker", "high", "medium", "low"}
        assert question.status == "draft"
        assert question.source_key
    conflict = next(q for q in questions if (q.source_key or "").startswith("finding:") and q.finding_id)
    assert conflict.priority in {"blocker", "high", "medium", "low"}
    ambiguity = [q for q in questions if q.finding_id is not None]
    assert any("modern" in q.question.lower() or "modern" in (q.why_clarification or "").lower() for q in ambiguity)


def test_generation_is_idempotent_and_skips_closed_questions(db: Session) -> None:
    user, _workspace, project, source, run = _setup(db)
    _finding(db, project=project, source=source, kind="ambiguity", title="Unclear: simple", detail="Define simple.")

    first = generate_questions(db, project=project, analysis_run_id=run.id, created_by_id=user.id)
    assert len(first) == 1
    second = generate_questions(db, project=project, analysis_run_id=run.id, created_by_id=user.id)
    assert second == []

    first[0].status = "closed"
    db.flush()
    third = generate_questions(db, project=project, analysis_run_id=run.id, created_by_id=user.id)
    assert len(third) == 1
    assert third[0].source_key == first[0].source_key


def test_question_links_to_requirement_evidence(db: Session) -> None:
    user, workspace, project, source, run = _setup(db)
    requirement = _requirement(
        db, workspace=workspace, project=project, run=run, source=source,
        statement="Accept online payments", status="confirmed",
    )
    requirement.status = "unclear"
    db.flush()

    questions = generate_questions(db, project=project, analysis_run_id=run.id, created_by_id=user.id)
    linked = next(q for q in questions if q.requirement_id == requirement.id)
    assert linked.source_request_id == source.id
    assert linked.source_key == f"requirement:{requirement.id}"


# ---------------------------------------------------------------------------
# API workflow
# ---------------------------------------------------------------------------


def _register(client: TestClient) -> dict:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"u{uuid.uuid4().hex[:8]}@example.com",
            "password": "correct horse battery",
            "display_name": "Owner",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _csrf(client: TestClient, token: str) -> dict[str, str]:
    client.cookies.set(CSRF_COOKIE_NAME, token)
    return {CSRF_HEADER_NAME: token}


def _setup_project(client: TestClient) -> tuple[str, str, dict[str, str]]:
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
    analysis = client.post(
        f"/api/v1/projects/{project_id}/analysis",
        json={"source_id": source.json()["id"]},
        headers=headers,
    )
    assert analysis.status_code in (200, 201), analysis.text
    client.post(f"/api/v1/projects/{project_id}/scope/detect", headers=headers)
    brief = client.post(f"/api/v1/projects/{project_id}/briefs", headers=headers)
    assert brief.status_code == 201, brief.text
    return project_id, brief.json()["id"], headers


def _first_question(client: TestClient, project_id: str, headers: dict[str, str]) -> dict:
    generated = client.post(
        f"/api/v1/projects/{project_id}/clarifications/generate", headers=headers
    )
    assert generated.status_code == 201, generated.text
    assert generated.json()["created"] >= 1
    return generated.json()["items"][0]


def test_full_clarification_workflow_records_everything(
    api_client: TestClient, db: Session
) -> None:
    project_id, brief_id, headers = _setup_project(api_client)
    question = _first_question(api_client, project_id, headers)
    question_id = question["id"]
    assert question["status"] == "draft"
    assert question["why_clarification"]
    assert question["impact_if_unanswered"]

    edited = api_client.patch(
        f"/api/v1/clarifications/{question_id}",
        json={"question": "What exactly does 'fast' mean for this site?", "priority": "high"},
        headers=headers,
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["priority"] == "high"

    submitted = api_client.post(
        f"/api/v1/clarifications/{question_id}/submit", headers=headers
    )
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["status"] == "pending_client"

    answer = "Pages must load in under two seconds on a 4G mobile connection."
    answered = api_client.post(
        f"/api/v1/clarifications/{question_id}/responses",
        json={"text": answer},
        headers=headers,
    )
    assert answered.status_code == 201, answered.text
    body = answered.json()
    assert body["status"] == "answered"
    assert body["response_state"] == "answered"
    assert body["responses"][0]["text"] == answer
    assert body["responses"][0]["answered_by"]

    source = db.get(ClientRequest, uuid.UUID(body["responses"][0]["source_id"]))
    assert source is not None
    assert source.source == "client_reply"
    assert source.raw_content == answer

    reviewed = api_client.post(
        f"/api/v1/clarifications/{question_id}/review", headers=headers
    )
    assert reviewed.status_code == 200
    assert reviewed.json()["status"] == "under_review"

    accepted = api_client.post(
        f"/api/v1/clarifications/{question_id}/decision",
        json={"action": "accept", "reason": "Client gave a measurable target."},
        headers=headers,
    )
    assert accepted.status_code == 200, accepted.text
    accepted_body = accepted.json()
    assert accepted_body["status"] == "accepted"
    assert accepted_body["decision_reason"]
    impact = accepted_body["impact"]
    assert impact["requires_human_review"] is True
    assert impact["proposed_changes"]
    assert impact["affected_brief_sections"]
    assert impact["explanations"]

    # Accepting changed no requirement and no brief.
    requirements = api_client.get(f"/api/v1/projects/{project_id}/analysis")
    assert requirements.status_code == 200
    brief_before = api_client.get(f"/api/v1/briefs/{brief_id}").json()
    assert brief_before["status"] == "draft"

    applied = api_client.post(
        f"/api/v1/clarifications/{question_id}/apply", headers=headers
    )
    assert applied.status_code == 200, applied.text
    applied_body = applied.json()
    assert applied_body["brief_id"] == brief_id
    assert applied_body["created_new_draft"] is False
    assert applied_body["applied_sections"]

    brief_after = api_client.get(f"/api/v1/briefs/{brief_id}").json()
    assert any(
        "Client clarification" in item["text"]
        for section in brief_after["sections"]
        for item in section["items"]
    )
    assert brief_after["completeness_score"] is not None

    detail = api_client.get(f"/api/v1/clarifications/{question_id}").json()
    actions = {entry["action"] for entry in detail["history"]}
    assert "clarification_submitted" in actions
    assert "clarification_answered" in actions
    assert "clarification_accept" in actions
    assert "clarification_impact_applied" in actions


def test_unknown_answer_and_further_clarification(api_client: TestClient) -> None:
    project_id, _brief_id, headers = _setup_project(api_client)
    question = _first_question(api_client, project_id, headers)
    question_id = question["id"]

    api_client.post(f"/api/v1/clarifications/{question_id}/submit", headers=headers)
    unknown = api_client.post(
        f"/api/v1/clarifications/{question_id}/responses",
        json={"text": "", "response_state": "unknown"},
        headers=headers,
    )
    assert unknown.status_code == 201, unknown.text
    assert unknown.json()["response_state"] == "unknown"
    assert unknown.json()["responses"][0]["text"]

    further = api_client.post(
        f"/api/v1/clarifications/{question_id}/decision",
        json={"action": "request_clarification", "reason": "Need a concrete date."},
        headers=headers,
    )
    assert further.status_code == 200, further.text
    assert further.json()["status"] == "further_clarification"

    resubmitted = api_client.post(
        f"/api/v1/clarifications/{question_id}/submit", headers=headers
    )
    assert resubmitted.status_code == 200
    second = api_client.post(
        f"/api/v1/clarifications/{question_id}/responses",
        json={"text": "The agreed date is 14 March 2027 for the public launch."},
        headers=headers,
    )
    assert second.status_code == 201, second.text
    assert len(second.json()["responses"]) == 2


def test_reject_requires_reason_and_preserves_history(api_client: TestClient) -> None:
    project_id, _brief_id, headers = _setup_project(api_client)
    question = _first_question(api_client, project_id, headers)
    question_id = question["id"]
    api_client.post(f"/api/v1/clarifications/{question_id}/submit", headers=headers)
    api_client.post(
        f"/api/v1/clarifications/{question_id}/responses",
        json={"text": "Some answer that does not actually address the question."},
        headers=headers,
    )
    missing_reason = api_client.post(
        f"/api/v1/clarifications/{question_id}/decision",
        json={"action": "reject", "reason": ""},
        headers=headers,
    )
    assert missing_reason.status_code == 422
    rejected = api_client.post(
        f"/api/v1/clarifications/{question_id}/decision",
        json={"action": "reject", "reason": "The answer is off-topic."},
        headers=headers,
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"
    detail = api_client.get(f"/api/v1/clarifications/{question_id}").json()
    assert any(entry["action"] == "clarification_reject" for entry in detail["history"])
    # A rejected question cannot be applied.
    blocked = api_client.post(f"/api/v1/clarifications/{question_id}/apply", headers=headers)
    assert blocked.status_code == 409


def test_approved_brief_is_protected_and_versioned(
    api_client: TestClient, db: Session
) -> None:
    project_id, brief_id, headers = _setup_project(api_client)
    question = _first_question(api_client, project_id, headers)
    question_id = question["id"]
    api_client.post(f"/api/v1/clarifications/{question_id}/submit", headers=headers)
    api_client.post(
        f"/api/v1/clarifications/{question_id}/responses",
        json={"text": "Use a two second load target measured on mobile 4G."},
        headers=headers,
    )
    api_client.post(
        f"/api/v1/clarifications/{question_id}/decision",
        json={"action": "accept", "reason": "Clear measurable answer."},
        headers=headers,
    )

    version = api_client.post(
        f"/api/v1/briefs/{brief_id}/versions", json={"reason": "pre-clarification"}, headers=headers
    )
    assert version.status_code == 201
    version_id = version.json()["id"]
    snapshot_before = api_client.get(
        f"/api/v1/briefs/{brief_id}/versions/{version_id}"
    ).json()["snapshot"]

    approved = api_client.post(
        f"/api/v1/briefs/{brief_id}/approve", json={"action": "approve"}, headers=headers
    )
    assert approved.status_code == 200
    approved_before = api_client.get(f"/api/v1/briefs/{brief_id}").json()

    applied = api_client.post(
        f"/api/v1/clarifications/{question_id}/apply", headers=headers
    )
    assert applied.status_code == 200, applied.text
    assert applied.json()["created_new_draft"] is True
    assert applied.json()["brief_id"] != brief_id
    assert applied.json()["brief_status"] == "draft"

    # The approved brief is untouched.
    approved_after = api_client.get(f"/api/v1/briefs/{brief_id}").json()
    assert approved_after["status"] == "approved"
    assert approved_after["sections"] == approved_before["sections"]
    # The saved version snapshot is untouched.
    snapshot_after = api_client.get(
        f"/api/v1/briefs/{brief_id}/versions/{version_id}"
    ).json()["snapshot"]
    assert snapshot_after["sections"] == snapshot_before["sections"]

    # The new draft carries the clarification.
    draft = api_client.get(f"/api/v1/briefs/{applied.json()['brief_id']}").json()
    assert draft["status"] == "draft"
    assert draft["parent_brief_id"] == brief_id
    assert any(
        "Client clarification" in item["text"]
        for section in draft["sections"]
        for item in section["items"]
    )

    # Applied twice is refused.
    twice = api_client.post(f"/api/v1/clarifications/{question_id}/apply", headers=headers)
    assert twice.status_code == 409


def test_unauthorized_users_cannot_read_or_answer(api_client: TestClient) -> None:
    project_id, _brief_id, owner_headers = _setup_project(api_client)
    question = _first_question(api_client, project_id, owner_headers)
    question_id = question["id"]

    api_client.cookies.clear()
    other = _register(api_client)
    other_headers = _csrf(api_client, other["csrf_token"])

    listing = api_client.get(f"/api/v1/projects/{project_id}/clarifications", headers=other_headers)
    assert listing.status_code in {403, 404}
    detail = api_client.get(f"/api/v1/clarifications/{question_id}", headers=other_headers)
    assert detail.status_code in {403, 404}
    submit = api_client.post(
        f"/api/v1/clarifications/{question_id}/submit", headers=other_headers
    )
    assert submit.status_code in {403, 404}
    answer = api_client.post(
        f"/api/v1/clarifications/{question_id}/responses",
        json={"text": "An answer from a user with no membership at all."},
        headers=other_headers,
    )
    assert answer.status_code in {403, 404}


def test_listing_filters_and_counts(api_client: TestClient) -> None:
    project_id, _brief_id, headers = _setup_project(api_client)
    generated = api_client.post(
        f"/api/v1/projects/{project_id}/clarifications/generate", headers=headers
    )
    assert generated.status_code == 201
    listing = api_client.get(f"/api/v1/projects/{project_id}/clarifications", headers=headers)
    assert listing.status_code == 200
    body = listing.json()
    assert body["total"] >= 1
    assert sum(body["counts"].values()) == body["total"]

    filtered = api_client.get(
        f"/api/v1/projects/{project_id}/clarifications?status=draft", headers=headers
    )
    assert filtered.status_code == 200
    assert all(item["status"] == "draft" for item in filtered.json()["items"])


def test_legacy_reply_endpoint_still_works(api_client: TestClient) -> None:
    """C7 must not break the pre-existing /questions/{id}/reply flow."""
    project_id, _brief_id, headers = _setup_project(api_client)
    generated = api_client.post(
        f"/api/v1/projects/{project_id}/clarifications/generate", headers=headers
    )
    question_id = generated.json()["items"][0]["id"]
    reply = api_client.post(
        f"/api/v1/questions/{question_id}/reply",
        json={"text": "A legacy reply that is long enough to be accepted by validation."},
        headers=headers,
    )
    assert reply.status_code == 201, reply.text
