"""Generate targeted client clarification questions from project findings.

C7 enriches the original generator: every question now carries its reason, the
impact of leaving it unanswered, a suggested answer format, the related
requirement/finding and the preserved source it came from. Generation is
idempotent — re-running it never duplicates an open question — and no question
ever asserts a client decision.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ClarificationQuestion, Project, Requirement
from app.models.analysis import RequirementEvidence
from app.models.dependency import RequirementDependency
from app.models.scope import ScopeFinding

#: Statuses that still block the same question from being asked again.
ACTIVE_STATUSES = ("draft", "open", "pending_client", "answered", "under_review", "further_clarification")

ALL_ANSWER_OPTIONS = ["Yes", "No", "Partially", "Not applicable", "I don't know"]


def _latest_source_id(db: Session, project_id: uuid.UUID) -> uuid.UUID | None:
    from app.models.client_request import ClientRequest

    row = db.scalars(
        select(ClientRequest)
        .where(ClientRequest.project_id == project_id)
        .order_by(ClientRequest.created_at.desc())
        .limit(1)
    ).first()
    return row.id if row is not None else None


def _requirement_source(db: Session, requirement: Requirement) -> uuid.UUID | None:
    evidence = db.scalars(
        select(RequirementEvidence)
        .where(RequirementEvidence.requirement_id == requirement.id)
        .order_by(RequirementEvidence.created_at)
        .limit(1)
    ).first()
    return evidence.source_request_id if evidence is not None else None


def _existing_keys(db: Session, project_id: uuid.UUID) -> tuple[set[str], set[str], set[str]]:
    """Existing source keys plus linked requirement/finding ids still active."""
    rows = db.scalars(
        select(ClarificationQuestion).where(
            ClarificationQuestion.project_id == project_id,
            ClarificationQuestion.status.in_(ACTIVE_STATUSES),
        )
    ).all()
    keys = {row.source_key for row in rows if row.source_key}
    requirement_ids = {str(row.requirement_id) for row in rows if row.requirement_id}
    finding_ids = {str(row.finding_id) for row in rows if row.finding_id}
    return keys, requirement_ids, finding_ids


def _statement_of_finding(finding: ScopeFinding) -> str:
    extra = finding.extra if isinstance(finding.extra, dict) else {}
    statements = extra.get("statements")
    if isinstance(statements, list):
        quotes = [
            str(statement.get("quote") or statement.get("amount") or statement.get("date") or "")
            for statement in statements
            if isinstance(statement, dict)
        ]
        quotes = [quote for quote in quotes if quote]
        if quotes:
            return " | ".join(quotes[:3])
    return finding.quote or ""


def generate_questions(
    db: Session,
    *,
    project: Project,
    analysis_run_id: uuid.UUID | None,
    created_by_id: uuid.UUID | None = None,
) -> list[ClarificationQuestion]:
    """Create the outstanding clarification questions for one project."""
    requirements = list(
        db.scalars(
            select(Requirement).where(
                Requirement.project_id == project.id,
                Requirement.archived_at.is_(None),
            )
        ).all()
    )
    findings = list(
        db.scalars(
            select(ScopeFinding)
            .where(
                ScopeFinding.project_id == project.id,
                ScopeFinding.status == "open",
            )
            .order_by(ScopeFinding.detected_at)
        ).all()
    )
    dependencies = list(
        db.scalars(
            select(RequirementDependency).where(
                RequirementDependency.project_id == project.id,
                RequirementDependency.status == "suggested",
            )
        ).all()
    )
    existing_keys, linked_requirement_ids, linked_finding_ids = _existing_keys(db, project.id)
    requirements_by_id = {requirement.id: requirement for requirement in requirements}
    created: list[ClarificationQuestion] = []

    def add(
        *,
        key: str,
        question: str,
        why: str,
        impact: str,
        priority: str,
        answer_format: str | None,
        answer_options: list[str] | None,
        requirement_id: uuid.UUID | None = None,
        finding_id: uuid.UUID | None = None,
        source_request_id: uuid.UUID | None = None,
    ) -> None:
        if key in existing_keys:
            return
        if requirement_id is not None and str(requirement_id) in linked_requirement_ids:
            return
        if finding_id is not None and str(finding_id) in linked_finding_ids:
            return
        question_row = ClarificationQuestion(
            workspace_id=project.workspace_id,
            project_id=project.id,
            analysis_run_id=analysis_run_id,
            requirement_id=requirement_id,
            finding_id=finding_id,
            source_request_id=source_request_id,
            question=question.strip()[:2000],
            priority=priority if priority in {"blocker", "high", "medium", "low"} else "medium",
            answer_options=answer_options or ALL_ANSWER_OPTIONS,
            status="draft",
            why_clarification=why.strip()[:2000],
            impact_if_unanswered=impact.strip()[:2000],
            suggested_format=answer_format[:200] if answer_format else None,
            source_key=key[:160],
            created_by_id=created_by_id,
        )
        db.add(question_row)
        created.append(question_row)
        existing_keys.add(key)
        if requirement_id is not None:
            linked_requirement_ids.add(str(requirement_id))
        if finding_id is not None:
            linked_finding_ids.add(str(finding_id))

    # 1. Requirements that are unclear, missing, conflicting or unconfirmed.
    for requirement in requirements:
        if requirement.status not in {
            "unclear",
            "missing",
            "conflicting",
            "to_be_confirmed",
        }:
            continue
        reason = {
            "unclear": "The requirement is not clear enough to implement without guessing.",
            "missing": "Required information is missing from the client's request.",
            "conflicting": "The requirement contradicts other client statements.",
            "to_be_confirmed": "The requirement is recorded but has not been confirmed.",
        }[requirement.status]
        add(
            key=f"requirement:{requirement.id}",
            question=f"Please clarify: {requirement.statement}",
            why=f"{reason} A precise answer is needed before this can enter the agreed scope.",
            impact=(
                "If this stays unanswered the brief must keep it in the open-questions "
                "section and it cannot be estimated or delivered as a commitment."
            ),
            priority="high" if requirement.status in {"missing", "conflicting"} else "medium",
            answer_format="A short answer describing exactly what is required.",
            answer_options=ALL_ANSWER_OPTIONS,
            requirement_id=requirement.id,
            source_request_id=_requirement_source(db, requirement),
        )

    # 2. Findings: ambiguity, gap, conflict and quality findings.
    for finding in findings:
        if finding.kind == "ambiguity":
            extra = finding.extra if isinstance(finding.extra, dict) else {}
            add(
                key=f"finding:{finding.id}",
                question=(
                    f"Please define what '{extra.get('phrase') or finding.title}' means "
                    "for this project."
                ),
                why=f"{finding.title}: {finding.detail}",
                impact=(
                    "An unclear term cannot be tested or accepted, so the deliverable "
                    "could be disputed at acceptance."
                ),
                priority=finding.priority,
                answer_format=extra.get("suggestion")
                or "Concrete criteria the deliverable must meet.",
                answer_options=None,
                finding_id=finding.id,
                source_request_id=finding.source_request_id,
            )
        elif finding.kind == "gap":
            add(
                key=f"finding:{finding.id}",
                question=f"Please provide: {finding.title.removeprefix('Missing decision: ')}",
                why=finding.detail,
                impact=(
                    "Without this decision the scope cannot be finalised and the brief "
                    "stays incomplete."
                ),
                priority=finding.priority,
                answer_format="The decision, value or constraint the client requires.",
                answer_options=["Will provide later", "I don't know", "Not applicable"],
                finding_id=finding.id,
                source_request_id=finding.source_request_id,
            )
        elif finding.kind == "conflict":
            statements = _statement_of_finding(finding)
            add(
                key=f"finding:{finding.id}",
                question=(
                    "The request contains conflicting statements. Which one is correct?"
                    + (f" ({statements})" if statements else "")
                ),
                why=finding.detail,
                impact=(
                    "Delivering against the wrong version would produce work the client "
                    "did not ask for; the brief deliberately keeps both statements open."
                ),
                priority="blocker",
                answer_format="Choose one statement and confirm it explicitly.",
                answer_options=["First statement", "Second statement", "Neither — I'll clarify"],
                finding_id=finding.id,
                source_request_id=finding.source_request_id,
            )
        elif finding.kind == "quality":
            extra = finding.extra if isinstance(finding.extra, dict) else {}
            add(
                key=f"finding:{finding.id}",
                question=(
                    "Please make this requirement testable: "
                    f"{extra.get('requirement') or finding.title}"
                ),
                why=finding.detail,
                impact=(
                    "An untestable requirement cannot be accepted, so the project cannot "
                    "reach a clean sign-off."
                ),
                priority=finding.priority,
                answer_format="A measurable condition that proves the requirement is met.",
                answer_options=None,
                finding_id=finding.id,
                source_request_id=finding.source_request_id,
            )

    # 3. Unverified assumptions.
    for requirement in requirements:
        if requirement.status != "assumption":
            continue
        add(
            key=f"assumption:{requirement.id}",
            question=f"Is this assumption correct: {requirement.statement}?",
            why=(
                "The project team recorded this as an assumption, not as a confirmed "
                "client requirement."
            ),
            impact=(
                "If the assumption is wrong the plan and estimate built on it are wrong "
                "too; it must never be treated as a confirmed fact until the client agrees."
            ),
            priority="medium",
            answer_format="Confirm, correct, or reject the assumption.",
            answer_options=["Correct", "Incorrect", "Partially correct", "I don't know"],
            requirement_id=requirement.id,
            source_request_id=_requirement_source(db, requirement),
        )

    # 4. Proposed dependencies that the client/owner must confirm.
    for dependency in dependencies:
        source_requirement = requirements_by_id.get(dependency.source_requirement_id)
        target_requirement = requirements_by_id.get(dependency.target_requirement_id)
        if source_requirement is None or target_requirement is None:
            continue
        add(
            key=f"dependency:{dependency.id}",
            question=(
                "Should this dependency be confirmed: "
                f"'{source_requirement.statement}' {dependency.dependency_type.replace('_', ' ')} "
                f"'{target_requirement.statement}'?"
            ),
            why=dependency.explanation or "The dependency is only a system suggestion.",
            impact=(
                "An unconfirmed dependency can hide sequencing risk and block delivery "
                "planning."
            ),
            priority="medium",
            answer_format="Confirm whether the dependency is real and which way it runs.",
            answer_options=["Confirm", "Reverse it", "Not a dependency", "I don't know"],
            requirement_id=source_requirement.id,
            source_request_id=dependency.source_request_id,
        )

    # 5. Missing acceptance criteria for confirmed scope (bounded, no duplicates).
    confirmed_acceptance = [
        requirement
        for requirement in requirements
        if requirement.category == "acceptance_criteria"
        and requirement.status in {"confirmed", "approved"}
    ]
    if not confirmed_acceptance:
        confirmed_scope = [
            requirement
            for requirement in requirements
            if requirement.category in {"functional", "feature", "deliverable"}
            and requirement.status in {"confirmed", "approved"}
        ]
        for requirement in confirmed_scope[:5]:
            add(
                key=f"acceptance:{requirement.id}",
                question=(
                    "What acceptance criteria prove this is done: "
                    f"{requirement.statement}?"
                ),
                why=(
                    "The requirement is confirmed but has no agreed acceptance criteria, "
                    "so 'done' is undefined."
                ),
                impact=(
                    "Without acceptance criteria the work can be rejected at review and "
                    "the brief cannot claim a complete definition of done."
                ),
                priority="medium",
                answer_format="Observable outcomes the client will check.",
                answer_options=None,
                requirement_id=requirement.id,
                source_request_id=_requirement_source(db, requirement),
            )

    db.flush()
    return created


__all__ = ["ACTIVE_STATUSES", "ALL_ANSWER_OPTIONS", "generate_questions"]
