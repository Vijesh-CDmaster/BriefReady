"""C9: deterministic risk detection, scoring, lifecycle and permissions."""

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
    ChangeImpact,
    ChangeRecord,
    ClarificationQuestion,
    ClientRequest,
    Requirement,
    RequirementDependency,
    RequirementEvidence,
    RiskRecord,
    ScopeFinding,
)

SOURCE_TEXT = (
    "We need a booking website with online payments. "
    "The budget is 50000 and also 80000. Launch by March or June."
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


def _setup(client: TestClient, db: Session) -> dict:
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
    brief_response = client.post(
        f"/api/v1/projects/{project_id}/briefs", headers=headers
    )
    assert brief_response.status_code == 201, brief_response.text
    run = db.scalars(
        select(AnalysisRun)
        .where(AnalysisRun.project_id == uuid.UUID(project_id))
        .order_by(AnalysisRun.created_at.desc())
    ).first()
    return {
        "user_id": payload["user"]["id"],
        "workspace_id": workspace_id,
        "project_id": project_id,
        "headers": headers,
        "source_id": source.json()["id"],
        "brief_id": brief_response.json()["id"],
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
    evidence_status: str = "verified",
) -> tuple[Requirement, RequirementEvidence | None]:
    db: Session = ctx["db"]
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
    evidence = None
    if with_evidence:
        source = db.get(ClientRequest, uuid.UUID(str(ctx["source_id"])))
        assert source is not None
        quote = statement[:20]
        evidence = RequirementEvidence(
            requirement_id=requirement.id,
            workspace_id=requirement.workspace_id,
            source_request_id=source.id,
            quote=quote,
            char_start=0,
            char_end=len(quote),
            verification_status=evidence_status,
            match_kind="exact" if evidence_status == "verified" else "none",
            source_sha256=source.content_sha256,
            verified_at=datetime.now(timezone.utc) if evidence_status == "verified" else None,
        )
        db.add(evidence)
        db.flush()
    requirement.status = status
    db.flush()
    return requirement, evidence


def _finding(
    ctx: dict,
    *,
    kind: str = "ambiguity",
    severity: str = "critical",
    priority: str = "blocker",
    status: str = "open",
    requirement_id: uuid.UUID | None = None,
) -> ScopeFinding:
    db: Session = ctx["db"]
    finding = ScopeFinding(
        project_id=uuid.UUID(str(ctx["project_id"])),
        source_request_id=uuid.UUID(str(ctx["source_id"])),
        kind=kind,
        priority=priority,
        severity=severity,
        title=f"{kind.title()} finding",
        detail="The source is unclear about a decision that changes delivery.",
        quote="Launch by March or June.",
        fingerprint=uuid.uuid4().hex[:40],
        status=status,
        requirement_id=requirement_id,
    )
    db.add(finding)
    db.flush()
    return finding


def _question(ctx: dict, *, priority: str = "blocker") -> ClarificationQuestion:
    db: Session = ctx["db"]
    question = ClarificationQuestion(
        workspace_id=uuid.UUID(str(ctx["workspace_id"])),
        project_id=uuid.UUID(str(ctx["project_id"])),
        question="Which launch date is correct?",
        priority=priority,
        status="pending_client",
        why_clarification="Two launch dates conflict.",
        impact_if_unanswered="Delivery cannot be scheduled.",
    )
    db.add(question)
    db.flush()
    return question


def _change(
    ctx: dict,
    requirement: Requirement,
    *,
    change_type: str = "modification",
    field: str = "statement",
    status: str | None = None,
    report: dict | None = None,
) -> ChangeRecord:
    db: Session = ctx["db"]
    change = ChangeRecord(
        workspace_id=uuid.UUID(str(ctx["workspace_id"])),
        project_id=uuid.UUID(str(ctx["project_id"])),
        change_type=change_type,
        entity_type="requirement",
        entity_id=requirement.id,
        requirement_id=requirement.id,
        field_name=field,
        previous_value={"statement": "old wording"},
        new_value={"statement": requirement.statement},
        reason="Scope edited",
        author_user_id=uuid.UUID(str(ctx["user_id"])),
        detected_at=datetime.now(timezone.utc),
    )
    db.add(change)
    db.flush()
    if status is not None:
        db.add(
            ChangeImpact(
                workspace_id=change.workspace_id,
                project_id=change.project_id,
                change_id=change.id,
                status=status,
                report=report,
            )
        )
        db.flush()
    return change


def _dependency(ctx: dict, source: Requirement, target: Requirement) -> RequirementDependency:
    db: Session = ctx["db"]
    dependency = RequirementDependency(
        workspace_id=source.workspace_id,
        project_id=source.project_id,
        source_requirement_id=source.id,
        target_requirement_id=target.id,
        dependency_type="depends_on",
        status="active",
        explanation="Recorded by the test",
        is_system_suggested=False,
    )
    db.add(dependency)
    db.flush()
    return dependency


def _detect(client: TestClient, ctx: dict) -> dict:
    response = client.post(
        f"/api/v1/projects/{ctx['project_id']}/risks/detect",
        headers=ctx["headers"],
    )
    assert response.status_code == 200, response.text
    return response.json()


def _list(client: TestClient, ctx: dict, **params) -> dict:
    response = client.get(
        f"/api/v1/projects/{ctx['project_id']}/risks",
        params=params,
        headers=ctx["headers"],
    )
    assert response.status_code == 200, response.text
    return response.json()


def _by_kind(items: list[dict], kind: str) -> list[dict]:
    return [item for item in items if item["source_kind"] == kind]


def _get(client: TestClient, ctx: dict, risk_id: str) -> dict:
    response = client.get(f"/api/v1/risks/{risk_id}", headers=ctx["headers"])
    assert response.status_code == 200, response.text
    return response.json()


# ---------------------------------------------------------------------------
# Detection and scoring
# ---------------------------------------------------------------------------


def test_detects_every_supported_risk_category(
    api_client: TestClient, db: Session
) -> None:
    ctx = _setup(api_client, db)
    unclear, _ = _requirement(ctx, statement="Make the site modern", status="unclear")
    _requirement(ctx, statement="Launch in March and June", status="conflicting")
    _requirement(ctx, statement="Use a CDN", status="assumption")
    weak, weak_evidence = _requirement(
        ctx,
        statement="Accept online payments",
        status="confirmed",
        with_evidence=True,
    )
    assert weak_evidence is not None
    db.delete(weak_evidence)
    db.flush()
    _question(ctx, priority="blocker")
    _finding(ctx, requirement_id=unclear.id)
    first, _ = _requirement(ctx, statement="Admins export bookings")
    second, _ = _requirement(ctx, statement="Exports are emailed")
    suggested = RequirementDependency(
        workspace_id=first.workspace_id,
        project_id=first.project_id,
        source_requirement_id=first.id,
        target_requirement_id=second.id,
        dependency_type="depends_on",
        status="suggested",
        explanation="Export may depend on email delivery.",
        is_system_suggested=True,
    )
    db.add(suggested)
    db.flush()

    brief = db.get(Brief, uuid.UUID(str(ctx["brief_id"])))
    assert brief is not None
    brief.completeness_score = 25
    db.flush()

    repeated, _ = _requirement(ctx, statement="Support refunds")
    for _ in range(3):
        _change(ctx, repeated)
    approved_brief = db.get(Brief, uuid.UUID(str(ctx["brief_id"])))
    assert approved_brief is not None
    approved_brief.status = "approved"
    db.flush()
    _change(
        ctx,
        repeated,
        status="accepted",
        report={
            "change_summary": "Refund policy changed",
            "brief": {"brief_status": "approved"},
            "proposed_updates": [],
        },
    )
    db.flush()

    result = _detect(api_client, ctx)
    assert result["created"] >= 10
    items = _list(api_client, ctx)["items"]
    kinds = {item["source_kind"] for item in items}
    for expected in {
        "unclear_requirement",
        "conflicting_requirement",
        "unverified_assumption",
        "weak_evidence",
        "unanswered_high_priority_question",
        "high_impact_finding",
        "suggested_dependency",
        "low_brief_completeness",
        "repeated_modifications",
        "approved_work_change",
        "missing_acceptance_criteria",
        "unresolved_scope_change",
    }:
        assert expected in kinds, f"missing {expected}"

    for item in items:
        assert item["explanation"]
        assert item["source_kind"]
        assert item["category"]
        assert item["scoring"]["factors"]["formula"]
        assert item["confidence"] in {"high", "medium", "low"}
        assert item["confidence_reason"]
        if item["requirement_id"] or item["affected_requirement_ids"]:
            assert item["affected_requirements"] is not None

    weak_risk = _by_kind(items, "weak_evidence")[0]
    assert weak_risk["requirement_id"] == str(weak.id)
    assert weak_risk["evidence_refs"] == []
    unclear_risk = _by_kind(items, "unclear_requirement")[0]
    assert "unclear" in unclear_risk["explanation"]
    assert unclear_risk["affected_requirements"][0]["id"] == str(unclear.id)


def test_circular_dependency_risk(api_client: TestClient, db: Session) -> None:
    ctx = _setup(api_client, db)
    first, _ = _requirement(ctx, statement="Checkout calculates tax")
    second, _ = _requirement(ctx, statement="Checkout applies discounts")
    _dependency(ctx, first, second)
    db.add(
        RequirementDependency(
            workspace_id=first.workspace_id,
            project_id=first.project_id,
            source_requirement_id=second.id,
            target_requirement_id=first.id,
            dependency_type="depends_on",
            status="active",
            explanation="Seeded cycle",
            is_system_suggested=False,
        )
    )
    db.flush()

    _detect(api_client, ctx)
    items = _list(api_client, ctx)["items"]
    cycles = _by_kind(items, "circular_dependency")
    assert len(cycles) == 1
    assert cycles[0]["severity"] in {"critical", "high"}
    assert "→" in cycles[0]["description"]


def test_scoring_is_deterministic_and_documented(
    api_client: TestClient, db: Session
) -> None:
    ctx = _setup(api_client, db)
    _requirement(ctx, statement="Make it fast", status="unclear")
    _finding(ctx, severity="critical", priority="blocker")
    _detect(api_client, ctx)
    items = _list(api_client, ctx)["items"]
    levels = {"high": 3, "medium": 2, "low": 1}
    expected = {
        9: "critical",
        8: "high",
        6: "high",
        5: "medium",
        4: "medium",
        3: "medium",
        2: "low",
        1: "low",
    }
    for item in items:
        if item["score"] is not None:
            assert item["score"] == levels[item["likelihood"]] * levels[item["impact"]]
            assert item["severity"] == expected[item["score"]]
            assert item["priority"] == item["severity"]
            assert item["scoring"]["assessed"] is True
        else:
            assert item["severity"] == "unknown"
            assert item["priority"] == "unspecified"
            assert item["scoring"]["missing_data"]
            assert "not enough information" in item["scoring"]["note"]


def test_missing_data_is_reported_not_guessed(
    api_client: TestClient, db: Session
) -> None:
    ctx = _setup(api_client, db)
    brief = db.get(Brief, uuid.UUID(str(ctx["brief_id"])))
    assert brief is not None
    brief.completeness_score = None
    brief.validation = None
    db.flush()

    _detect(api_client, ctx)
    items = _list(api_client, ctx)["items"]
    risk = _by_kind(items, "low_brief_completeness")[0]
    assert risk["score"] is None
    assert risk["severity"] == "unknown"
    assert risk["priority"] == "unspecified"
    assert risk["confidence"] == "low"
    assert risk["scoring"]["missing_data"]


def test_detection_is_idempotent(api_client: TestClient, db: Session) -> None:
    ctx = _setup(api_client, db)
    _requirement(ctx, statement="Make it modern", status="unclear")
    first = _detect(api_client, ctx)
    first_total = first["total"]
    assert first["created"] >= 1

    second = _detect(api_client, ctx)
    assert second["created"] == 0
    assert second["refreshed"] >= 1
    assert second["total"] == first_total

    items = _list(api_client, ctx)["items"]
    keys = [item["source_key"] for item in items]
    assert len(keys) == len(set(keys))


# ---------------------------------------------------------------------------
# Intelligence
# ---------------------------------------------------------------------------


def test_related_risks_and_dependency_propagation(
    api_client: TestClient, db: Session
) -> None:
    ctx = _setup(api_client, db)
    shared, _ = _requirement(ctx, statement="Support refunds", status="unclear")
    _requirement(ctx, statement="Support refunds later", status="conflicting")
    downstream, _ = _requirement(ctx, statement="Refund report is emailed")
    _finding(ctx, requirement_id=shared.id)
    _dependency(ctx, shared, downstream)
    _detect(api_client, ctx)
    items = _list(api_client, ctx)["items"]
    risk = next(
        item
        for item in items
        if item["source_kind"] == "unclear_requirement"
        and item["requirement_id"] == str(shared.id)
    )

    detail = _get(api_client, ctx, risk["id"])
    assert detail["related_risks"]
    confirmed = [
        row for row in detail["related_risks"] if row["relationship"] == "confirmed"
    ]
    assert confirmed, detail["related_risks"]
    assert "same requirement" in confirmed[0]["reason"].lower()
    assert any(
        row["requirement_id"] == str(downstream.id) for row in detail["propagation"]
    )
    assert detail["escalation"]


# ---------------------------------------------------------------------------
# Lifecycle
# ---------------------------------------------------------------------------


def test_full_lifecycle_and_invalid_transitions(
    api_client: TestClient, db: Session
) -> None:
    ctx = _setup(api_client, db)
    _requirement(ctx, statement="Make it modern", status="unclear")
    _detect(api_client, ctx)
    risk_id = _list(api_client, ctx)["items"][0]["id"]

    early = api_client.post(
        f"/api/v1/risks/{risk_id}/resolve",
        json={"reason": "Resolve before review"},
        headers=ctx["headers"],
    )
    assert early.status_code == 409

    assessed = api_client.post(
        f"/api/v1/risks/{risk_id}/assess", headers=ctx["headers"]
    )
    assert assessed.status_code == 200
    assert assessed.json()["status"] == "assessed"

    bad_monitor = api_client.post(
        f"/api/v1/risks/{risk_id}/monitor", headers=ctx["headers"]
    )
    assert bad_monitor.status_code == 409

    reviewed = api_client.post(
        f"/api/v1/risks/{risk_id}/review",
        json={"note": "Owner reviewing the ambiguity."},
        headers=ctx["headers"],
    )
    assert reviewed.status_code == 200
    assert reviewed.json()["status"] == "under_review"

    planned = api_client.post(
        f"/api/v1/risks/{risk_id}/mitigation",
        json={
            "plan": "Ask the client what 'modern' means and re-confirm the requirement.",
            "links": [{"type": "clarifications", "label": "Ask the client"}],
        },
        headers=ctx["headers"],
    )
    assert planned.status_code == 200, planned.text
    assert planned.json()["status"] == "mitigation_planned"
    assert planned.json()["mitigation"]["links"]

    refined = api_client.post(
        f"/api/v1/risks/{risk_id}/mitigation",
        json={"plan": "Ask for references and brand assets, then re-confirm."},
        headers=ctx["headers"],
    )
    assert refined.status_code == 200
    assert "references" in refined.json()["mitigation"]["plan"]

    monitoring = api_client.post(
        f"/api/v1/risks/{risk_id}/monitor", headers=ctx["headers"]
    )
    assert monitoring.status_code == 200
    assert monitoring.json()["status"] == "monitoring"

    resolved = api_client.post(
        f"/api/v1/risks/{risk_id}/resolve",
        json={"reason": "Client confirmed the design direction."},
        headers=ctx["headers"],
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "resolved"
    assert resolved.json()["decision"]["reason"]

    reopened = api_client.post(
        f"/api/v1/risks/{risk_id}/reopen",
        json={"reason": "The requirement was marked unclear again."},
        headers=ctx["headers"],
    )
    assert reopened.status_code == 200
    assert reopened.json()["status"] == "reopened"

    actions = {entry["action"] for entry in reopened.json()["history"]}
    assert {
        "risk_detected",
        "risk_assessed",
        "risk_under_review",
        "risk_mitigation_planned",
        "risk_monitoring",
        "risk_resolved",
        "risk_reopened",
    } <= actions


def test_acceptance_requires_explicit_rationale(
    api_client: TestClient, db: Session
) -> None:
    ctx = _setup(api_client, db)
    _requirement(ctx, statement="Make it modern", status="unclear")
    _detect(api_client, ctx)
    risk_id = _list(api_client, ctx)["items"][0]["id"]
    api_client.post(f"/api/v1/risks/{risk_id}/assess", headers=ctx["headers"])
    api_client.post(f"/api/v1/risks/{risk_id}/review", headers=ctx["headers"])

    missing = api_client.post(
        f"/api/v1/risks/{risk_id}/accept",
        json={"reason": ""},
        headers=ctx["headers"],
    )
    assert missing.status_code == 422

    accepted = api_client.post(
        f"/api/v1/risks/{risk_id}/accept",
        json={"reason": "The client accepts the ambiguity risk in writing."},
        headers=ctx["headers"],
    )
    assert accepted.status_code == 200, accepted.text
    body = accepted.json()
    assert body["status"] == "accepted"
    assert "in writing" in body["decision"]["reason"]

    reopened = api_client.post(
        f"/api/v1/risks/{risk_id}/reopen",
        json={"reason": "Client changed their mind about the ambiguity."},
        headers=ctx["headers"],
    )
    assert reopened.status_code == 200
    assert reopened.json()["status"] == "reopened"


def test_owner_assignment(api_client: TestClient, db: Session) -> None:
    ctx = _setup(api_client, db)
    _requirement(ctx, statement="Make it modern", status="unclear")
    _detect(api_client, ctx)
    risk_id = _list(api_client, ctx)["items"][0]["id"]

    assigned = api_client.patch(
        f"/api/v1/risks/{risk_id}/owner",
        json={"owner_user_id": ctx["user_id"]},
        headers=ctx["headers"],
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["owner"]["name"] == "Owner"

    missing = api_client.patch(
        f"/api/v1/risks/{risk_id}/owner",
        json={"owner_user_id": str(uuid.uuid4())},
        headers=ctx["headers"],
    )
    assert missing.status_code == 404


def test_resolved_risk_reopens_when_condition_returns(
    api_client: TestClient, db: Session
) -> None:
    ctx = _setup(api_client, db)
    _requirement(ctx, statement="Make it modern", status="unclear")
    _detect(api_client, ctx)
    risk_id = _list(api_client, ctx)["items"][0]["id"]
    api_client.post(f"/api/v1/risks/{risk_id}/assess", headers=ctx["headers"])
    api_client.post(f"/api/v1/risks/{risk_id}/review", headers=ctx["headers"])
    api_client.post(
        f"/api/v1/risks/{risk_id}/resolve",
        json={"reason": "Temporarily resolved."},
        headers=ctx["headers"],
    )

    result = _detect(api_client, ctx)
    assert result["reopened"] >= 1
    detail = _get(api_client, ctx, risk_id)
    assert detail["status"] == "reopened"


# ---------------------------------------------------------------------------
# Permissions, isolation and regression
# ---------------------------------------------------------------------------


def test_permissions_and_cross_project_isolation(
    api_client: TestClient, db: Session
) -> None:
    ctx = _setup(api_client, db)
    _requirement(ctx, statement="Make it modern", status="unclear")
    _detect(api_client, ctx)
    risk_id = _list(api_client, ctx)["items"][0]["id"]

    other_project = api_client.post(
        f"/api/v1/workspaces/{ctx['workspace_id']}/projects",
        json={"name": "Other", "project_type": "website"},
        headers=ctx["headers"],
    )
    assert other_project.status_code == 201
    other_listing = api_client.get(
        f"/api/v1/projects/{other_project.json()['id']}/risks",
        headers=ctx["headers"],
    )
    assert other_listing.status_code == 200
    assert other_listing.json()["total"] == 0

    api_client.cookies.clear()
    other = _register(api_client)
    other_headers = _csrf(api_client, other["csrf_token"])
    assert api_client.get(f"/api/v1/risks/{risk_id}", headers=other_headers).status_code in {
        403,
        404,
    }
    assert api_client.get(
        f"/api/v1/projects/{ctx['project_id']}/risks", headers=other_headers
    ).status_code in {403, 404}
    assert api_client.post(
        f"/api/v1/projects/{ctx['project_id']}/risks/detect", headers=other_headers
    ).status_code in {403, 404}


def test_c9_leaves_c5_c8_working(api_client: TestClient, db: Session) -> None:
    ctx = _setup(api_client, db)
    validated = api_client.post(
        f"/api/v1/briefs/{ctx['brief_id']}/validate", headers=ctx["headers"]
    )
    assert validated.status_code == 200
    assert "completeness_score" in validated.json()

    changes = api_client.get(
        f"/api/v1/projects/{ctx['project_id']}/changes", headers=ctx["headers"]
    )
    assert changes.status_code == 200

    questions = api_client.post(
        f"/api/v1/projects/{ctx['project_id']}/clarifications/generate",
        headers=ctx["headers"],
    )
    assert questions.status_code == 201

    summary = api_client.get(
        f"/api/v1/projects/{ctx['project_id']}/risks/summary", headers=ctx["headers"]
    )
    assert summary.status_code == 200
    assert summary.json()["trend"]["window_days"] == 30
    assert summary.json()["active_total"] == 0
    assert (
        db.scalars(
            select(RiskRecord).where(
                RiskRecord.project_id == uuid.UUID(str(ctx["project_id"]))
            )
        ).all()
        == []
    )
