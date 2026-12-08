"""C8: change detection, project-wide impact analysis and human review.

This extends the C7 clarification impact analysis instead of duplicating it:
clarification changes reuse the stored C7 impact (proposed updates, affected
sections) and add the project-wide dependency, evidence and risk view.

Guarantees:

* a change never edits a requirement, an evidence row or a brief by itself;
* an approved brief is never modified: applying proposed updates clones it
  into a new draft, exactly like the C7 apply step;
* confirmed dependency edges and possible semantic matches are reported
  separately, each with its own confidence and reason;
* effort, cost and schedule are never invented: when the project has no
  estimation data the report says so and lists what is missing;
* every transition writes an audit event.
"""

from __future__ import annotations

import re
import uuid
from collections import deque
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.models import (
    AuditEvent,
    Brief,
    ChangeImpact,
    ChangeRecord,
    ClarificationQuestion,
    ClientRequest,
    Project,
    Requirement,
    RequirementEvidence,
)
from app.models.brief import BriefVersion
from app.models.change import CHANGE_TYPES, IMPACT_TRANSITIONS
from app.models.dependency import (
    BLOCKING_DEPENDENCY_TYPES,
    RequirementDependency,
)
from app.models.scope import ScopeFinding
from app.modules.audit.service import record_event
from app.modules.clarifications.service import SECTION_BY_CATEGORY, SEMANTIC_MATCH_THRESHOLD

ENTITY = "change_record"
IMPACT_ENTITY = "change_impact"

#: Optional C8 additions to the C7 section map.
EXTRA_SECTION_BY_CATEGORY: dict[str, str] = {
    "objective": "objectives",
    "acceptance_criteria": "acceptance_criteria",
    "assumption": "assumptions",
    "tech_constraint": "constraints",
}

#: Token-overlap threshold used when embeddings are unavailable.
TOKEN_MATCH_THRESHOLD = 0.34
#: Maximum number of semantic "possible" matches per analysis.
SEMANTIC_MATCH_LIMIT = 5
#: Dependency traversal depth for indirect impact.
MAX_TRAVERSAL_DEPTH = 4


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _audit(
    db: Session,
    change: ChangeRecord,
    *,
    action: str,
    actor_user_id: uuid.UUID | None,
    old_value: dict[str, Any] | None = None,
    new_value: dict[str, Any] | None = None,
    reason: str | None = None,
    entity_type: str = ENTITY,
) -> None:
    record_event(
        db,
        workspace_id=change.workspace_id,
        project_id=change.project_id,
        action=action,
        entity_type=entity_type,
        entity_id=change.id,
        actor_user_id=actor_user_id,
        old_value=old_value,
        new_value=new_value,
        reason=reason,
    )


# ---------------------------------------------------------------------------
# Change recording
# ---------------------------------------------------------------------------


def record_change(
    db: Session,
    *,
    project_id: uuid.UUID,
    workspace_id: uuid.UUID,
    change_type: str,
    entity_type: str,
    entity_id: uuid.UUID | None = None,
    requirement_id: uuid.UUID | None = None,
    clarification_id: uuid.UUID | None = None,
    field_name: str | None = None,
    previous_value: dict[str, Any] | None = None,
    new_value: dict[str, Any] | None = None,
    reason: str | None = None,
    source_request_id: uuid.UUID | None = None,
    author_user_id: uuid.UUID | None = None,
    create_impact: bool = True,
) -> ChangeRecord:
    """Persist one detected change (and its undecided impact row)."""
    if change_type not in CHANGE_TYPES:
        raise ValueError(f"Unknown change type: {change_type}")
    change = ChangeRecord(
        workspace_id=workspace_id,
        project_id=project_id,
        change_type=change_type,
        entity_type=entity_type,
        entity_id=entity_id,
        requirement_id=requirement_id,
        clarification_id=clarification_id,
        field_name=field_name[:60] if field_name else None,
        previous_value=previous_value,
        new_value=new_value,
        reason=(reason or "").strip()[:4000] or None,
        source_request_id=source_request_id,
        author_user_id=author_user_id,
        detected_at=_now(),
    )
    db.add(change)
    db.flush()
    if create_impact:
        db.add(
            ChangeImpact(
                workspace_id=workspace_id,
                project_id=project_id,
                change_id=change.id,
                status="detected",
                created_by_id=author_user_id,
            )
        )
    _audit(
        db,
        change,
        action="change_detected",
        actor_user_id=author_user_id,
        new_value={
            "change_type": change_type,
            "entity_type": entity_type,
            "requirement_id": str(requirement_id) if requirement_id else None,
        },
        reason=reason,
    )
    db.flush()
    return change


def record_requirement_diff(
    db: Session,
    *,
    requirement: Requirement,
    previous: dict[str, Any],
    new: dict[str, Any],
    reason: str | None,
    author_user_id: uuid.UUID | None,
    change_type: str = "modification",
    source_request_id: uuid.UUID | None = None,
) -> ChangeRecord | None:
    """Record the fields that actually changed on one requirement."""
    changed = {
        key: {"previous": previous.get(key), "new": new.get(key)}
        for key in new
        if previous.get(key) != new.get(key)
    }
    if not changed:
        return None
    return record_change(
        db,
        project_id=requirement.project_id,
        workspace_id=requirement.workspace_id,
        change_type=change_type,
        entity_type="requirement",
        entity_id=requirement.id,
        requirement_id=requirement.id,
        field_name=",".join(sorted(changed))[:60],
        previous_value={key: value["previous"] for key, value in changed.items()},
        new_value={key: value["new"] for key, value in changed.items()},
        reason=reason,
        source_request_id=source_request_id,
        author_user_id=author_user_id,
    )


# ---------------------------------------------------------------------------
# Reads
# ---------------------------------------------------------------------------


def change_impact(db: Session, change: ChangeRecord) -> ChangeImpact | None:
    return db.scalars(
        select(ChangeImpact).where(ChangeImpact.change_id == change.id)
    ).first()


def list_changes(
    db: Session,
    project_id: uuid.UUID,
    *,
    change_type: str | None = None,
    status: str | None = None,
    entity_type: str | None = None,
) -> list[ChangeRecord]:
    stmt = select(ChangeRecord).where(ChangeRecord.project_id == project_id)
    if change_type:
        stmt = stmt.where(ChangeRecord.change_type == change_type)
    if entity_type:
        stmt = stmt.where(ChangeRecord.entity_type == entity_type)
    if status:
        stmt = stmt.join(ChangeImpact, ChangeImpact.change_id == ChangeRecord.id).where(
            ChangeImpact.status == status
        )
    stmt = stmt.order_by(ChangeRecord.created_at.desc(), ChangeRecord.id)
    return list(db.scalars(stmt).all())


def status_counts(db: Session, project_id: uuid.UUID) -> dict[str, int]:
    rows = db.scalars(
        select(ChangeImpact).where(ChangeImpact.project_id == project_id)
    ).all()
    counts: dict[str, int] = {}
    for row in rows:
        counts[row.status] = counts.get(row.status, 0) + 1
    return counts


def history(db: Session, change: ChangeRecord) -> list[dict[str, Any]]:
    events = db.scalars(
        select(AuditEvent)
        .where(AuditEvent.entity_id == change.id)
        .order_by(AuditEvent.created_at)
    ).all()
    return [
        {
            "id": str(event.id),
            "action": event.action,
            "actor_user_id": str(event.actor_user_id) if event.actor_user_id else None,
            "reason": event.reason,
            "created_at": event.created_at.isoformat() if event.created_at else None,
        }
        for event in events
    ]


def serialize(db: Session, change: ChangeRecord) -> dict[str, Any]:
    impact = change_impact(db, change)
    requirement = (
        db.get(Requirement, change.requirement_id) if change.requirement_id else None
    )
    author = None
    if change.author_user_id:
        from app.models import User

        user = db.get(User, change.author_user_id)
        if user is not None:
            author = user.display_name or user.email
    return {
        "id": str(change.id),
        "project_id": str(change.project_id),
        "change_type": change.change_type,
        "entity_type": change.entity_type,
        "entity_id": str(change.entity_id) if change.entity_id else None,
        "requirement_id": str(change.requirement_id) if change.requirement_id else None,
        "requirement_statement": requirement.statement if requirement else None,
        "clarification_id": (
            str(change.clarification_id) if change.clarification_id else None
        ),
        "field_name": change.field_name,
        "previous_value": change.previous_value,
        "new_value": change.new_value,
        "reason": change.reason,
        "source_request_id": (
            str(change.source_request_id) if change.source_request_id else None
        ),
        "author": author,
        "author_user_id": str(change.author_user_id) if change.author_user_id else None,
        "detected_at": change.detected_at.isoformat() if change.detected_at else None,
        "created_at": change.created_at.isoformat() if change.created_at else None,
        "status": impact.status if impact else "detected",
        "impact_id": str(impact.id) if impact else None,
        "impact": impact.report if impact else None,
        "decision": (
            {
                "reason": impact.decision_reason,
                "decided_at": impact.decided_at.isoformat() if impact.decided_at else None,
                "decided_by_id": (
                    str(impact.decided_by_id) if impact.decided_by_id else None
                ),
            }
            if impact
            else None
        ),
        "applied_to_brief_id": (
            str(impact.applied_to_brief_id)
            if impact and impact.applied_to_brief_id
            else None
        ),
        "history": history(db, change),
    }


# ---------------------------------------------------------------------------
# Impact analysis
# ---------------------------------------------------------------------------


def _active_requirements(db: Session, project_id: uuid.UUID) -> list[Requirement]:
    return list(
        db.scalars(
            select(Requirement).where(
                Requirement.project_id == project_id,
                Requirement.archived_at.is_(None),
            )
        ).all()
    )


def _project_dependencies(
    db: Session, project_id: uuid.UUID
) -> list[RequirementDependency]:
    return list(
        db.scalars(
            select(RequirementDependency).where(
                RequirementDependency.project_id == project_id
            )
        ).all()
    )


def _summary(change: ChangeRecord, requirement: Requirement | None) -> str:
    previous = change.previous_value or {}
    new = change.new_value or {}
    if change.entity_type == "requirement" and requirement is not None:
        if change.change_type == "addition":
            return f"Requirement added: {requirement.statement}"
        if change.change_type == "removal":
            return f"Requirement removed: {requirement.statement}"
        if change.change_type == "reversion":
            return f"Requirement restored: {requirement.statement}"
        pieces = []
        for field, value in new.items():
            pieces.append(f"{field}: '{previous.get(field)}' -> '{value}'")
        detail = "; ".join(pieces) if pieces else requirement.statement
        return f"Requirement changed ({detail})"[:2000]
    if change.entity_type == "dependency":
        source = new.get("source") or previous.get("source")
        target = new.get("target") or previous.get("target")
        return (
            f"Dependency {change.change_type}: {source} -> {target}"
        )[:2000]
    if change.entity_type == "clarification":
        return f"Client clarification accepted: {new.get('question') or previous.get('question') or ''}"[
            :2000
        ]
    if change.entity_type == "project":
        fields = ", ".join(sorted(new)) or "project metadata"
        return f"Project details changed ({fields})"[:2000]
    return f"{change.entity_type} {change.change_type}"[:2000]


def _tokens(text: str) -> set[str]:
    return {word for word in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(word) > 3}


def _token_similarity(left: str, right: str) -> float:
    a, b = _tokens(left), _tokens(right)
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _semantic_matches(
    text: str, candidates: list[Requirement]
) -> tuple[list[tuple[Requirement, float, str]], str]:
    """Possible semantic matches, with the method actually used."""
    if not text.strip() or not candidates:
        return [], "none"
    try:
        from app.modules.embeddings import service as embedding_module

        service = embedding_module.get_embedding_service()
        if service is not None and service.is_available():
            scored = service.compare_to_candidates(text, [r.statement for r in candidates])
            by_statement = {r.statement: r for r in candidates}
            matches = [
                (by_statement[statement], score, "embedding_similarity")
                for statement, score in scored
                if score >= SEMANTIC_MATCH_THRESHOLD and statement in by_statement
            ]
            return matches[:SEMANTIC_MATCH_LIMIT], "embedding_similarity"
    except Exception:
        pass
    scored_tokens = [
        (requirement, _token_similarity(text, requirement.statement))
        for requirement in candidates
    ]
    matches = [
        (requirement, score, "token_overlap")
        for requirement, score in scored_tokens
        if score >= TOKEN_MATCH_THRESHOLD
    ]
    matches.sort(key=lambda row: row[1], reverse=True)
    return matches[:SEMANTIC_MATCH_LIMIT], "token_overlap"


def _cycle_paths(
    adjacency: dict[uuid.UUID, list[uuid.UUID]], seed: uuid.UUID
) -> list[list[uuid.UUID]]:
    """Simple cycles up to ``MAX_TRAVERSAL_DEPTH`` edges through ``seed``."""
    paths: list[list[uuid.UUID]] = []
    seen: set[tuple[str, ...]] = set()

    def walk(node: uuid.UUID, path: list[uuid.UUID]) -> None:
        if len(path) > MAX_TRAVERSAL_DEPTH:
            return
        for nxt in adjacency.get(node, []):
            if nxt == seed and len(path) >= 2:
                key = tuple(sorted(str(item) for item in path))
                if key not in seen:
                    seen.add(key)
                    paths.append(list(path))
            elif nxt not in path:
                path.append(nxt)
                walk(nxt, path)
                path.pop()

    walk(seed, [seed])
    return paths


def _brief_items_for(
    brief: Brief | None, requirement_ids: set[uuid.UUID], text: str
) -> tuple[list[dict[str, Any]], list[str]]:
    """Brief sections whose items reference an affected requirement or text."""
    if brief is None or not isinstance(brief.sections, list):
        return [], []
    tokens = _tokens(text)
    sections: list[dict[str, Any]] = []
    keys: list[str] = []
    for section in brief.sections:
        if not isinstance(section, dict):
            continue
        matched: list[str] = []
        for item in section.get("items") or []:
            if not isinstance(item, dict):
                continue
            item_requirement = item.get("requirement_id")
            try:
                linked_id = uuid.UUID(str(item_requirement)) if item_requirement else None
            except (ValueError, TypeError):
                linked_id = None
            shared = tokens & _tokens(str(item.get("text") or ""))
            if (linked_id is not None and linked_id in requirement_ids) or len(shared) >= 3:
                matched.append(str(item.get("text") or ""))
        if matched:
            key = str(section.get("key"))
            keys.append(key)
            sections.append(
                {
                    "key": key,
                    "title": section.get("title") or key,
                    "items": matched[:5],
                }
            )
    return sections, keys


def build_report(db: Session, change: ChangeRecord) -> dict[str, Any]:
    """Build the structured C8 report. Pure read: changes nothing."""
    project = db.get(Project, change.project_id)
    if project is None:
        raise ValueError("Project not found for this change.")

    requirements = _active_requirements(db, change.project_id)
    by_id = {requirement.id: requirement for requirement in requirements}
    dependencies = _project_dependencies(db, change.project_id)

    changed_requirement = (
        db.get(Requirement, change.requirement_id) if change.requirement_id else None
    )
    summary = _summary(change, changed_requirement)
    change_text = " ".join(
        part
        for part in (
            summary,
            changed_requirement.statement if changed_requirement else None,
            str(change.new_value or ""),
        )
        if part
    )

    seeds: set[uuid.UUID] = set()
    if change.requirement_id and change.requirement_id in by_id:
        seeds.add(change.requirement_id)
    if change.clarification_id:
        question = db.get(ClarificationQuestion, change.clarification_id)
        if question is not None:
            if question.requirement_id in by_id:
                seeds.add(question.requirement_id)
            if question.finding_id:
                finding = db.get(ScopeFinding, question.finding_id)
                if finding is not None:
                    for candidate in (finding.requirement_id, finding.related_requirement_id):
                        if candidate in by_id:
                            seeds.add(candidate)

    # A removed requirement is archived, so add it back explicitly: the change is
    # still about it and its dependency edges and evidence must be reported.
    if changed_requirement is not None and changed_requirement.id not in by_id:
        by_id[changed_requirement.id] = changed_requirement
        seeds.add(changed_requirement.id)

    adjacency: dict[uuid.UUID, list[uuid.UUID]] = {}
    reverse: dict[uuid.UUID, list[uuid.UUID]] = {}
    blocking_edges = [
        dependency
        for dependency in dependencies
        if dependency.dependency_type in BLOCKING_DEPENDENCY_TYPES
        and dependency.status in ("active", "suggested")
    ]
    for dependency in blocking_edges:
        adjacency.setdefault(dependency.source_requirement_id, []).append(
            dependency.target_requirement_id
        )
        reverse.setdefault(dependency.target_requirement_id, []).append(
            dependency.source_requirement_id
        )

    # Direct impact: 1 hop over the confirmed dependency graph.
    direct: dict[uuid.UUID, dict[str, Any]] = {}
    for seed in seeds:
        for neighbour in adjacency.get(seed, []):
            if neighbour in by_id and neighbour not in seeds:
                direct.setdefault(
                    neighbour,
                    {
                        "relationship": "confirmed",
                        "method": "dependency_graph",
                        "confidence": 0.9,
                        "confidence_reason": "Active dependency edge points to this requirement.",
                        "direction": "downstream",
                    },
                )
        for neighbour in reverse.get(seed, []):
            if neighbour in by_id and neighbour not in seeds:
                direct.setdefault(
                    neighbour,
                    {
                        "relationship": "confirmed",
                        "method": "dependency_graph",
                        "confidence": 0.85,
                        "confidence_reason": "This requirement is a recorded prerequisite of the changed one.",
                        "direction": "upstream",
                    },
                )

    # Indirect impact: BFS over the same graph, distance >= 2. Direct neighbours
    # are traversed too, but only their successors count as indirect.
    indirect: dict[uuid.UUID, dict[str, Any]] = {}
    visited: set[uuid.UUID] = set(seeds)
    queue: deque[tuple[uuid.UUID, int]] = deque(
        (seed, 0) for seed in seeds
    )
    while queue:
        node, depth = queue.popleft()
        if depth >= MAX_TRAVERSAL_DEPTH:
            continue
        for neighbour in adjacency.get(node, []) + reverse.get(node, []):
            if neighbour in visited or neighbour not in by_id:
                continue
            visited.add(neighbour)
            next_depth = depth + 1
            if neighbour not in direct:
                indirect[neighbour] = {
                    "relationship": "confirmed",
                    "method": "dependency_graph",
                    "confidence": 0.7,
                    "confidence_reason": (
                        f"Reachable from the change through {next_depth} dependency hop(s)."
                    ),
                    "direction": "indirect",
                }
            queue.append((neighbour, next_depth))

    # Possible semantic matches for requirements outside the graph result.
    candidates = [
        requirement
        for requirement in requirements
        if requirement.id not in seeds
        and requirement.id not in direct
        and requirement.id not in indirect
    ]
    matches, method = _semantic_matches(change_text, candidates)
    for requirement, score, match_method in matches:
        confidence_reason = (
            "Statement text is close to the change, but this is not a recorded dependency."
            if match_method == "embedding_similarity"
            else "Shared significant terms only; this is not a recorded dependency and needs review."
        )
        indirect[requirement.id] = {
            "relationship": "possible",
            "method": match_method,
            "confidence": round(float(score), 3),
            "confidence_reason": confidence_reason,
            "direction": "semantic",
        }

    def _row(requirement: Requirement, meta: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": str(requirement.id),
            "statement": requirement.statement,
            "status": requirement.status,
            "category": requirement.category,
            "version": requirement.version,
            **meta,
        }

    direct_rows = [
        _row(by_id[rid], meta) for rid, meta in direct.items() if rid in by_id
    ]
    indirect_rows = [
        _row(by_id[rid], meta) for rid, meta in indirect.items() if rid in by_id
    ]
    affected_ids = set(seeds) | set(direct) | set(indirect)
    affected_requirements = [by_id[rid] for rid in affected_ids if rid in by_id]

    # Affected dependency edges, and edges that may now be invalid.
    affected_dependencies: list[dict[str, Any]] = []
    invalid_dependencies: list[dict[str, Any]] = []
    for dependency in dependencies:
        if (
            dependency.source_requirement_id not in affected_ids
            and dependency.target_requirement_id not in affected_ids
        ):
            continue
        source = by_id.get(dependency.source_requirement_id)
        target = by_id.get(dependency.target_requirement_id)
        row = {
            "id": str(dependency.id),
            "source_requirement_id": str(dependency.source_requirement_id),
            "target_requirement_id": str(dependency.target_requirement_id),
            "dependency_type": dependency.dependency_type,
            "status": dependency.status,
            "explanation": dependency.explanation,
        }
        affected_dependencies.append(row)
        if (source is None or source.archived_at is not None) or (
            target is None or target.archived_at is not None
        ):
            invalid_dependencies.append(
                {**row, "reason": "One side of the dependency is archived or no longer active."}
            )
        elif dependency.status == "rejected":
            invalid_dependencies.append(
                {**row, "reason": "The dependency was rejected and no longer supports the change."}
            )

    # Cycle risk anywhere in the affected set (the change can expose a loop).
    cycle_rows: list[dict[str, Any]] = []
    seen_cycles: set[tuple[str, ...]] = set()
    for node in set(seeds) | set(direct) | set(indirect):
        for path in _cycle_paths(adjacency, node):
            key = tuple(sorted(str(item) for item in path))
            if key in seen_cycles:
                continue
            seen_cycles.add(key)
            cycle_rows.append(
                {
                    "path": [str(item) for item in path],
                    "statements": [
                        by_id[item].statement if item in by_id else str(item)
                        for item in path
                    ],
                }
            )

    # Findings still open around the affected requirements.
    findings = db.scalars(
        select(ScopeFinding).where(ScopeFinding.project_id == change.project_id)
    ).all()
    affected_finding_ids = affected_ids | seeds
    affected_findings = [
        finding
        for finding in findings
        if finding.requirement_id in affected_finding_ids
        or finding.related_requirement_id in affected_finding_ids
        or (change.clarification_id and finding.id == _clarification_finding_id(db, change))
    ]

    # Latest brief and its affected sections.
    latest_brief = db.scalars(
        select(Brief)
        .where(Brief.project_id == change.project_id)
        .order_by(Brief.created_at.desc())
        .limit(1)
    ).first()
    section_keys: list[str] = []
    for requirement in affected_requirements:
        key = SECTION_BY_CATEGORY.get(requirement.category) or EXTRA_SECTION_BY_CATEGORY.get(
            requirement.category
        )
        if key and key not in section_keys:
            section_keys.append(key)
    for finding in affected_findings:
        key = "risks_conflicts" if finding.kind in {"conflict", "risk"} else "open_questions"
        if key not in section_keys:
            section_keys.append(key)
    brief_sections, matched_keys = _brief_items_for(
        latest_brief, affected_ids, change_text
    )
    for key in matched_keys:
        if key not in section_keys:
            section_keys.append(key)
    if not section_keys:
        section_keys.append("open_questions")

    # Evidence that may need revalidation (never changed here).
    evidence_rows: list[dict[str, Any]] = []
    for requirement in affected_requirements:
        rows = db.scalars(
            select(RequirementEvidence).where(
                RequirementEvidence.requirement_id == requirement.id
            )
        ).all()
        for evidence in rows:
            requires_revalidation = (
                evidence.requirement_id == change.requirement_id
                and change.change_type in {"modification", "removal"}
            ) or requirement.archived_at is not None
            evidence_rows.append(
                {
                    "evidence_id": str(evidence.id),
                    "requirement_id": str(requirement.id),
                    "quote": evidence.quote,
                    "verification_status": evidence.verification_status,
                    "source_request_id": str(evidence.source_request_id),
                    "requires_revalidation": requires_revalidation,
                    "warning": (
                        "The verified quotation supports the previous wording; "
                        "review whether it still supports the changed requirement. "
                        "Evidence is never rewritten automatically."
                        if requires_revalidation
                        else None
                    ),
                }
            )

    # Clarification impact from C7 is reused, not recomputed.
    clarification_impact: dict[str, Any] | None = None
    if change.clarification_id:
        question = db.get(ClarificationQuestion, change.clarification_id)
        if question is not None and isinstance(question.impact, dict):
            clarification_impact = {
                "question_id": str(question.id),
                "answer_excerpt": question.impact.get("answer_excerpt"),
                "affected_brief_sections": question.impact.get(
                    "affected_brief_sections"
                ),
                "proposed_changes": question.impact.get("proposed_changes") or [],
            }
            for key in question.impact.get("affected_brief_sections") or []:
                if key and key not in section_keys:
                    section_keys.append(key)

    # Deliverables affected by the change.
    deliverables = [
        _row(requirement, {"relationship": "affected"})
        for requirement in affected_requirements
        if requirement.category in {"deliverable", "feature"}
    ]

    # Estimation is only reported when the project actually holds the data.
    estimation = {
        "quantified": False,
        "effort": None,
        "timeline": None,
        "cost": None,
        "missing_data": [
            "estimated effort per requirement or section",
            "delivery schedule and milestones",
            "budget or agreed day rate",
        ],
        "note": (
            "This project has no effort, schedule or budget data, so the impact "
            "cannot yet be quantified. Add estimates or milestones before the "
            "effect on effort, timeline or cost can be stated."
        ),
    }

    scope_impact = [
        f"{len(affected_requirements)} requirement(s) may be affected "
        f"({len(direct_rows)} direct, {len(indirect_rows)} indirect/possible).",
        f"{len(deliverables)} deliverable or feature requirement(s) are in the affected set.",
        f"{len(brief_sections)} brief section(s) contain affected content.",
    ]
    if change.change_type == "removal":
        scope_impact.append("A removal shrinks scope only after an explicit owner decision.")
    if change.change_type == "addition":
        scope_impact.append("An addition expands scope only after an explicit owner decision.")

    risk_impact: list[dict[str, Any]] = []
    if invalid_dependencies:
        risk_impact.append(
            {
                "severity": "high",
                "detail": f"{len(invalid_dependencies)} dependency link(s) reference archived or rejected requirements.",
            }
        )
    if cycle_rows:
        risk_impact.append(
            {
                "severity": "high",
                "detail": f"{len(cycle_rows)} circular dependency path(s) pass through the changed requirement.",
            }
        )
    if any(row["requires_revalidation"] for row in evidence_rows):
        risk_impact.append(
            {
                "severity": "medium",
                "detail": "Verified evidence may not support the new wording and must be re-reviewed.",
            }
        )
    if affected_findings:
        risk_impact.append(
            {
                "severity": "medium",
                "detail": f"{len(affected_findings)} unresolved finding(s) are linked to the affected requirements.",
            }
        )
    if not risk_impact:
        risk_impact.append(
            {"severity": "low", "detail": "No structural or evidence risk was detected."}
        )

    approvals = ["Project owner must review and accept this impact report."]
    if latest_brief is not None and latest_brief.status == "approved":
        approvals.append(
            "The latest brief is approved: proposed updates create a NEW draft and "
            "must pass the normal approval workflow before publishing."
        )
    if any(
        requirement.status in {"confirmed", "approved"} for requirement in affected_requirements
    ):
        approvals.append(
            "Confirmed requirements in the affected set need re-review before their "
            "status is relied on again."
        )

    proposed_updates = _proposed_updates(
        change=change,
        summary=summary,
        changed_requirement=changed_requirement,
        section_keys=section_keys,
        source_request_id=change.source_request_id,
        clarification_impact=clarification_impact,
    )

    recommended_actions = [
        "Review the directly affected requirements first; they are supported by recorded dependency edges.",
        "Check each possible semantic match before treating it as a real dependency.",
        "Revalidate the flagged evidence quotations against the changed requirement.",
    ]
    if latest_brief is not None:
        recommended_actions.append(
            "Regenerate or update the affected brief sections, then re-run brief validation."
        )
    if approvals:
        recommended_actions.append("Record the owner decision so the audit trail names the approver.")
    if not estimation["quantified"]:
        recommended_actions.append(
            "Provide effort, schedule or budget data if a quantified impact is needed."
        )

    confirmed_count = len(direct_rows) + len(indirect_rows)
    possible_count = sum(1 for row in indirect_rows if row["relationship"] == "possible")
    score = min(1.0, 0.4 + 0.1 * len(direct_rows) + 0.05 * len(indirect_rows))
    confidence = {
        "level": "high" if direct_rows or cycle_rows or invalid_dependencies else (
            "medium" if confirmed_count else "low"
        ),
        "score": round(score, 2),
        "reasons": [
            "Direct relationships come from recorded dependency edges.",
            f"{possible_count} possible relationship(s) come from semantic text matching only.",
            "No numeric effort, cost or schedule estimate is available.",
        ],
    }

    return {
        "version": 1,
        "change_id": str(change.id),
        "change_summary": summary,
        "change_type": change.change_type,
        "entity_type": change.entity_type,
        "field_name": change.field_name,
        "previous_value": change.previous_value,
        "new_value": change.new_value,
        "reason": change.reason,
        "source_reference": (
            {"source_request_id": str(change.source_request_id)}
            if change.source_request_id
            else None
        ),
        "direct_requirements": direct_rows,
        "indirect_requirements": indirect_rows,
        "affected_requirement_ids": [str(rid) for rid in affected_ids],
        "affected_requirements": [
            _row(requirement, {"relationship": "direct" if requirement.id in seeds else "affected"})
            for requirement in affected_requirements
        ],
        "deliverables": deliverables,
        "dependencies": affected_dependencies,
        "invalid_dependencies": invalid_dependencies,
        "cycles": cycle_rows,
        "findings": [
            {
                "id": str(finding.id),
                "kind": finding.kind,
                "title": finding.title,
                "status": finding.status,
                "priority": finding.priority,
            }
            for finding in affected_findings
        ],
        "brief": {
            "brief_id": str(latest_brief.id) if latest_brief else None,
            "brief_status": latest_brief.status if latest_brief else None,
            "affected_sections": section_keys,
            "section_details": brief_sections,
        },
        "evidence": evidence_rows,
        "clarification": clarification_impact,
        "scope_impact": scope_impact,
        "risk_impact": risk_impact,
        "estimation": estimation,
        "approvals": approvals,
        "recommended_actions": recommended_actions,
        "confidence": confidence,
        "proposed_updates": proposed_updates,
        "requires_human_review": True,
        "semantic_method": method,
    }


def _clarification_finding_id(
    db: Session, change: ChangeRecord
) -> uuid.UUID | None:
    question = db.get(ClarificationQuestion, change.clarification_id)
    return question.finding_id if question is not None else None


def _proposed_updates(
    *,
    change: ChangeRecord,
    summary: str,
    changed_requirement: Requirement | None,
    section_keys: list[str],
    source_request_id: uuid.UUID | None,
    clarification_impact: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    evidence = (
        [
            {
                "evidence_id": None,
                "source_id": str(source_request_id),
                "source_label": "Change reference",
                "quote": summary[:400],
                "char_start": 0,
                "char_end": len(summary[:400]),
                "verification_status": "unverified",
                "match_kind": "none",
                "page": None,
                "section": None,
            }
        ]
        if source_request_id
        else []
    )
    updates: list[dict[str, Any]] = []
    for key in section_keys:
        text = f"Change impact review: {summary}"
        if changed_requirement is not None:
            if change.change_type == "removal":
                text = f"Change impact review: removed requirement '{changed_requirement.statement}'"
            elif change.change_type in {"addition", "reversion"}:
                text = f"Change impact review: requirement '{changed_requirement.statement}'"
        updates.append(
            {
                "section_key": key,
                "text": text[:1000],
                "provenance": "suggestion",
                "requires_review": True,
                "evidence": evidence,
                "requirement_id": (
                    str(changed_requirement.id) if changed_requirement else None
                ),
                "finding_id": None,
                "notes": (
                    "Generated by the change impact analysis. It is not verified "
                    "evidence and must be reviewed before it becomes part of a brief."
                ),
            }
        )
    if clarification_impact:
        for proposed in clarification_impact.get("proposed_changes") or []:
            if isinstance(proposed, dict) and proposed.get("section_key"):
                updates.append({**proposed, "requires_review": True})
    # Deduplicate identical proposed items.
    seen: set[tuple[str, str]] = set()
    unique: list[dict[str, Any]] = []
    for update in updates:
        key = (str(update.get("section_key")), str(update.get("text")))
        if key in seen:
            continue
        seen.add(key)
        unique.append(update)
    return unique


def analyse(db: Session, change: ChangeRecord, *, actor_user_id: uuid.UUID | None) -> ChangeImpact:
    """Generate (or regenerate) the impact report for one change."""
    impact = change_impact(db, change)
    if impact is None:
        impact = ChangeImpact(
            workspace_id=change.workspace_id,
            project_id=change.project_id,
            change_id=change.id,
            status="detected",
            created_by_id=actor_user_id,
        )
        db.add(impact)
        db.flush()
    if impact.status in {"accepted", "applied", "rejected"}:
        raise ValueError(
            f"This impact assessment is {impact.status}; re-run is not allowed."
        )

    report = build_report(db, change)
    impact.report = report
    impact.status = "analysed"
    _audit(
        db,
        change,
        action="change_analysed",
        actor_user_id=actor_user_id,
        new_value={"status": impact.status},
        entity_type=IMPACT_ENTITY,
    )
    flag_modified(impact, "report")
    db.flush()
    return impact


def start_review(
    db: Session, impact: ChangeImpact, *, actor_user_id: uuid.UUID | None
) -> ChangeImpact:
    if impact.status not in {"detected", "analysed", "changes_requested"}:
        raise ValueError(f"Cannot start review from {impact.status}.")
    if impact.status == "detected":
        impact.report = build_report(db, _change(db, impact))
    impact.status = "under_review"
    change = _change(db, impact)
    _audit(
        db,
        change,
        action="change_under_review",
        actor_user_id=actor_user_id,
        new_value={"status": impact.status},
        entity_type=IMPACT_ENTITY,
    )
    db.flush()
    return impact


def decide(
    db: Session,
    impact: ChangeImpact,
    *,
    action: str,
    reason: str,
    actor_user_id: uuid.UUID | None,
) -> ChangeImpact:
    """Accept, reject or request changes on an impact report."""
    if action not in {"accept", "reject", "request_changes"}:
        raise ValueError("action must be accept, reject or request_changes.")
    if len(reason.strip()) < 3:
        raise ValueError("A decision requires a reason of at least 3 characters.")
    target = {
        "accept": "accepted",
        "reject": "rejected",
        "request_changes": "changes_requested",
    }[action]
    allowed = IMPACT_TRANSITIONS.get(impact.status, set())
    if target not in allowed:
        raise ValueError(
            f"Invalid impact transition: {impact.status} -> {target}. Analyse the change first."
        )
    if not impact.report:
        raise ValueError("There is no impact report to decide on.")

    impact.status = target
    impact.decision_reason = reason.strip()[:2000]
    impact.decided_by_id = actor_user_id
    impact.decided_at = _now()
    change = _change(db, impact)
    _audit(
        db,
        change,
        action=f"change_{target}",
        actor_user_id=actor_user_id,
        old_value={"status": "analysed"},
        new_value={"status": target, "decision_reason": impact.decision_reason},
        reason=reason.strip(),
        entity_type=IMPACT_ENTITY,
    )
    db.flush()
    return impact


def _change(db: Session, impact: ChangeImpact) -> ChangeRecord:
    change = db.get(ChangeRecord, impact.change_id)
    if change is None:
        raise ValueError("The change record for this impact no longer exists.")
    return change


def apply_impact(
    db: Session, impact: ChangeImpact, *, actor_user_id: uuid.UUID | None
) -> dict[str, Any]:
    """Apply accepted proposed updates to a brief draft (never to an approved brief)."""
    if impact.status != "accepted":
        raise ValueError("Only an accepted impact report can be applied.")
    if impact.applied_to_brief_id is not None:
        raise ValueError("This impact report has already been applied.")
    report = impact.report if isinstance(impact.report, dict) else None
    if not report:
        raise ValueError("This impact report is empty.")
    updates = [
        update
        for update in report.get("proposed_updates") or []
        if isinstance(update, dict) and update.get("section_key")
    ]
    if not updates:
        raise ValueError("The impact report contains no proposed updates.")

    change = _change(db, impact)
    brief = db.scalars(
        select(Brief)
        .where(Brief.project_id == change.project_id)
        .order_by(Brief.created_at.desc())
        .limit(1)
    ).first()
    if brief is None:
        raise ValueError("No brief exists for this project; generate one first.")

    from app.modules.briefs.service import clone_brief_as_draft, refresh_validation

    created_draft = False
    if brief.status in {"approved", "superseded"}:
        brief = clone_brief_as_draft(
            db, brief, actor_user_id, reason="Change impact update"
        )
        created_draft = True
    elif brief.status not in {"draft", "rejected"}:
        raise ValueError(f"A {brief.status} brief cannot be updated.")
    if not brief.sections:
        raise ValueError(
            "The latest brief has no intelligent sections; regenerate the brief first."
        )

    sections = [section for section in brief.sections if isinstance(section, dict)]
    by_key = {section.get("key"): section for section in sections}
    applied_sections: list[str] = []
    for update in updates:
        section = by_key.get(update.get("section_key"))
        if section is None:
            continue
        items = section.setdefault("items", [])
        if not isinstance(items, list):
            continue
        item = {
            "text": update.get("text"),
            "provenance": update.get("provenance") or "suggestion",
            "requires_review": True,
            "evidence": update.get("evidence") or [],
            "requirement_id": update.get("requirement_id"),
            "finding_id": update.get("finding_id"),
            "notes": update.get("notes"),
        }
        if any(
            isinstance(existing, dict) and existing.get("text") == item["text"]
            for existing in items
        ):
            continue
        items.append(item)
        key = str(update.get("section_key"))
        if key not in applied_sections:
            applied_sections.append(key)

    brief.sections = sections
    flag_modified(brief, "sections")
    refresh_validation(db, brief)

    impact.status = "applied"
    impact.applied_to_brief_id = brief.id
    impact.applied_at = _now()
    _audit(
        db,
        change,
        action="change_impact_applied",
        actor_user_id=actor_user_id,
        new_value={
            "brief_id": str(brief.id),
            "created_new_draft": created_draft,
            "sections": applied_sections,
        },
        reason="Accepted change impact applied to a brief draft",
        entity_type=IMPACT_ENTITY,
    )
    db.flush()
    return {
        "change_id": str(change.id),
        "impact_id": str(impact.id),
        "brief_id": str(brief.id),
        "brief_status": brief.status,
        "created_new_draft": created_draft,
        "applied_sections": applied_sections,
        "completeness_score": brief.completeness_score,
        "validation": brief.validation,
    }


def brief_version_count(db: Session, brief_id: uuid.UUID) -> int:
    """Number of preserved versions (used by the report and by tests)."""
    return len(
        db.scalars(
            select(BriefVersion).where(BriefVersion.brief_id == brief_id)
        ).all()
    )


__all__ = [
    "ENTITY",
    "IMPACT_ENTITY",
    "TOKEN_MATCH_THRESHOLD",
    "analyse",
    "apply_impact",
    "build_report",
    "change_impact",
    "decide",
    "history",
    "list_changes",
    "record_change",
    "record_requirement_diff",
    "serialize",
    "start_review",
    "status_counts",
]
