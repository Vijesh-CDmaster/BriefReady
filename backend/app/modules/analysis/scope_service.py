"""Detect, persist and resolve scope findings for one project."""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ClientRequest, Project
from app.models.scope import ScopeFinding
from app.modules.analysis.scope import build_report


def _fingerprint(kind: str, key: str) -> str:
    return hashlib.sha256(f"{kind}:{key}".encode("utf-8")).hexdigest()[:40]


def _existing(db: Session, project_id: uuid.UUID) -> dict[str, ScopeFinding]:
    rows = db.scalars(
        select(ScopeFinding).where(ScopeFinding.project_id == project_id)
    ).all()
    return {row.fingerprint: row for row in rows}


def detect_and_store(
    db: Session, project: Project, source: ClientRequest, requirements: list[str]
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
    ) -> ScopeFinding:
        print_key = _fingerprint(kind, key)
        finding = known.get(print_key)
        if finding is None:
            finding = ScopeFinding(
                project_id=project.id,
                source_request_id=source.id,
                kind=kind,
                priority=priority,
                title=title[:200],
                detail=detail,
                quote=quote,
                char_start=char_start,
                char_end=char_end,
                fingerprint=print_key,
                extra=extra,
                status="open",
            )
            db.add(finding)
            known[print_key] = finding
        else:
            # Keep the finding current but never undo a human decision.
            finding.priority = priority
            finding.detail = detail
        stored.append(finding)
        return finding

    for item in report.ambiguities:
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
        )

    for gap in report.gaps:
        upsert(
            kind="gap",
            key=gap.key,
            title=f"Missing decision: {gap.title}",
            detail=gap.why_it_matters,
            priority="high" if gap.key in {"deliverables", "deadline"} else "medium",
            extra={"decision_key": gap.key},
        )

    for index, conflict in enumerate(report.conflicts):
        upsert(
            kind="conflict",
            key=f"{conflict.kind}:{index}:{conflict.summary[:40]}",
            title=f"Conflict: {conflict.kind}",
            detail=conflict.summary,
            priority="blocker",
            extra=conflict.payload,
        )

    db.flush()
    return stored


def list_findings(
    db: Session,
    project_id: uuid.UUID,
    *,
    kind: str | None = None,
    status: str | None = None,
) -> list[ScopeFinding]:
    stmt = select(ScopeFinding).where(ScopeFinding.project_id == project_id)
    if kind:
        stmt = stmt.where(ScopeFinding.kind == kind)
    if status:
        stmt = stmt.where(ScopeFinding.status == status)
    stmt = stmt.order_by(
        ScopeFinding.priority.desc(), ScopeFinding.detected_at.desc()
    )
    return list(db.scalars(stmt).all())


def resolve(
    db: Session, finding: ScopeFinding, *, status: str, reason: str, user_id: uuid.UUID
) -> ScopeFinding:
    """Record a human resolution. Findings never confirm requirements."""
    finding.status = status
    finding.resolution_reason = reason
    finding.resolved_by_id = user_id
    finding.resolved_at = datetime.now(timezone.utc)
    db.flush()
    return finding
