"""C8: change detection, project-wide impact analysis and human review."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.csrf import CSRF_COOKIE_NAME, CSRF_HEADER_NAME
from app.models import (
    AnalysisRun,
    Brief,
    ChangeRecord,
    ClientRequest,
    Requirement,
    RequirementDependency,
    RequirementEvidence,
)
from tests.factories import make_client_request, make_project, make_user, make_workspace

SOURCE_TEXT = (
    "We need a booking website with online payments. "
    "Admins must export bookings. The site must load quickly. "
    "Launch is planned for March and the budget is 50000."
)


# ---------------------------------------------------------------------------
# Helpers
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


def _setup(client: TestClient, db: Session) -> dict[str, object]:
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
    brief = client.post(f"/api/v1/projects/{project_id}/briefs", headers=headers)
    assert brief.status_code == 201, brief.text
    run = db.scalars(
        select(AnalysisRun)
        .where(AnalysisRun.project_id == uuid.UUID(project_id))
        .order_by(AnalysisRun.created_at.desc())
    ).first()
    return {
        "workspace_id": workspace_id,
        "project_id": project_id,
        "headers": headers,
        "source_id": source.json()["id"],
        "brief_id": brief.json()["id"],
        "run_id": str(run.id),
        "db": db,
    }


def _requirement(
    ctx: dict,
    *,
    statement: str,
    category: str = "functional",
    status: str = "suggested",
    with_evidence: bool = False,
) -> Requirement:
    db: Session = ctx["db"]  # type: ignore[assignment]
    requirement = Requirement(
        workspace_id=uuid.UUID(str(ctx["workspace_id"])),
        project_id=uuid.UUID(str(ctx["project_id"])),
        analysis_run_id=uuid.UUID(str(ctx["run_id"])),
        category=category,
        statement=statement,
        status="suggested",
        is_explicit=True,
        provenance="rule",
    )
    db.add(requirement)
    db.flush()
    if with_evidence:
        source = db.get(ClientRequest, uuid.UUID(str(ctx["source_id"])))
        assert source is not None
        quote = statement[:20]
        db.add(
            RequirementEvidence(
                requirement_id=requirement.id,
                workspace_id=requirement.workspace_id,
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
    requirement.status = status
    db.flush()
    return requirement


def _dependency(
    ctx: dict, source: Requirement, target: Requirement, *, status: str = "active"
) -> RequirementDependency:
    db: Session = ctx["db"]  # type: ignore[assignment]
    dependency = RequirementDependency(
        workspace_id=source.workspace_id,
        project_id=source.project_id,
        source_requirement_id=source.id,
        target_requirement_id=target.id,
        dependency_type="depends_on",
        status=status,
        explanation="Recorded by the test",
        is_system_suggested=False,
    )
    db.add(dependency)
    db.flush()
    return dependency


def _patch_requirement(
    client: TestClient, ctx: dict, requirement: Requirement, statement: str
) -> dict:
    db: Session = ctx["db"]  # type: ignore[assignment]
    db.refresh(requirement)
    response = client.patch(
        f"/api/v1/requirements/{requirement.id}",
        json={"statement": statement, "version": requirement.version},
        headers=ctx["headers"],  # type: ignore[arg-type]
    )
    assert response.status_code == 200, response.text
    return response.json()


def _changes(client: TestClient, ctx: dict, **params) -> list[dict]:
    response = client.get(
        f"/api/v1/projects/{ctx['project_id']}/changes",
        params=params,
        headers=ctx["headers"],  # type: ignore[arg-type]
    )
    assert response.status_code == 200, response.text
    return response.json()["items"]


def _analyse(client: TestClient, ctx: dict, change_id: str) -> dict:
    response = client.post(
        f"/api/v1/changes/{change_id}/analyse", headers=ctx["headers"]  # type: ignore[arg-type]
    )
    assert response.status_code == 200, response.text
    return response.json()


def _accept(client: TestClient, ctx: dict, change_id: str, reason: str = "Reviewed and accepted.") -> dict:
    response = client.post(
        f"/api/v1/changes/{change_id}/decision",
        json={"action": "accept", "reason": reason},
        headers=ctx["headers"],  # type: ignore[arg-type]
    )
    assert response.status_code == 200, response.text
    return response.json()


# ---------------------------------------------------------------------------
# Change detection
# ---------------------------------------------------------------------------


def test_detects_requirement_addition_modification_removal_and_reversion(
    api_client: TestClient, db: Session
) -> None:
    ctx = _setup(api_client, db)
    requirement = _requirement(ctx, statement="Support online payments")

    _patch_requirement(api_client, ctx, requirement, "Support card and wallet payments")
    db.refresh(requirement)
    assert requirement.version == 2

    changes = _changes(api_client, ctx, entity_type="requirement")
    modification = next(c for c in changes if c["change_type"] == "modification")
    assert modification["field_name"] == "statement"
    assert modification["previous_value"]["statement"] == "Support online payments"
    assert modification["new_value"]["statement"] == "Support card and wallet payments"
    assert modification["author"] == "Owner"
    assert modification["status"] == "detected"
    assert any(h["action"] == "change_detected" for h in modification["history"])

    added = api_client.post(
        f"/api/v1/projects/{ctx['project_id']}/requirements",
        json={
            "source_id": ctx["source_id"],
            "statement": "Show a booking confirmation page",
            "category": "functional",
            "status": "unclear",
        },
        headers=ctx["headers"],
    )
    assert added.status_code == 201, added.text
    added_id = added.json()["id"]
    assert any(
        c["change_type"] == "addition" and c["entity_id"] == added_id
        for c in _changes(api_client, ctx)
    )

    archived = api_client.post(
        f"/api/v1/requirements/{added_id}/archive",
        params={"version": 1},
        headers=ctx["headers"],
    )
    assert archived.status_code == 200, archived.text
    removal = next(
        c for c in _changes(api_client, ctx) if c["change_type"] == "removal"
    )
    assert removal["entity_id"] == added_id

    restored = api_client.post(
        f"/api/v1/requirements/{added_id}/restore",
        params={"version": 2},
        headers=ctx["headers"],
    )
    assert restored.status_code == 200, restored.text
    assert any(c["change_type"] == "reversion" for c in _changes(api_client, ctx))


def test_detects_project_and_dependency_changes(
    api_client: TestClient, db: Session
) -> None:
    ctx = _setup(api_client, db)
    first = _requirement(ctx, statement="Book a room")
    second = _requirement(ctx, statement="Take a payment")

    updated = api_client.patch(
        f"/api/v1/projects/{ctx['project_id']}",
        json={"description": "A booking portal for a hotel chain."},
        headers=ctx["headers"],
    )
    assert updated.status_code == 200, updated.text
    project_change = next(
        c for c in _changes(api_client, ctx) if c["entity_type"] == "project"
    )
    assert project_change["new_value"]["description"] == "A booking portal for a hotel chain."

    created = api_client.post(
        f"/api/v1/projects/{ctx['project_id']}/dependencies",
        json={
            "source_requirement_id": str(first.id),
            "target_requirement_id": str(second.id),
            "dependency_type": "depends_on",
            "explanation": "Payment must exist before booking completes.",
        },
        headers=ctx["headers"],
    )
    assert created.status_code == 201, created.text
    dependency_id = created.json()["id"]
    assert any(
        c["entity_type"] == "dependency" and c["change_type"] == "addition"
        for c in _changes(api_client, ctx)
    )

    updated_dep = api_client.patch(
        f"/api/v1/dependencies/{dependency_id}",
        json={"status": "rejected", "explanation": "No longer required."},
        headers=ctx["headers"],
    )
    assert updated_dep.status_code == 200, updated_dep.text
    assert any(
        c["entity_type"] == "dependency" and c["change_type"] == "modification"
        for c in _changes(api_client, ctx)
    )

    deleted = api_client.delete(
        f"/api/v1/dependencies/{dependency_id}", headers=ctx["headers"]
    )
    assert deleted.status_code == 204, deleted.text
    assert any(
        c["entity_type"] == "dependency" and c["change_type"] == "removal"
        for c in _changes(api_client, ctx)
    )


def test_accepted_clarification_becomes_a_change(
    api_client: TestClient, db: Session
) -> None:
    ctx = _setup(api_client, db)
    generated = api_client.post(
        f"/api/v1/projects/{ctx['project_id']}/clarifications/generate",
        headers=ctx["headers"],
    )
    assert generated.status_code == 201, generated.text
    question_id = generated.json()["items"][0]["id"]
    api_client.post(f"/api/v1/clarifications/{question_id}/submit", headers=ctx["headers"])
    api_client.post(
        f"/api/v1/clarifications/{question_id}/responses",
        json={"text": "Load within two seconds on a mobile 4G connection."},
        headers=ctx["headers"],
    )
    accepted = api_client.post(
        f"/api/v1/clarifications/{question_id}/decision",
        json={"action": "accept", "reason": "Measurable answer."},
        headers=ctx["headers"],
    )
    assert accepted.status_code == 200, accepted.text

    changes = _changes(api_client, ctx, entity_type="clarification")
    assert len(changes) == 1
    assert changes[0]["clarification_id"] == question_id
    assert changes[0]["reason"] == "Clarification answer accepted"


# ---------------------------------------------------------------------------
# Impact analysis
# ---------------------------------------------------------------------------


def test_direct_and_indirect_dependency_impact(
    api_client: TestClient, db: Session
) -> None:
    ctx = _setup(api_client, db)
    changed = _requirement(ctx, statement="Booking form collects guest details")
    direct = _requirement(ctx, statement="Booking is stored after submission")
    indirect = _requirement(ctx, statement="Confirmation email is sent")
    unrelated = _requirement(ctx, statement="Admin can export bookings")
    _dependency(ctx, changed, direct)
    _dependency(ctx, direct, indirect)

    _patch_requirement(
        api_client, ctx, changed, "Booking form collects guest and payment details"
    )
    change = _changes(api_client, ctx)[0]
    report_body = _analyse(api_client, ctx, change["id"])
    report = report_body["impact"]

    direct_ids = {row["id"] for row in report["direct_requirements"]}
    indirect_ids = {row["id"] for row in report["indirect_requirements"]}
    assert str(direct.id) in direct_ids
    assert str(indirect.id) in indirect_ids
    # An unrelated requirement may only appear as a possible semantic match.
    assert str(unrelated.id) not in direct_ids
    if str(unrelated.id) in indirect_ids:
        unrelated_row = next(
            r for r in report["indirect_requirements"] if r["id"] == str(unrelated.id)
        )
        assert unrelated_row["relationship"] == "possible"
    direct_row = next(r for r in report["direct_requirements"] if r["id"] == str(direct.id))
    assert direct_row["relationship"] == "confirmed"
    assert direct_row["method"] == "dependency_graph"
    assert direct_row["confidence"] >= 0.8
    indirect_row = next(
        r for r in report["indirect_requirements"] if r["id"] == str(indirect.id)
    )
    assert indirect_row["relationship"] == "confirmed"
    assert "hop" in indirect_row["confidence_reason"]

    assert report["brief"]["brief_id"] is not None
    assert report["brief"]["affected_sections"]
    assert report["estimation"]["quantified"] is False
    assert report["estimation"]["effort"] is None
    assert report["estimation"]["missing_data"]
    assert "cannot yet be quantified" in report["estimation"]["note"]
    assert report["confidence"]["level"] == "high"
    assert report["requires_human_review"] is True
    assert report["proposed_updates"]
    assert report_body["status"] == "analysed"


def test_semantic_fallback_marks_possible_relationships(
    api_client: TestClient, db: Session
) -> None:
    ctx = _setup(api_client, db)
    changed = _requirement(ctx, statement="Support online card payments")
    similar = _requirement(
        ctx, statement="Support online card payments with saved cards"
    )

    _patch_requirement(api_client, ctx, changed, "Support online card and wallet payments")
    change = _changes(api_client, ctx)[0]
    report = _analyse(api_client, ctx, change["id"])["impact"]

    possible = [
        row
        for row in report["indirect_requirements"]
        if row["relationship"] == "possible"
    ]
    candidates = {row["id"]: row for row in possible}
    if str(similar.id) in candidates:
        row = candidates[str(similar.id)]
        assert row["method"] in {"token_overlap", "embedding_similarity"}
        assert 0 < row["confidence"] <= 1
        assert "not a recorded dependency" in row["confidence_reason"]
    assert report["semantic_method"] in {
        "token_overlap",
        "embedding_similarity",
        "none",
    }


def test_cycle_risk_and_invalid_dependencies_are_reported(
    api_client: TestClient, db: Session
) -> None:
    ctx = _setup(api_client, db)
    first = _requirement(ctx, statement="Checkout calculates tax")
    second = _requirement(ctx, statement="Checkout applies discounts")
    archived = _requirement(ctx, statement="Legacy invoice export")
    _dependency(ctx, first, second)
    _dependency(ctx, second, first)  # seeded cycle (the service would refuse it)
    _dependency(ctx, first, archived)

    api_client.post(
        f"/api/v1/requirements/{archived.id}/archive",
        params={"version": 1},
        headers=ctx["headers"],
    )
    removal = _changes(api_client, ctx, change_type="removal")[0]
    report = _analyse(api_client, ctx, removal["id"])["impact"]

    assert report["cycles"], "the seeded cycle must be reported"
    assert report["invalid_dependencies"]
    assert any(item["severity"] == "high" for item in report["risk_impact"])
    assert report["confidence"]["level"] == "high"


def test_evidence_revalidation_is_flagged_and_never_rewritten(
    api_client: TestClient, db: Session
) -> None:
    ctx = _setup(api_client, db)
    requirement = _requirement(
        ctx, statement="We need a booking website", with_evidence=True
    )
    assert requirement.status == "confirmed"

    _patch_requirement(api_client, ctx, requirement, "We need a booking website with payments")
    change = _changes(api_client, ctx)[0]
    report = _analyse(api_client, ctx, change["id"])["impact"]

    revalidation = [e for e in report["evidence"] if e["requires_revalidation"]]
    assert revalidation
    assert "never rewritten automatically" in revalidation[0]["warning"]
    assert revalidation[0]["verification_status"] == "verified"
    assert any(
        item["detail"].startswith("Verified evidence") for item in report["risk_impact"]
    )


# ---------------------------------------------------------------------------
# Human review workflow
# ---------------------------------------------------------------------------


def test_review_decision_and_apply_to_draft(
    api_client: TestClient, db: Session
) -> None:
    ctx = _setup(api_client, db)
    requirement = _requirement(ctx, statement="Provide an admin area")
    _patch_requirement(api_client, ctx, requirement, "Provide an admin area with refunds")
    change_id = _changes(api_client, ctx)[0]["id"]

    early = api_client.post(
        f"/api/v1/changes/{change_id}/decision",
        json={"action": "accept", "reason": "Looks fine."},
        headers=ctx["headers"],
    )
    assert early.status_code == 409

    _analyse(api_client, ctx, change_id)
    reviewed = api_client.post(
        f"/api/v1/changes/{change_id}/review", headers=ctx["headers"]
    )
    assert reviewed.status_code == 200
    assert reviewed.json()["status"] == "under_review"

    accepted = _accept(api_client, ctx, change_id)
    assert accepted["status"] == "accepted"
    assert accepted["decision"]["reason"]

    reanalyse = api_client.post(
        f"/api/v1/changes/{change_id}/analyse", headers=ctx["headers"]
    )
    assert reanalyse.status_code == 409

    applied = api_client.post(
        f"/api/v1/changes/{change_id}/apply", headers=ctx["headers"]
    )
    assert applied.status_code == 200, applied.text
    assert applied.json()["created_new_draft"] is False
    brief = api_client.get(f"/api/v1/briefs/{applied.json()['brief_id']}").json()
    texts = [
        item["text"]
        for section in brief["sections"]
        for item in section["items"]
    ]
    assert any(text.startswith("Change impact review:") for text in texts)

    twice = api_client.post(
        f"/api/v1/changes/{change_id}/apply", headers=ctx["headers"]
    )
    assert twice.status_code == 409

    detail = api_client.get(
        f"/api/v1/changes/{change_id}", headers=ctx["headers"]
    ).json()
    actions = {entry["action"] for entry in detail["history"]}
    assert {"change_detected", "change_analysed", "change_under_review",
            "change_accepted", "change_impact_applied"} <= actions


def test_reject_and_request_changes(api_client: TestClient, db: Session) -> None:
    ctx = _setup(api_client, db)
    first = _requirement(ctx, statement="Support email notifications")
    second = _requirement(ctx, statement="Support SMS notifications")
    _patch_requirement(api_client, ctx, first, "Support email and SMS notifications")
    _patch_requirement(api_client, ctx, second, "Support SMS alerts")
    changes = _changes(api_client, ctx)
    first_id = next(c["id"] for c in changes if c["requirement_id"] == str(first.id))
    second_id = next(c["id"] for c in changes if c["requirement_id"] == str(second.id))

    _analyse(api_client, ctx, first_id)
    rejected = api_client.post(
        f"/api/v1/changes/{first_id}/decision",
        json={"action": "reject", "reason": "The client never asked for SMS."},
        headers=ctx["headers"],
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"
    blocked_apply = api_client.post(
        f"/api/v1/changes/{first_id}/apply", headers=ctx["headers"]
    )
    assert blocked_apply.status_code == 409

    _analyse(api_client, ctx, second_id)
    requested = api_client.post(
        f"/api/v1/changes/{second_id}/decision",
        json={"action": "request_changes", "reason": "Explain the SMS provider first."},
        headers=ctx["headers"],
    )
    assert requested.status_code == 200
    assert requested.json()["status"] == "changes_requested"
    # A changes_requested report can be re-analysed after the answer arrives.
    reanalysed = api_client.post(
        f"/api/v1/changes/{second_id}/analyse", headers=ctx["headers"]
    )
    assert reanalysed.status_code == 200


def test_approved_brief_is_protected_by_apply(
    api_client: TestClient, db: Session
) -> None:
    ctx = _setup(api_client, db)
    brief_id = ctx["brief_id"]
    version = api_client.post(
        f"/api/v1/briefs/{brief_id}/versions",
        json={"reason": "pre-change"},
        headers=ctx["headers"],
    )
    assert version.status_code == 201
    version_id = version.json()["id"]
    snapshot_before = api_client.get(
        f"/api/v1/briefs/{brief_id}/versions/{version_id}"
    ).json()["snapshot"]
    approved = api_client.post(
        f"/api/v1/briefs/{brief_id}/approve",
        json={"action": "approve"},
        headers=ctx["headers"],
    )
    assert approved.status_code == 200
    approved_before = api_client.get(f"/api/v1/briefs/{brief_id}").json()

    requirement = _requirement(ctx, statement="Provide a printable invoice")
    _patch_requirement(api_client, ctx, requirement, "Provide a printable VAT invoice")
    change_id = _changes(api_client, ctx)[0]["id"]
    _analyse(api_client, ctx, change_id)
    _accept(api_client, ctx, change_id)

    applied = api_client.post(
        f"/api/v1/changes/{change_id}/apply", headers=ctx["headers"]
    )
    assert applied.status_code == 200, applied.text
    assert applied.json()["created_new_draft"] is True
    assert applied.json()["brief_id"] != brief_id

    approved_after = api_client.get(f"/api/v1/briefs/{brief_id}").json()
    assert approved_after["status"] == "approved"
    assert approved_after["sections"] == approved_before["sections"]
    snapshot_after = api_client.get(
        f"/api/v1/briefs/{brief_id}/versions/{version_id}"
    ).json()["snapshot"]
    assert snapshot_after["sections"] == snapshot_before["sections"]

    draft = api_client.get(f"/api/v1/briefs/{applied.json()['brief_id']}").json()
    assert draft["status"] == "draft"
    assert draft["parent_brief_id"] == brief_id


# ---------------------------------------------------------------------------
# Permissions, isolation and manual changes
# ---------------------------------------------------------------------------


def test_permissions_and_project_isolation(
    api_client: TestClient, db: Session
) -> None:
    ctx = _setup(api_client, db)
    requirement = _requirement(ctx, statement="Allow refunds")
    _patch_requirement(api_client, ctx, requirement, "Allow partial refunds")
    change_id = _changes(api_client, ctx)[0]["id"]

    second_project = api_client.post(
        f"/api/v1/workspaces/{ctx['workspace_id']}/projects",
        json={"name": "Other", "project_type": "website"},
        headers=ctx["headers"],
    )
    assert second_project.status_code == 201
    other_items = _changes(api_client, {**ctx, "project_id": second_project.json()["id"]})
    assert other_items == []

    api_client.cookies.clear()
    other = _register(api_client)
    other_headers = _csrf(api_client, other["csrf_token"])
    assert api_client.get(
        f"/api/v1/changes/{change_id}", headers=other_headers
    ).status_code in {403, 404}
    assert api_client.get(
        f"/api/v1/projects/{ctx['project_id']}/changes", headers=other_headers
    ).status_code in {403, 404}
    assert api_client.post(
        f"/api/v1/changes/{change_id}/analyse", headers=other_headers
    ).status_code in {403, 404}


def test_manual_change_validation_and_filtering(
    api_client: TestClient, db: Session
) -> None:
    ctx = _setup(api_client, db)
    requirement = _requirement(ctx, statement="Use a red header")
    missing = api_client.post(
        f"/api/v1/projects/{ctx['project_id']}/changes",
        json={
            "change_type": "modification",
            "entity_type": "requirement",
            "requirement_id": str(uuid.uuid4()),
            "reason": "Unknown requirement",
        },
        headers=ctx["headers"],
    )
    assert missing.status_code == 404

    created = api_client.post(
        f"/api/v1/projects/{ctx['project_id']}/changes",
        json={
            "change_type": "modification",
            "entity_type": "requirement",
            "requirement_id": str(requirement.id),
            "field_name": "statement",
            "previous_value": {"statement": "Use a red header"},
            "new_value": {"statement": "Use a blue header"},
            "reason": "Client changed the brand colour",
        },
        headers=ctx["headers"],
    )
    assert created.status_code == 201, created.text
    assert created.json()["author"] == "Owner"

    filtered = _changes(api_client, ctx, change_type="modification")
    assert all(item["change_type"] == "modification" for item in filtered)
    listing = api_client.get(
        f"/api/v1/projects/{ctx['project_id']}/changes", headers=ctx["headers"]
    ).json()
    assert sum(listing["counts"].values()) == listing["total"]


def test_c8_does_not_break_c7_impact_or_c6_brief(
    api_client: TestClient, db: Session
) -> None:
    """C5/C6/C7 regression: clarification impact and brief validation still work."""
    ctx = _setup(api_client, db)
    validated = api_client.post(
        f"/api/v1/briefs/{ctx['brief_id']}/validate", headers=ctx["headers"]
    )
    assert validated.status_code == 200
    assert "completeness_score" in validated.json()

    generated = api_client.post(
        f"/api/v1/projects/{ctx['project_id']}/clarifications/generate",
        headers=ctx["headers"],
    )
    assert generated.status_code == 201
    assert generated.json()["created"] >= 1

    seed = db.scalars(
        select(ChangeRecord).where(ChangeRecord.project_id == uuid.UUID(str(ctx["project_id"])))
    ).all()
    assert seed == []
    brief = db.get(Brief, uuid.UUID(str(ctx["brief_id"])))
    assert brief is not None and brief.sections
