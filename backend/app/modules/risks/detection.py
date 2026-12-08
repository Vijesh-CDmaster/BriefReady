"""Deterministic risk detection rules (C9).

Every rule reads persisted project facts and produces a candidate with a stable
``source_key`` so re-running detection never duplicates a risk. A rule that
cannot obtain the data it needs says so in ``missing_data`` instead of guessing.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Brief,
    ChangeImpact,
    ChangeRecord,
    ClarificationQuestion,
    Project,
    Requirement,
    RequirementDependency,
    RequirementEvidence,
    ScopeFinding,
)
from app.models.dependency import BLOCKING_DEPENDENCY_TYPES

MAX_AFFECTED = 20


def _requirement_ref(requirement: Requirement) -> dict[str, Any]:
    return {
        "id": str(requirement.id),
        "statement": requirement.statement,
        "status": requirement.status,
        "category": requirement.category,
    }


def _evidence_refs(db: Session, requirement_ids: list[uuid.UUID]) -> list[dict[str, Any]]:
    if not requirement_ids:
        return []
    rows = db.scalars(
        select(RequirementEvidence).where(
            RequirementEvidence.requirement_id.in_(requirement_ids)
        )
    ).all()
    return [
        {
            "evidence_id": str(row.id),
            "requirement_id": str(row.requirement_id),
            "quote": row.quote,
            "verification_status": row.verification_status,
            "source_request_id": str(row.source_request_id),
        }
        for row in rows
    ]


def _deliverables(requirements: list[Requirement]) -> list[dict[str, Any]]:
    return [
        _requirement_ref(requirement)
        for requirement in requirements
        if requirement.category in {"deliverable", "feature"}
    ]


def _cycles(
    dependencies: list[RequirementDependency],
) -> list[list[uuid.UUID]]:
    adjacency: dict[uuid.UUID, list[uuid.UUID]] = {}
    for dependency in dependencies:
        if (
            dependency.dependency_type in BLOCKING_DEPENDENCY_TYPES
            and dependency.status in {"active", "suggested"}
        ):
            adjacency.setdefault(dependency.source_requirement_id, []).append(
                dependency.target_requirement_id
            )
    found: list[list[uuid.UUID]] = []
    seen: set[tuple[str, ...]] = set()

    def walk(start: uuid.UUID, node: uuid.UUID, path: list[uuid.UUID]) -> None:
        if len(path) > 6:
            return
        for nxt in adjacency.get(node, []):
            if nxt == start and len(path) >= 2:
                key = tuple(sorted(str(item) for item in path))
                if key not in seen:
                    seen.add(key)
                    found.append(list(path))
            elif nxt not in path:
                path.append(nxt)
                walk(start, nxt, path)
                path.pop()

    for start in list(adjacency):
        walk(start, start, [start])
    return found


def _base(
    *,
    source_kind: str,
    source_key: str,
    category: str,
    title: str,
    description: str,
    explanation: str,
    root_cause: str | None,
    likelihood: str,
    impact: str,
    confidence: str,
    confidence_reason: str,
    mitigation: dict[str, Any],
    missing_data: list[str] | None = None,
    requirement: Requirement | None = None,
    affected_requirements: list[Requirement] | None = None,
    finding: ScopeFinding | None = None,
    question: ClarificationQuestion | None = None,
    change: ChangeRecord | None = None,
    brief: Brief | None = None,
    evidence_refs: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    affected = affected_requirements or ([requirement] if requirement else [])
    affected_ids = [str(item.id) for item in affected][:MAX_AFFECTED]
    return {
        "source_kind": source_kind,
        "source_key": source_key[:160],
        "category": category,
        "title": title[:200],
        "description": description[:4000],
        "explanation": explanation[:4000],
        "root_cause": (root_cause or explanation)[:4000],
        "likelihood": likelihood,
        "impact": impact,
        "confidence": confidence,
        "confidence_reason": confidence_reason,
        "missing_data": missing_data or [],
        "requirement_id": requirement.id if requirement else None,
        "finding_id": finding.id if finding else None,
        "clarification_id": question.id if question else None,
        "change_id": change.id if change else None,
        "brief_id": brief.id if brief else None,
        "source_request_id": (
            change.source_request_id
            if change is not None and change.source_request_id
            else None
        ),
        "affected_requirement_ids": affected_ids,
        "affected_deliverables": _deliverables(affected),
        "evidence_refs": evidence_refs or [],
        "mitigation": mitigation,
    }


def detect_candidates(db: Session, project: Project) -> list[dict[str, Any]]:
    """Build every currently-supported risk candidate for one project."""
    requirements = list(
        db.scalars(
            select(Requirement).where(
                Requirement.project_id == project.id,
                Requirement.archived_at.is_(None),
            )
        ).all()
    )
    dependencies = list(
        db.scalars(
            select(RequirementDependency).where(
                RequirementDependency.project_id == project.id
            )
        ).all()
    )
    findings = list(
        db.scalars(
            select(ScopeFinding).where(ScopeFinding.project_id == project.id)
        ).all()
    )
    questions = list(
        db.scalars(
            select(ClarificationQuestion).where(
                ClarificationQuestion.project_id == project.id
            )
        ).all()
    )
    changes = list(
        db.scalars(
            select(ChangeRecord)
            .where(ChangeRecord.project_id == project.id)
            .order_by(ChangeRecord.created_at.desc())
        ).all()
    )
    impacts = {
        impact.change_id: impact
        for impact in db.scalars(
            select(ChangeImpact).where(ChangeImpact.project_id == project.id)
        ).all()
    }
    latest_brief = db.scalars(
        select(Brief)
        .where(Brief.project_id == project.id)
        .order_by(Brief.created_at.desc())
        .limit(1)
    ).first()
    by_id = {requirement.id: requirement for requirement in requirements}

    candidates: list[dict[str, Any]] = []

    clarify_link = {
        "type": "clarifications",
        "label": "Open the clarification workflow",
        "path": f"/dashboard/projects/{project.id}/clarifications",
    }
    change_link = {
        "type": "changes",
        "label": "Open the change impact workflow",
        "path": f"/dashboard/projects/{project.id}/changes",
    }
    brief_link = (
        {
            "type": "brief",
            "id": str(latest_brief.id),
            "label": "Review the brief",
            "path": f"/dashboard/projects/{project.id}/brief",
        }
        if latest_brief is not None
        else {
            "type": "brief",
            "label": "Generate a brief",
            "path": f"/dashboard/projects/{project.id}/brief",
        }
    )

    # 1. Requirements that are unclear, missing or awaiting confirmation.
    for requirement in requirements:
        if requirement.status not in {"unclear", "missing", "to_be_confirmed"}:
            continue
        is_missing = requirement.status == "missing"
        candidates.append(
            _base(
                source_kind="unclear_requirement",
                source_key=f"requirement:{requirement.id}",
                category="requirements",
                title=(
                    "Missing requirement information"
                    if is_missing
                    else "Requirement needs clarification"
                ),
                description=requirement.statement,
                explanation=(
                    "The requirement is recorded with status "
                    f"'{requirement.status}', so its scope cannot be committed or "
                    "estimated until the client confirms it."
                ),
                root_cause="The source request did not provide enough detail for this requirement.",
                likelihood="high",
                impact="high" if is_missing else "medium",
                confidence="high",
                confidence_reason="The risk is derived from the persisted requirement status.",
                mitigation={
                    "summary": "Ask the client a targeted clarification question and re-review the requirement.",
                    "steps": [
                        "Generate or update a clarification question for this requirement.",
                        "Record the client answer and review it.",
                        "Re-verify evidence before confirming the requirement.",
                    ],
                    "links": [clarify_link],
                },
                requirement=requirement,
                affected_requirements=[requirement],
                evidence_refs=_evidence_refs(db, [requirement.id]),
            )
        )

    # 2. Requirements marked conflicting.
    for requirement in requirements:
        if requirement.status != "conflicting":
            continue
        candidates.append(
            _base(
                source_kind="conflicting_requirement",
                source_key=f"conflicting:{requirement.id}",
                category="requirements",
                title="Conflicting requirement",
                description=requirement.statement,
                explanation=(
                    "The requirement is marked conflicting, so two client statements "
                    "cannot both be satisfied without a decision."
                ),
                root_cause="Contradictory client statements were detected during analysis.",
                likelihood="high",
                impact="high",
                confidence="high",
                confidence_reason="The conflict is a recorded requirement state.",
                mitigation={
                    "summary": "Obtain an explicit client decision and update the requirement.",
                    "steps": [
                        "Send a clarification describing both conflicting statements.",
                        "Record which statement the client chose.",
                        "Re-review and re-confirm the requirement with evidence.",
                    ],
                    "links": [clarify_link],
                },
                requirement=requirement,
                affected_requirements=[requirement],
                evidence_refs=_evidence_refs(db, [requirement.id]),
            )
        )

    # 3. Unverified assumptions.
    assumptions = [req for req in requirements if req.status == "assumption"]
    for requirement in assumptions:
        candidates.append(
            _base(
                source_kind="unverified_assumption",
                source_key=f"assumption:{requirement.id}",
                category="requirements",
                title="Unverified assumption",
                description=requirement.statement,
                explanation=(
                    "The project relies on an assumption that the client has not "
                    "confirmed; if it is wrong, dependent work changes."
                ),
                root_cause="The source did not state this fact; it was inferred.",
                likelihood="high",
                impact="medium",
                confidence="high",
                confidence_reason="The assumption is an explicit persisted requirement status.",
                mitigation={
                    "summary": "Confirm the assumption with the client before planning around it.",
                    "steps": [
                        "Ask the client to confirm or correct the assumption.",
                        "Attach verified evidence if it is confirmed.",
                    ],
                    "links": [clarify_link],
                },
                requirement=requirement,
                affected_requirements=[requirement],
            )
        )

    # 4. Weak evidence on committed requirements.
    for requirement in requirements:
        if requirement.status not in {"confirmed", "approved"}:
            continue
        evidence = list(
            db.scalars(
                select(RequirementEvidence).where(
                    RequirementEvidence.requirement_id == requirement.id
                )
            ).all()
        )
        verified = [
            row for row in evidence if row.verification_status == "verified"
        ]
        if verified:
            continue
        candidates.append(
            _base(
                source_kind="weak_evidence",
                source_key=f"evidence:{requirement.id}",
                category="evidence",
                title="Committed requirement lacks verified evidence",
                description=requirement.statement,
                explanation=(
                    "The requirement is treated as a commitment but no verified "
                    "quotation currently supports it."
                ),
                root_cause="Evidence is missing, rejected or no longer matches the source text.",
                likelihood="high",
                impact="high",
                confidence="high",
                confidence_reason="Evidence verification status is a persisted, deterministic fact.",
                mitigation={
                    "summary": "Re-verify or attach supporting evidence, or return the requirement to review.",
                    "steps": [
                        "Re-run evidence verification for the requirement.",
                        "If the source changed, record the new source and re-confirm.",
                    ],
                    "links": [brief_link],
                },
                requirement=requirement,
                affected_requirements=[requirement],
                evidence_refs=[
                    {
                        "evidence_id": str(row.id),
                        "requirement_id": str(row.requirement_id),
                        "quote": row.quote,
                        "verification_status": row.verification_status,
                        "source_request_id": str(row.source_request_id),
                    }
                    for row in evidence
                ],
            )
        )

    # 5. Unanswered high-priority client questions.
    for question in questions:
        if question.status not in {"pending_client", "further_clarification"}:
            continue
        if question.priority not in {"blocker", "high"}:
            continue
        candidates.append(
            _base(
                source_kind="unanswered_high_priority_question",
                source_key=f"clarification:{question.id}",
                category="clarification",
                title=(
                    "Blocking client question is unanswered"
                    if question.priority == "blocker"
                    else "High-priority client question is unanswered"
                ),
                description=question.question,
                explanation=(
                    "The question is with the client and remains unanswered; the "
                    "related requirement cannot be treated as agreed."
                ),
                root_cause="A decision only the client can make is still open.",
                likelihood="high",
                impact="high" if question.priority == "blocker" else "medium",
                confidence="high",
                confidence_reason="The question status and priority are stored on the project.",
                mitigation={
                    "summary": "Chase the client answer and record it through the clarification workflow.",
                    "steps": [
                        "Follow up with the client on this question.",
                        "Record the answer or an explicit unknown response.",
                        "Review the answer before relying on it.",
                    ],
                    "links": [clarify_link],
                },
                question=question,
                requirement=by_id.get(question.requirement_id) if question.requirement_id else None,
            )
        )

    # 6. Missing acceptance criteria for confirmed scope.
    confirmed_scope = [
        requirement
        for requirement in requirements
        if requirement.status in {"confirmed", "approved"}
        and requirement.category in {"functional", "feature", "deliverable", "workflow"}
    ]
    confirmed_criteria = [
        requirement
        for requirement in requirements
        if requirement.category == "acceptance_criteria"
        and requirement.status in {"confirmed", "approved"}
    ]
    if confirmed_scope and not confirmed_criteria:
        candidates.append(
            _base(
                source_kind="missing_acceptance_criteria",
                source_key="acceptance_criteria:project",
                category="requirements",
                title="Confirmed scope has no acceptance criteria",
                description=(
                    f"{len(confirmed_scope)} confirmed requirement(s) have no agreed "
                    "acceptance criteria."
                ),
                explanation=(
                    "Without acceptance criteria 'done' is undefined, so delivery can "
                    "be rejected at review even when the work matches the request."
                ),
                root_cause="No confirmed acceptance-criteria requirement exists.",
                likelihood="medium",
                impact="high",
                confidence="medium",
                confidence_reason=(
                    "Derived by combining confirmed requirement categories; it is not "
                    "an explicit client statement."
                ),
                mitigation={
                    "summary": "Agree acceptance criteria with the client and confirm them.",
                    "steps": [
                        "Generate acceptance-criteria clarifications for confirmed scope.",
                        "Confirm the agreed criteria as requirements.",
                        "Re-validate the brief.",
                    ],
                    "links": [clarify_link, brief_link],
                },
                affected_requirements=confirmed_scope,
            )
        )

    # 7. Circular dependencies.
    for index, cycle in enumerate(_cycles(dependencies)):
        cycle_requirements = [by_id[item] for item in cycle if item in by_id]
        if not cycle_requirements:
            continue
        key = "cycle:" + ",".join(sorted(str(item) for item in cycle))
        candidates.append(
            _base(
                source_kind="circular_dependency",
                source_key=key,
                category="dependencies",
                title="Circular dependency",
                description=" → ".join(
                    requirement.statement for requirement in cycle_requirements
                ),
                explanation=(
                    f"A cycle of {len(cycle_requirements)} requirement(s) means none "
                    "of them can be scheduled as a prerequisite of the others."
                ),
                root_cause="Blocking dependency edges form a loop.",
                likelihood="high",
                impact="high",
                confidence="high",
                confidence_reason="Cycles are computed from recorded dependency edges.",
                mitigation={
                    "summary": "Break the cycle by removing or reversing one dependency edge.",
                    "steps": [
                        "Review the dependency graph and decide the intended direction.",
                        "Reject or replace the edge that closes the loop.",
                        "Re-run dependency detection.",
                    ],
                    "links": [
                        {
                            "type": "dependencies",
                            "label": "Open the dependency graph",
                            "path": f"/dashboard/projects/{project.id}/dependencies",
                        }
                    ],
                },
                affected_requirements=cycle_requirements,
            )
        )

    # 8. Suggested blocking dependencies that were never confirmed.
    for dependency in dependencies:
        if (
            dependency.status != "suggested"
            or dependency.dependency_type not in BLOCKING_DEPENDENCY_TYPES
        ):
            continue
        source = by_id.get(dependency.source_requirement_id)
        target = by_id.get(dependency.target_requirement_id)
        if source is None or target is None:
            continue
        candidates.append(
            _base(
                source_kind="suggested_dependency",
                source_key=f"dependency:{dependency.id}",
                category="dependencies",
                title="Suggested dependency is unconfirmed",
                description=f"{source.statement} → {target.statement}",
                explanation=(
                    "A system-suggested dependency has not been approved, so the "
                    "delivery order is still an assumption."
                ),
                root_cause=dependency.explanation,
                likelihood="medium",
                impact="medium",
                confidence="medium",
                confidence_reason="The edge is machine-suggested, not human-confirmed.",
                mitigation={
                    "summary": "Confirm or reject the suggested dependency.",
                    "steps": [
                        "Review the explanation with the project owner.",
                        "Approve it as active or reject it.",
                    ],
                    "links": [
                        {
                            "type": "dependencies",
                            "label": "Review dependencies",
                            "path": f"/dashboard/projects/{project.id}/dependencies",
                        }
                    ],
                },
                affected_requirements=[source, target],
            )
        )

    # 9. Low brief completeness, or no measurable brief at all.
    if latest_brief is None and requirements:
        candidates.append(
            _base(
                source_kind="low_brief_completeness",
                source_key="brief:none",
                category="brief",
                title="Project has requirements but no brief",
                description=(
                    f"{len(requirements)} requirement(s) exist but no brief has been generated."
                ),
                explanation=(
                    "Brief completeness cannot be measured, so the project has no "
                    "validated definition of scope to approve."
                ),
                root_cause="No brief exists for the project.",
                likelihood="high",
                impact="high",
                confidence="low",
                confidence_reason="The condition is known, but its severity cannot be scored without a brief.",
                missing_data=["brief validation report", "completeness score"],
                mitigation={
                    "summary": "Generate a brief, then review its validation report.",
                    "steps": [
                        "Generate an intelligent brief from the analysed request.",
                        "Resolve missing sections and re-validate.",
                    ],
                    "links": [brief_link],
                },
            )
        )
    elif latest_brief is not None:
        score = latest_brief.completeness_score
        if score is None:
            candidates.append(
                _base(
                    source_kind="low_brief_completeness",
                    source_key=f"brief:{latest_brief.id}",
                    category="brief",
                    title="Brief has not been validated",
                    description=(
                        "The brief exists but has no completeness score, so its "
                        "readiness cannot be assessed."
                    ),
                    explanation="The validation report is missing from the brief.",
                    root_cause="Brief validation has not been run.",
                    likelihood="medium",
                    impact="unknown",
                    confidence="low",
                    confidence_reason="No validation data exists to score the impact.",
                    missing_data=["brief validation report", "completeness score"],
                    mitigation={
                        "summary": "Run brief validation and review the warnings.",
                        "steps": ["Validate the brief.", "Resolve or acknowledge warnings."],
                        "links": [brief_link],
                    },
                    brief=latest_brief,
                )
            )
        elif score < 60:
            candidates.append(
                _base(
                    source_kind="low_brief_completeness",
                    source_key=f"brief:{latest_brief.id}",
                    category="brief",
                    title="Low brief completeness",
                    description=f"The brief completeness score is {score}/100.",
                    explanation=(
                        "The brief is not complete enough to represent an agreed "
                        "scope; missing sections or unresolved warnings remain."
                    ),
                    root_cause="Brief validation reports missing or unsupported content.",
                    likelihood="high",
                    impact="high" if score < 40 else "medium",
                    confidence="high",
                    confidence_reason="The completeness score is computed by the C6 validator.",
                    mitigation={
                        "summary": "Resolve the brief warnings and re-validate before approval.",
                        "steps": [
                            "Open the brief review and address failing checks.",
                            "Re-run validation until the score improves.",
                        ],
                        "links": [brief_link],
                    },
                    brief=latest_brief,
                )
            )

    # 10. Accepted changes that affect approved work.
    approved_brief = latest_brief is not None and latest_brief.status == "approved"
    for change in changes:
        impact = impacts.get(change.id)
        if impact is None or impact.status not in {"accepted", "applied"}:
            continue
        report = impact.report if isinstance(impact.report, dict) else {}
        brief_status = (report.get("brief") or {}).get("brief_status")
        if not approved_brief and brief_status != "approved":
            continue
        candidates.append(
            _base(
                source_kind="approved_work_change",
                source_key=f"approved_change:{change.id}",
                category="change",
                title="Accepted change affects approved work",
                description=(
                    report.get("change_summary")
                    or change.reason
                    or "An accepted change affects an approved brief."
                ),
                explanation=(
                    "The change was accepted while the brief was approved, so the "
                    "approved scope no longer matches the accepted decisions until a "
                    "new draft is approved."
                ),
                root_cause="The project changed after approval.",
                likelihood="high",
                impact="high",
                confidence="high",
                confidence_reason="The change decision and the brief approval are both recorded.",
                mitigation={
                    "summary": "Apply the accepted change to a new draft and run the approval workflow.",
                    "steps": [
                        "Apply the accepted impact to a new brief draft.",
                        "Review and approve the new draft explicitly.",
                    ],
                    "links": [change_link, brief_link],
                },
                change=change,
                requirement=by_id.get(change.requirement_id) if change.requirement_id else None,
                brief=latest_brief,
            )
        )

    # 11. Requirements modified repeatedly.
    modification_counts: dict[uuid.UUID, int] = defaultdict(int)
    for change in changes:
        if change.change_type != "modification" or change.requirement_id is None:
            continue
        modification_counts[change.requirement_id] += 1
    for requirement_id, count in modification_counts.items():
        requirement = by_id.get(requirement_id)
        if requirement is None or count < 3:
            continue
        candidates.append(
            _base(
                source_kind="repeated_modifications",
                source_key=f"repeated:{requirement_id}",
                category="change",
                title="Requirement repeatedly modified",
                description=f"{requirement.statement}",
                explanation=(
                    f"The requirement changed {count} times, which suggests unstable "
                    "scope or an unresolved client decision."
                ),
                root_cause="Repeated edits to the same requirement.",
                likelihood="high",
                impact="medium",
                confidence="high",
                confidence_reason="The modification count comes from the C8 change log.",
                mitigation={
                    "summary": "Stabilise the requirement with a single client decision.",
                    "steps": [
                        "Review the change history with the client.",
                        "Agree the final wording and confirm it.",
                    ],
                    "links": [change_link],
                },
                requirement=requirement,
                affected_requirements=[requirement],
            )
        )

    # 12. Open findings with high severity or priority.
    for finding in findings:
        if finding.status not in {"open", "under_review"}:
            continue
        if finding.severity not in {"critical", "high"} and finding.priority not in {
            "blocker",
            "high",
        }:
            continue
        related = [
            by_id[item]
            for item in (finding.requirement_id, finding.related_requirement_id)
            if item in by_id
        ]
        candidates.append(
            _base(
                source_kind="high_impact_finding",
                source_key=f"finding:{finding.id}",
                category="findings",
                title=finding.title,
                description=finding.detail,
                explanation=(
                    "The finding is unresolved and its severity or priority makes it "
                    "a delivery risk until it is resolved."
                ),
                root_cause=f"Unresolved {finding.kind} finding.",
                likelihood="high",
                impact=(
                    "high"
                    if finding.severity == "critical" or finding.priority == "blocker"
                    else "medium"
                ),
                confidence="high",
                confidence_reason="The finding severity and status are persisted.",
                mitigation={
                    "summary": "Resolve the finding or record why it no longer applies.",
                    "steps": [
                        "Open the finding and review its evidence.",
                        "Resolve, dismiss or mark it not applicable with a reason.",
                    ],
                    "links": [clarify_link],
                },
                finding=finding,
                affected_requirements=related,
                evidence_refs=[
                    {
                        "evidence_id": None,
                        "requirement_id": str(finding.requirement_id) if finding.requirement_id else None,
                        "quote": finding.quote or finding.detail,
                        "verification_status": "unverified",
                        "source_request_id": (
                            str(finding.source_request_id)
                            if finding.source_request_id
                            else None
                        ),
                    }
                ],
            )
        )

    # 13. Unresolved scope changes.
    for change in changes:
        impact = impacts.get(change.id)
        if impact is not None and impact.status not in {
            "detected",
            "analysed",
            "under_review",
        }:
            continue
        if change.change_type not in {"modification", "removal"}:
            continue
        if change.entity_type not in {"requirement", "dependency"}:
            continue
        candidates.append(
            _base(
                source_kind="unresolved_scope_change",
                source_key=f"scope_change:{change.id}",
                category="change",
                title="Scope change is not resolved",
                description=change.reason or "A scope change is awaiting impact review.",
                explanation=(
                    "The change has not completed impact analysis and owner review, so "
                    "its effect on scope, dependencies and the brief is unknown."
                ),
                root_cause="A recorded change has no accepted or rejected impact decision.",
                likelihood="high",
                impact="medium",
                confidence="medium",
                confidence_reason=(
                    "The change status is recorded, but its impact report may not exist yet."
                ),
                missing_data=(
                    []
                    if impact is not None and isinstance(impact.report, dict)
                    else ["change impact analysis"]
                ),
                mitigation={
                    "summary": "Run the C8 impact analysis and record an owner decision.",
                    "steps": [
                        "Generate the change impact report.",
                        "Review the direct and indirect effects with the owner.",
                        "Accept, reject or request changes explicitly.",
                    ],
                    "links": [change_link],
                },
                change=change,
                requirement=by_id.get(change.requirement_id) if change.requirement_id else None,
            )
        )

    return candidates


__all__ = ["detect_candidates"]
