"""C7 client clarification review workflow.

Lifecycle::

    draft -> pending_client -> answered -> under_review
                                        -> accepted | rejected | further_clarification
    further_clarification -> pending_client -> answered -> ...

Guarantees:

* a client answer is preserved as an immutable ``ClientRequest`` source and is
  never turned into a verified requirement automatically;
* accepting an answer records a decision and an impact analysis only — it
  changes no brief;
* applying an accepted impact requires an explicit request, and an approved
  brief is never modified: a new draft is created instead;
* every state change writes an audit event.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.models import Brief, ClarificationQuestion, ClarificationResponse, ClientRequest, Project, Requirement, User
from app.models.brief import CLARIFICATION_TRANSITIONS
from app.models.dependency import RequirementDependency
from app.models.enums import SourceType
from app.models.scope import ScopeFinding
from app.modules.audit.service import record_event

ENTITY = "clarification_question"

#: Requirement category → C6 brief section key.
SECTION_BY_CATEGORY: dict[str, str] = {
    "objective": "objectives",
    "deliverable": "scope_deliverables",
    "exclusion": "scope_deliverables",
    "functional": "functional_requirements",
    "feature": "functional_requirements",
    "workflow": "functional_requirements",
    "non_functional": "non_functional_requirements",
    "tech_constraint": "constraints",
    "integration": "dependencies",
    "acceptance_criteria": "acceptance_criteria",
}

SEMANTIC_MATCH_THRESHOLD = 0.60


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _audit(
    db: Session,
    question: ClarificationQuestion,
    *,
    action: str,
    actor_user_id: uuid.UUID | None,
    old_value: dict[str, Any] | None = None,
    new_value: dict[str, Any] | None = None,
    reason: str | None = None,
) -> None:
    record_event(
        db,
        workspace_id=question.workspace_id,
        project_id=question.project_id,
        action=action,
        entity_type=ENTITY,
        entity_id=question.id,
        actor_user_id=actor_user_id,
        old_value=old_value,
        new_value=new_value,
        reason=reason,
    )


def _transition(question: ClarificationQuestion, target: str) -> None:
    allowed = CLARIFICATION_TRANSITIONS.get(question.status, set())
    if target not in allowed:
        raise ValueError(
            f"Invalid clarification transition: {question.status} -> {target}"
        )


def edit_question(
    db: Session,
    question: ClarificationQuestion,
    *,
    question_text: str | None = None,
    why: str | None = None,
    impact: str | None = None,
    suggested_format: str | None = None,
    priority: str | None = None,
    actor_user_id: uuid.UUID | None = None,
) -> ClarificationQuestion:
    """Owner edit; only allowed while the question is still a draft."""
    if question.status not in ("draft", "open"):
        raise ValueError("Only a draft question can be edited.")
    changes: dict[str, Any] = {}
    if question_text is not None:
        text = question_text.strip()
        if len(text) < 10:
            raise ValueError("A question must be at least 10 characters.")
        question.question = text[:2000]
        changes["question"] = question.question
    for field, value in (
        ("why_clarification", why),
        ("impact_if_unanswered", impact),
        ("suggested_format", suggested_format),
    ):
        if value is not None:
            setattr(question, field, value.strip()[:2000] or None)
            changes[field] = getattr(question, field)
    if priority is not None:
        if priority not in {"blocker", "high", "medium", "low"}:
            raise ValueError("Unknown priority.")
        question.priority = priority
        changes["priority"] = priority
    _audit(
        db,
        question,
        action="clarification_edited",
        actor_user_id=actor_user_id,
        new_value=changes,
    )
    db.flush()
    return question


def submit_for_client(
    db: Session, question: ClarificationQuestion, *, actor_user_id: uuid.UUID | None
) -> ClarificationQuestion:
    """Send a draft question to the client."""
    _transition(question, "pending_client")
    old = question.status
    question.status = "pending_client"
    question.submitted_at = _now()
    question.submitted_by_id = actor_user_id
    _audit(
        db,
        question,
        action="clarification_submitted",
        actor_user_id=actor_user_id,
        old_value={"status": old},
        new_value={"status": question.status},
    )
    db.flush()
    return question


def record_response(
    db: Session,
    question: ClarificationQuestion,
    *,
    user: User | None,
    text: str,
    response_state: str = "answered",
    source_metadata: dict[str, object] | None = None,
) -> ClarificationResponse:
    """Store a client answer (or an explicit "unknown") as immutable evidence."""
    if question.status not in ("pending_client", "further_clarification"):
        raise ValueError(
            "A response can only be recorded for a question that is pending with the client."
        )
    if response_state not in ("answered", "unknown"):
        raise ValueError("response_state must be 'answered' or 'unknown'.")
    answer = text.strip()
    if response_state == "unknown":
        answer = answer or "The client indicated that they do not know the answer."
    if len(answer) < 20:
        raise ValueError("A response must be at least 20 characters.")

    source = ClientRequest(
        workspace_id=question.workspace_id,
        project_id=question.project_id,
        created_by_id=user.id if user is not None else None,
        raw_content=answer,
        content_sha256=hashlib.sha256(answer.encode()).hexdigest(),
        source=SourceType.CLIENT_REPLY.value,
        label=f"Clarification answer {str(question.id)[:8]}",
        pii_redacted=False,
        source_metadata=source_metadata,
    )
    db.add(source)
    db.flush()

    response = ClarificationResponse(
        workspace_id=question.workspace_id,
        project_id=question.project_id,
        question_id=question.id,
        source_request_id=source.id,
        answered_by_id=user.id if user is not None else None,
        response_state=response_state,
        created_at=_now(),
    )
    db.add(response)

    old = question.status
    question.reply_source_id = source.id
    question.replied_at = _now()
    question.replied_by_id = user.id if user is not None else None
    question.response_state = response_state
    question.status = "answered"
    _audit(
        db,
        question,
        action=(
            "clarification_answered"
            if response_state == "answered"
            else "clarification_unknown"
        ),
        actor_user_id=user.id if user is not None else None,
        old_value={"status": old},
        new_value={
            "status": question.status,
            "response_state": response_state,
            "source_id": str(source.id),
        },
    )
    db.flush()
    return response


def start_review(
    db: Session, question: ClarificationQuestion, *, actor_user_id: uuid.UUID | None
) -> ClarificationQuestion:
    _transition(question, "under_review")
    old = question.status
    question.status = "under_review"
    _audit(
        db,
        question,
        action="clarification_under_review",
        actor_user_id=actor_user_id,
        old_value={"status": old},
        new_value={"status": question.status},
    )
    db.flush()
    return question


def _latest_answer(db: Session, question: ClarificationQuestion) -> tuple[ClientRequest | None, str | None]:
    response = db.scalars(
        select(ClarificationResponse)
        .where(ClarificationResponse.question_id == question.id)
        .order_by(ClarificationResponse.created_at.desc())
        .limit(1)
    ).first()
    if response is not None:
        source = db.get(ClientRequest, response.source_request_id)
        return source, response.response_state
    if question.reply_source_id is not None:
        return db.get(ClientRequest, question.reply_source_id), question.response_state
    return None, None


def _requirements(db: Session, project_id: uuid.UUID) -> list[Requirement]:
    return list(
        db.scalars(
            select(Requirement).where(
                Requirement.project_id == project_id,
                Requirement.archived_at.is_(None),
            )
        ).all()
    )


def _semantic_matches(answer: str, requirements: list[Requirement], exclude: set[uuid.UUID]) -> list[uuid.UUID]:
    """Requirements semantically close to the answer (local BGE, best effort)."""
    candidates = [r for r in requirements if r.id not in exclude and (r.statement or "").strip()]
    if not candidates or not answer.strip():
        return []
    try:
        from app.modules.embeddings import service as embedding_module

        service = embedding_module.get_embedding_service()
        if service is None or not service.is_available():
            return []
        vectors = service.embed_texts([answer] + [r.statement for r in candidates])
        if len(vectors) != len(candidates) + 1:
            return []
        base = vectors[0]
        matches: list[uuid.UUID] = []
        for requirement, vector in zip(candidates, vectors[1:]):
            try:
                similarity = embedding_module.EmbeddingService.cosine_similarity(base, vector)
            except Exception:
                continue
            if similarity >= SEMANTIC_MATCH_THRESHOLD:
                matches.append(requirement.id)
        return matches[:5]
    except Exception:
        return []


def analyse_impact(
    db: Session,
    question: ClarificationQuestion,
    *,
    answer: str,
) -> dict[str, Any]:
    """Describe what an accepted answer would affect. Changes nothing."""
    requirements = _requirements(db, question.project_id)
    by_id = {requirement.id: requirement for requirement in requirements}

    affected_ids: set[uuid.UUID] = set()
    if question.requirement_id and question.requirement_id in by_id:
        affected_ids.add(question.requirement_id)
    finding: ScopeFinding | None = None
    if question.finding_id is not None:
        finding = db.get(ScopeFinding, question.finding_id)
        if finding is not None:
            if finding.requirement_id in by_id:
                affected_ids.add(finding.requirement_id)
            if finding.related_requirement_id in by_id:
                affected_ids.add(finding.related_requirement_id)
    affected_ids.update(_semantic_matches(answer, requirements, affected_ids))

    affected_requirements = [by_id[rid] for rid in affected_ids if rid in by_id]
    dependencies = list(
        db.scalars(
            select(RequirementDependency).where(
                RequirementDependency.project_id == question.project_id,
                or_(
                    RequirementDependency.source_requirement_id.in_(affected_ids),
                    RequirementDependency.target_requirement_id.in_(affected_ids),
                ),
            )
        ).all()
    ) if affected_ids else []

    findings = list(
        db.scalars(
            select(ScopeFinding).where(ScopeFinding.project_id == question.project_id)
        ).all()
    )
    affected_findings = [
        row
        for row in findings
        if row.id == question.finding_id
        or row.requirement_id in affected_ids
        or row.related_requirement_id in affected_ids
    ]

    section_keys: list[str] = []
    for requirement in affected_requirements:
        key = SECTION_BY_CATEGORY.get(requirement.category)
        if key and key not in section_keys:
            section_keys.append(key)
    for row in affected_findings:
        key = "risks_conflicts" if row.kind in {"conflict", "risk"} else "open_questions"
        if key not in section_keys:
            section_keys.append(key)
    if not section_keys:
        section_keys.append("open_questions")

    latest_brief = db.scalars(
        select(Brief)
        .where(Brief.project_id == question.project_id)
        .order_by(Brief.created_at.desc())
        .limit(1)
    ).first()

    excerpt = answer.strip()
    if len(excerpt) > 400:
        excerpt = excerpt[:400] + "…"
    proposed_changes = [
        {
            "section_key": key,
            "text": f"Client clarification: {excerpt}",
            "provenance": "client_statement",
            "requires_review": True,
            "evidence": [
                {
                    "evidence_id": None,
                    "source_id": str(question.reply_source_id) if question.reply_source_id else None,
                    "source_label": "Client clarification answer",
                    "quote": excerpt,
                    "char_start": 0,
                    "char_end": len(excerpt),
                    "verification_status": "unverified",
                    "match_kind": "none",
                    "page": None,
                    "section": None,
                }
            ],
            "requirement_id": str(question.requirement_id) if question.requirement_id else None,
            "finding_id": str(question.finding_id) if question.finding_id else None,
            "notes": (
                "Client-provided answer. It is not verified documentary evidence and "
                "must be reviewed before it is treated as a confirmed requirement."
            ),
        }
        for key in section_keys
    ]

    explanations: list[str] = []
    if affected_requirements:
        explanations.append(
            "Affects requirement(s): "
            + "; ".join(requirement.statement[:120] for requirement in affected_requirements)
        )
    if dependencies:
        explanations.append(f"Affects {len(dependencies)} dependency link(s).")
    if affected_findings:
        explanations.append(
            "Affects finding(s): "
            + "; ".join(row.title for row in affected_findings[:5])
        )
    if latest_brief is not None:
        explanations.append(
            f"Proposed updates target brief sections: {', '.join(section_keys)}."
        )
    else:
        explanations.append("No brief exists yet; proposed updates cannot be applied.")

    return {
        "question_id": str(question.id),
        "answer_excerpt": excerpt,
        "affected_requirement_ids": [str(rid) for rid in affected_ids],
        "affected_requirements": [
            {
                "id": str(requirement.id),
                "statement": requirement.statement,
                "status": requirement.status,
                "category": requirement.category,
            }
            for requirement in affected_requirements
        ],
        "affected_dependency_ids": [str(row.id) for row in dependencies],
        "affected_finding_ids": [str(row.id) for row in affected_findings],
        "affected_findings": [
            {"id": str(row.id), "kind": row.kind, "title": row.title, "status": row.status}
            for row in affected_findings
        ],
        "affected_brief_sections": section_keys,
        "brief_id": str(latest_brief.id) if latest_brief is not None else None,
        "brief_status": latest_brief.status if latest_brief is not None else None,
        "proposed_changes": proposed_changes,
        "explanations": explanations,
        "applied_to_brief_id": None,
        "requires_human_review": True,
    }


def decide(
    db: Session,
    question: ClarificationQuestion,
    *,
    action: str,
    reason: str,
    actor_user_id: uuid.UUID | None,
) -> ClarificationQuestion:
    """Accept, reject or request further clarification. Never confirms anything."""
    if action not in {"accept", "reject", "request_clarification"}:
        raise ValueError("action must be accept, reject or request_clarification.")
    if len(reason.strip()) < 3:
        raise ValueError("A decision requires a reason of at least 3 characters.")
    if question.status not in ("answered", "under_review"):
        raise ValueError("Only an answered question can be decided.")

    source, response_state = _latest_answer(db, question)
    answer = source.raw_content if source is not None else ""

    old = question.status
    if action == "accept":
        _transition(question, "accepted")
        question.status = "accepted"
        question.impact = analyse_impact(db, question, answer=answer)
    elif action == "reject":
        _transition(question, "rejected")
        question.status = "rejected"
    else:
        _transition(question, "further_clarification")
        question.status = "further_clarification"

    question.decision_reason = reason.strip()[:2000]
    question.decided_by_id = actor_user_id
    question.decided_at = _now()

    _audit(
        db,
        question,
        action=f"clarification_{action}",
        actor_user_id=actor_user_id,
        old_value={"status": old},
        new_value={
            "status": question.status,
            "decision_reason": question.decision_reason,
            "response_state": response_state,
        },
        reason=reason.strip(),
    )
    db.flush()
    return question


def apply_impact(
    db: Session,
    question: ClarificationQuestion,
    *,
    actor_user_id: uuid.UUID | None,
) -> dict[str, Any]:
    """Apply accepted proposed changes — to a new draft, never to an approved brief."""
    if question.status != "accepted":
        raise ValueError("Only an accepted clarification can be applied.")
    impact = question.impact if isinstance(question.impact, dict) else None
    if not impact:
        raise ValueError("This clarification has no impact analysis to apply.")
    if impact.get("applied_to_brief_id"):
        raise ValueError("This clarification has already been applied to a brief.")

    brief = db.scalars(
        select(Brief)
        .where(Brief.project_id == question.project_id)
        .order_by(Brief.created_at.desc())
        .limit(1)
    ).first()
    if brief is None:
        raise ValueError("No brief exists for this project; generate one first.")

    from app.modules.briefs.service import clone_brief_as_draft, refresh_validation

    created_draft = False
    if brief.status in ("approved", "superseded"):
        brief = clone_brief_as_draft(db, brief, actor_user_id, reason="Clarification update")
        created_draft = True
    elif brief.status not in ("draft", "rejected"):
        raise ValueError(f"A {brief.status} brief cannot be updated.")

    if not brief.sections:
        raise ValueError(
            "The latest brief has no intelligent sections; regenerate the brief first."
        )

    sections = [section for section in brief.sections if isinstance(section, dict)]
    by_key = {section.get("key"): section for section in sections}
    applied: list[str] = []
    for change in impact.get("proposed_changes") or []:
        if not isinstance(change, dict):
            continue
        key = change.get("section_key")
        section = by_key.get(key)
        if section is None:
            continue
        items = section.setdefault("items", [])
        if not isinstance(items, list):
            continue
        item = {
            "text": change.get("text"),
            "provenance": "client_statement",
            "requires_review": True,
            "evidence": change.get("evidence") or [],
            "requirement_id": change.get("requirement_id"),
            "finding_id": change.get("finding_id"),
            "notes": change.get("notes"),
        }
        if any(
            isinstance(existing, dict)
            and existing.get("text") == item["text"]
            and existing.get("evidence") == item["evidence"]
            for existing in items
        ):
            continue
        items.append(item)
        applied.append(str(key))

    brief.sections = sections
    # JSON columns are mutated in place here, so mark them dirty explicitly.
    flag_modified(brief, "sections")
    refresh_validation(db, brief)

    impact["applied_to_brief_id"] = str(brief.id)
    impact["applied_at"] = _now().isoformat()
    impact["applied_sections"] = applied
    question.impact = impact
    flag_modified(question, "impact")

    _audit(
        db,
        question,
        action="clarification_impact_applied",
        actor_user_id=actor_user_id,
        new_value={
            "brief_id": str(brief.id),
            "created_new_draft": created_draft,
            "sections": applied,
        },
        reason="Accepted clarification applied to a brief draft",
    )
    db.flush()
    return {
        "question_id": str(question.id),
        "brief_id": str(brief.id),
        "brief_status": brief.status,
        "created_new_draft": created_draft,
        "applied_sections": applied,
        "completeness_score": brief.completeness_score,
        "validation": brief.validation,
    }


def responses_for(db: Session, question: ClarificationQuestion) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(ClarificationResponse)
        .where(ClarificationResponse.question_id == question.id)
        .order_by(ClarificationResponse.created_at)
    ).all()
    out: list[dict[str, Any]] = []
    for row in rows:
        source = db.get(ClientRequest, row.source_request_id)
        author = db.get(User, row.answered_by_id) if row.answered_by_id else None
        out.append(
            {
                "id": str(row.id),
                "source_id": str(row.source_request_id),
                "response_state": row.response_state,
                "text": source.raw_content if source is not None else None,
                "answered_by_id": str(row.answered_by_id) if row.answered_by_id else None,
                "answered_by": (author.email or author.display_name) if author is not None else None,
                "created_at": row.created_at.isoformat(),
            }
        )
    return out


__all__ = [
    "ENTITY",
    "SECTION_BY_CATEGORY",
    "analyse_impact",
    "apply_impact",
    "decide",
    "edit_question",
    "record_response",
    "responses_for",
    "start_review",
    "submit_for_client",
]
