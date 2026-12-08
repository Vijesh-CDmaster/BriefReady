"""Detect, persist and resolve scope findings for one project."""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ClientRequest, Project, Requirement, User
from app.models.audit_event import AuditEvent
from app.models.scope import ScopeFinding
from app.modules.analysis.scope import build_report
from app.modules.audit.service import record_event


FINDING_ENTITY = "scope_finding"

# Valid lifecycle transitions (Milestone 2).
VALID_TRANSITIONS: dict[str, set[str]] = {
    "open": {"under_review", "resolved", "dismissed", "not_applicable"},
    "under_review": {"resolved", "dismissed", "not_applicable", "open"},
    "resolved": set(),
    "dismissed": set(),
    "not_applicable": set(),
}


def _fingerprint(kind: str, key: str) -> str:
    return hashlib.sha256(f"{kind}:{key}".encode("utf-8")).hexdigest()[:40]


def _existing(db: Session, project_id: uuid.UUID) -> dict[str, ScopeFinding]:
    rows = db.scalars(
        select(ScopeFinding).where(ScopeFinding.project_id == project_id)
    ).all()
    return {row.fingerprint: row for row in rows}


def _priority_to_severity(priority: str) -> str:
    return {"blocker": "critical", "high": "high", "medium": "medium", "low": "low"}.get(
        priority, "medium"
    )


SEMANTIC_LINK_THRESHOLD = 0.75


def _embedding_service():
    try:
        from app.modules.embeddings import service as _emb

        return _emb.get_embedding_service()
    except Exception:
        return None


def _link_requirement(
    db: Session, project_id: uuid.UUID, quote: str | None
) -> uuid.UUID | None:
    """Best-effort link to a requirement whose statement overlaps the finding.

    Substring containment is tried first (rules-based). When that fails, a
    conservative semantic-similarity fallback is used, and ``None`` is returned
    when confidence is insufficient so no relationship is fabricated.
    """
    if not quote:
        return None
    lowered = quote.strip().lower()
    if len(lowered) < 8:
        return None
    requirements = db.scalars(
        select(Requirement).where(Requirement.project_id == project_id)
    ).all()
    # Lexical first pass.
    for req in requirements:
        stmt = (req.statement or "").lower()
        if lowered in stmt or stmt in lowered:
            return req.id

    # Semantic fallback.
    candidates = [req for req in requirements if (req.statement or "").strip()]
    if not candidates:
        return None
    try:
        from app.modules.embeddings import service as _emb

        service = _embedding_service()
        if service is None or not service.is_available():
            return None
        texts = [quote.strip()] + [req.statement.strip() for req in candidates]
        vectors = service.embed_texts(texts)
        if len(vectors) != len(texts):
            return None
        base = vectors[0]
        rest = vectors[1:]
        best_index: int | None = None
        best_similarity: float | None = None
        for idx, vector in enumerate(rest):
            try:
                similarity = _emb.EmbeddingService.cosine_similarity(base, vector)
            except Exception:
                similarity = 0.0
            if best_similarity is None or similarity > best_similarity:
                best_similarity = similarity
                best_index = idx
        if (
            best_index is None
            or best_similarity is None
            or best_similarity < SEMANTIC_LINK_THRESHOLD
        ):
            return None
        return candidates[best_index].id
    except Exception:
        return None


def detect_and_store(
    db: Session,
    project: Project,
    source: ClientRequest,
    requirements: list[str],
    *,
    actor_user_id: uuid.UUID | None = None,
) -> list[ScopeFinding]:
    """Run deterministic detection and upsert findings without duplicating them.

    Existing findings keep their human resolution; only genuinely new ones are
    inserted, so re-running detection never silently reopens a decision.
    """
    report = build_report(source.raw_content, project.project_type, requirements)
    known = _existing(db, project.id)
    stored: list[ScopeFinding] = []

    def upsert(
        *,
        kind: str,
        key: str,
        title: str,
        detail: str,
        priority: str,
        quote: str | None = None,
        char_start: int | None = None,
        char_end: int | None = None,
        extra: dict | None = None,
        ambiguity_category: str | None = None,
        severity: str | None = None,
        requirement_id: uuid.UUID | None = None,
        importance: str | None = None,
        conflict_category: str | None = None,
        related_requirement_id: uuid.UUID | None = None,
    ) -> ScopeFinding:
        print_key = _fingerprint(kind, key)
        finding = known.get(print_key)
        if finding is None:
            finding = ScopeFinding(
                project_id=project.id,
                source_request_id=source.id,
                kind=kind,
                priority=priority,
                severity=severity or _priority_to_severity(priority),
                title=title[:200],
                detail=detail,
                quote=quote,
                char_start=char_start,
                char_end=char_end,
                fingerprint=print_key,
                extra=extra,
                ambiguity_category=ambiguity_category,
                requirement_id=requirement_id,
                importance=importance,
                conflict_category=conflict_category,
                related_requirement_id=related_requirement_id,
                status="open",
            )
            db.add(finding)
            db.flush()
            known[print_key] = finding
            if actor_user_id is not None:
                record_event(
                    db,
                    workspace_id=project.workspace_id,
                    action="finding_created",
                    entity_type=FINDING_ENTITY,
                    entity_id=finding.id,
                    actor_user_id=actor_user_id,
                    project_id=project.id,
                    new_value={
                        "kind": kind,
                        "priority": priority,
                        "severity": finding.severity,
                        "ambiguity_category": ambiguity_category,
                        "requirement_id": str(requirement_id) if requirement_id else None,
                    },
                )
        else:
            # Keep the finding current but never undo a human decision.
            finding.priority = priority
            finding.detail = detail
            if extra is not None:
                finding.extra = extra
            if finding.status == "open":
                finding.severity = severity or _priority_to_severity(priority)
                finding.ambiguity_category = ambiguity_category
                finding.requirement_id = finding.requirement_id or requirement_id
                if finding.importance is None:
                    finding.importance = importance
                if finding.conflict_category is None:
                    finding.conflict_category = conflict_category
                if finding.related_requirement_id is None:
                    finding.related_requirement_id = related_requirement_id
        stored.append(finding)
        return finding

    for item in report.ambiguities:
        rid = _link_requirement(db, project.id, item.quote)
        upsert(
            kind="ambiguity",
            key=f"{item.phrase}:{item.char_start}",
            title=f"Unclear: {item.phrase}",
            detail=f"{item.decision_required} — {item.suggestion}",
            priority=item.priority,
            quote=item.quote,
            char_start=item.char_start,
            char_end=item.char_end,
            extra={"phrase": item.phrase, "suggestion": item.suggestion},
            ambiguity_category=item.ambiguity_category,
            severity=item.severity,
            requirement_id=rid,
        )

    for gap in report.gaps:
        # Map gap keys to ambiguity-ish categories for filtering consistency.
        gap_category = "unclear_deliverables" if gap.key in {"deliverables"} else None
        gap_priority = "high" if gap.key in {"deliverables", "deadline", "budget"} else "medium"
        upsert(
            kind="gap",
            key=gap.key,
            title=f"Missing decision: {gap.title}",
            detail=gap.why_it_matters,
            priority=gap_priority,
            extra={
                "decision_key": gap.key,
                "project_type": project.project_type,
                "question": gap.question,
            },
            ambiguity_category=gap_category,
            importance=gap.importance,
        )

    for index, conflict in enumerate(report.conflicts):
        first_stmt = conflict.payload.get("first_statement")
        second_stmt = conflict.payload.get("second_statement")
        first_rid = _link_requirement(db, project.id, first_stmt if isinstance(first_stmt, str) else None)
        second_rid = _link_requirement(db, project.id, second_stmt if isinstance(second_stmt, str) else None)
        if first_rid is None and isinstance(first_stmt, str):
            # try matching by requirement statement containment
            first_rid = _link_requirement(db, project.id, first_stmt)
        cat = conflict.category or "contradictory_requirements"
        upsert(
            kind="conflict",
            key=f"{cat}:{index}:{conflict.summary[:40]}",
            title=f"Conflict: {cat}",
            detail=conflict.summary,
            priority="blocker",
            extra=conflict.payload,
            ambiguity_category="unclear_scope_boundary",
            severity=conflict.severity or "high",
            requirement_id=first_rid,
            related_requirement_id=second_rid,
            conflict_category=cat,
        )

    for index, quality in enumerate(getattr(report, "quality", []) or []):
        quote = quality.payload.get("quote") if isinstance(quality.payload, dict) else None
        char_start = quality.payload.get("char_start") if isinstance(quality.payload, dict) else None
        char_end = quality.payload.get("char_end") if isinstance(quality.payload, dict) else None
        requirement_statement = quality.payload.get("requirement") if isinstance(quality.payload, dict) else None
        rid = _link_requirement(
            db, project.id, requirement_statement if isinstance(requirement_statement, str) else quote
        )
        upsert(
            kind="quality",
            key=f"{quality.category}:{index}:{(requirement_statement or '')[:40]}",
            title=f"Quality: {quality.category or 'requirement'}",
            detail=quality.payload.get("reason", quality.summary) if isinstance(quality.payload, dict) else quality.summary,
            priority="medium",
            quote=quote if isinstance(quote, str) else None,
            char_start=char_start if isinstance(char_start, int) else None,
            char_end=char_end if isinstance(char_end, int) else None,
            extra=quality.payload if isinstance(quality.payload, dict) else {},
            severity=quality.severity,
            requirement_id=rid,
        )

    db.flush()
    return stored


def list_findings(
    db: Session,
    project_id: uuid.UUID,
    *,
    kind: str | None = None,
    status: str | None = None,
    category: str | None = None,
    severity: str | None = None,
    importance: str | None = None,
    requirement_id: uuid.UUID | None = None,
) -> list[ScopeFinding]:
    stmt = select(ScopeFinding).where(ScopeFinding.project_id == project_id)
    if kind:
        stmt = stmt.where(ScopeFinding.kind == kind)
    if status:
        stmt = stmt.where(ScopeFinding.status == status)
    if category:
        from sqlalchemy import or_

        stmt = stmt.where(
            or_(
                ScopeFinding.ambiguity_category == category,
                ScopeFinding.conflict_category == category,
            )
        )
    if severity:
        stmt = stmt.where(ScopeFinding.severity == severity)
    if importance:
        stmt = stmt.where(ScopeFinding.importance == importance)
    if requirement_id:
        stmt = stmt.where(ScopeFinding.requirement_id == requirement_id)
    stmt = stmt.order_by(
        ScopeFinding.severity.desc().nullslast(),
        ScopeFinding.priority.desc(),
        ScopeFinding.detected_at.desc(),
    )
    return list(db.scalars(stmt).all())


def _ensure_transition(current: str, target: str) -> None:
    if target not in VALID_TRANSITIONS.get(current, set()):
        raise ValueError(
            f"Invalid finding lifecycle transition: {current} -> {target}"
        )


def start_review(
    db: Session,
    finding: ScopeFinding,
    *,
    user_id: uuid.UUID,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID | None = None,
) -> ScopeFinding:
    _ensure_transition(finding.status, "under_review")
    finding.status = "under_review"
    finding.reviewed_by_id = user_id
    finding.reviewed_at = datetime.now(timezone.utc)
    db.flush()
    record_event(
        db,
        workspace_id=workspace_id,
        action="finding_review_started",
        entity_type=FINDING_ENTITY,
        entity_id=finding.id,
        actor_user_id=user_id,
        project_id=project_id or finding.project_id,
        old_value={"status": "open"},
        new_value={"status": "under_review"},
    )
    return finding


def resolve(
    db: Session,
    finding: ScopeFinding,
    *,
    status: str,
    reason: str,
    user_id: uuid.UUID,
    workspace_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
) -> ScopeFinding:
    """Record a human resolution. Findings never confirm requirements."""
    if len(reason.strip()) < 3:
        raise ValueError("A resolution or dismissal requires a reason of at least 3 characters.")
    _ensure_transition(finding.status, status)
    old_status = finding.status
    finding.status = status
    finding.resolution_reason = reason.strip()
    finding.resolved_by_id = user_id
    finding.resolved_at = datetime.now(timezone.utc)
    db.flush()
    if workspace_id is not None:
        if status == "resolved":
            action = "finding_resolved"
        elif status == "not_applicable":
            action = "finding_marked_not_applicable"
        else:
            action = "finding_dismissed"
        record_event(
            db,
            workspace_id=workspace_id,
            action=action,
            entity_type=FINDING_ENTITY,
            entity_id=finding.id,
            actor_user_id=user_id,
            project_id=project_id or finding.project_id,
            old_value={"status": old_status},
            new_value={"status": status},
            reason=reason.strip(),
        )
    return finding


def update_importance(
    db: Session,
    finding: ScopeFinding,
    *,
    importance: str,
    user_id: uuid.UUID,
    workspace_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
) -> ScopeFinding:
    """Record a human importance change (Milestone 3). Preserves status."""
    if importance not in ("required", "recommended", "optional", "not_applicable"):
        raise ValueError("importance must be required, recommended, optional or not_applicable.")
    old = finding.importance
    finding.importance = importance
    db.flush()
    if workspace_id is not None:
        record_event(
            db,
            workspace_id=workspace_id,
            action="finding_importance_changed",
            entity_type=FINDING_ENTITY,
            entity_id=finding.id,
            actor_user_id=user_id,
            project_id=project_id or finding.project_id,
            old_value={"importance": old},
            new_value={"importance": importance},
        )
    return finding
