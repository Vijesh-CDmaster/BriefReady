"""Build and persist a structured brief from an analysis run."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Brief, ClientRequest, Project, ReadinessHistory, Requirement
from app.models.enums import RequirementStatus
from app.models.scope import ScopeFinding
from app.modules.briefs.intelligence import (
    SECTION_DEFINITIONS,
    SECTION_TITLES,
    build_sections,
    detect_duplicate_groups,
    generation_meta,
    normalise,
)
from app.modules.briefs.validation import (
    acknowledge_warning,
    merge_acknowledgements,
    validate_brief,
)

from sqlalchemy import select


def _rows(db: Session, project_id: uuid.UUID) -> list[Requirement]:
    """Active requirements of the project (soft-archived rows are excluded)."""
    return list(
        db.scalars(
            select(Requirement)
            .where(
                Requirement.project_id == project_id,
                Requirement.archived_at.is_(None),
            )
            .order_by(Requirement.created_at, Requirement.id)
        ).all()
    )


def _findings(db: Session, project_id: uuid.UUID) -> list[ScopeFinding]:
    return list(
        db.scalars(
            select(ScopeFinding)
            .where(ScopeFinding.project_id == project_id)
            .order_by(ScopeFinding.detected_at)
        ).all()
    )


def _group(requirements: list[Requirement]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for req in requirements:
        # Only confirmed requirements may populate the confirmed sections of a
        # brief; every other status stays in its review/unresolved section.
        if req.status != RequirementStatus.CONFIRMED.value:
            continue
        out.setdefault(req.category, []).append(req.statement)
    return out


def generate_brief(
    db: Session,
    *,
    project: Project,
    analysis_run_id: uuid.UUID | None,
    source: ClientRequest,
    user_id: uuid.UUID | None,
) -> Brief:
    requirements = _rows(db, project.id)
    grouped = _group(requirements)
    findings = _findings(db, project.id)
    sections = build_sections(
        db=db,
        project=project,
        requirements=requirements,
        findings=findings,
        source=source,
    )
    meta = generation_meta(requirements=requirements, sections=sections)
    duplicates = detect_duplicate_groups(requirements)
    report = validate_brief(
        sections=sections,
        requirements=requirements,
        findings=findings,
        duplicate_groups=duplicates,
        generated_with_embeddings=bool(meta.get("embeddings_available")),
    )

    from app.modules.briefs.readiness import compute_readiness

    _readiness_score, _readiness_breakdown = compute_readiness(db, project.id, requirements, findings)

    def _cat(name: str) -> list[str]:
        return grouped.get(name, [])

    brief = Brief(
        workspace_id=project.workspace_id,
        project_id=project.id,
        analysis_run_id=analysis_run_id,
        title=f"{project.name} — Brief",
        overview=source.raw_content[:500] if source.raw_content else None,
        business_objective="\n".join(_cat("objective")),
        target_users=None,
        confirmed_deliverables=_cat("deliverable"),
        functional_requirements=_cat("functional") + _cat("feature"),
        non_functional_requirements=_cat("non_functional"),
        technical_requirements=_cat("tech_constraint") + _cat("integration"),
        design_requirements=_cat("design_preference"),
        content_requirements=_cat("content_asset"),
        integrations=_cat("integration"),
        client_responsibilities=_cat("responsibility"),
        developer_responsibilities=[],
        deadlines=_cat("deadline"),
        budget=_cat("budget"),
        constraints=_cat("tech_constraint"),
        exclusions=_cat("exclusion"),
        unclear=[r.statement for r in requirements if r.status == "unclear"],
        missing=[r.statement for r in requirements if r.status == "missing"],
        conflicts=[r.statement for r in requirements if r.status == "conflicting"],
        acceptance_criteria=_cat("acceptance_criteria"),
        definition_of_done=[],
        pending_approvals=[f.title for f in findings if f.status == "open"],
        deliverables_checklist=[{"title": s, "done": False} for s in _cat("deliverable")],
        sections=sections,
        validation=report,
        completeness_score=report["completeness_score"],
        generation_meta=meta,
        readiness_score=_readiness_score,
        readiness_breakdown=_readiness_breakdown,
        status="draft",
        created_by_id=user_id,
    )
    prev_brief = db.scalars(
        select(Brief)
        .where(Brief.project_id == project.id)
        .order_by(Brief.created_at.desc())
        .limit(1)
    ).first()
    db.add(brief)
    db.flush()
    record_readiness_history(
        db,
        project=project,
        brief=brief,
        previous_score=prev_brief.readiness_score if prev_brief is not None else None,
        previous_breakdown=prev_brief.readiness_breakdown if prev_brief is not None else None,
        new_score=_readiness_score,
        new_breakdown=_readiness_breakdown,
        trigger="brief_generated",
        actor_user_id=user_id,
        system_generated=False,
        explanation="Brief generated from current requirements.",
    )
    return brief


_ALLOWED_PROVENANCE = {
    "verified_fact",
    "client_statement",
    "assumption",
    "suggestion",
    "finding",
}


def sanitize_sections(
    raw: Any, previous: list[dict[str, Any]] | None = None
) -> list[dict[str, Any]]:
    """Validate human edits without letting them fabricate evidence or provenance.

    The server is authoritative for provenance and evidence: an edited or added
    statement becomes an unverified client statement that needs review, and a
    quotation is only kept when the statement it supports is unchanged.
    """
    if not isinstance(raw, list):
        raise ValueError("sections must be a list of section objects.")

    by_text: dict[str, dict[str, Any]] = {}
    for section in previous or []:
        for item in section.get("items") or []:
            if isinstance(item, dict) and isinstance(item.get("text"), str):
                by_text.setdefault(normalise(item["text"]), item)

    cleaned: list[dict[str, Any]] = []
    for section in raw[:40]:
        if not isinstance(section, dict):
            raise ValueError("Each section must be an object.")
        key = str(section.get("key") or "").strip()[:60]
        if not key:
            raise ValueError("Each section needs a key.")
        title = str(section.get("title") or "").strip()[:200] or SECTION_TITLES.get(key, key)
        raw_items = section.get("items") or []
        if not isinstance(raw_items, list):
            raise ValueError("Section items must be a list.")
        items: list[dict[str, Any]] = []
        for item in raw_items[:300]:
            if not isinstance(item, dict):
                raise ValueError("Each section item must be an object.")
            text = str(item.get("text") or "").strip()
            if not text:
                continue
            if len(text) > 8000:
                raise ValueError("A section item is longer than 8000 characters.")
            stored = by_text.get(normalise(text))
            if stored is not None:
                items.append(
                    {
                        "text": text,
                        "provenance": stored.get("provenance") or "client_statement",
                        "requires_review": bool(stored.get("requires_review")),
                        "evidence": [
                            ref for ref in stored.get("evidence") or [] if isinstance(ref, dict)
                        ],
                        "requirement_id": stored.get("requirement_id"),
                        "finding_id": stored.get("finding_id"),
                        "notes": stored.get("notes"),
                    }
                )
                continue
            requirement_id = item.get("requirement_id")
            items.append(
                {
                    "text": text,
                    "provenance": "client_statement",
                    "requires_review": True,
                    "evidence": [],
                    "requirement_id": (
                        str(requirement_id) if isinstance(requirement_id, str) and requirement_id else None
                    ),
                    "finding_id": None,
                    "notes": "Added or edited by a reviewer; not backed by verified evidence.",
                }
            )
        cleaned.append({"key": key, "title": title, "items": items})
    return cleaned


def clone_brief_as_draft(
    db: Session,
    source: Brief,
    user_id: uuid.UUID | None,
    *,
    reason: str | None = None,
) -> Brief:
    """Copy a brief's content into a new draft; the source is never modified."""
    skip = {
        "id",
        "created_at",
        "updated_at",
        "status",
        "parent_brief_id",
        "created_by_id",
        "workspace_id",
        "project_id",
        "analysis_run_id",
    }
    content = {
        column.name: getattr(source, column.name)
        for column in source.__table__.columns
        if column.name not in skip
    }
    draft = Brief(
        workspace_id=source.workspace_id,
        project_id=source.project_id,
        analysis_run_id=source.analysis_run_id,
        parent_brief_id=source.id,
        created_by_id=user_id,
        status="draft",
        **content,
    )
    db.add(draft)
    db.flush()
    return draft


def refresh_validation(db: Session, brief: Brief) -> dict[str, Any]:
    """Recompute the quality report from the brief's current content."""
    requirements = _rows(db, brief.project_id)
    findings = _findings(db, brief.project_id)
    sections = [section for section in (brief.sections or []) if isinstance(section, dict)]
    duplicates = detect_duplicate_groups(requirements)
    report = validate_brief(
        sections=sections,
        requirements=requirements,
        findings=findings,
        duplicate_groups=duplicates,
        generated_with_embeddings=bool(
            (brief.generation_meta or {}).get("embeddings_available")
        ),
    )
    report = merge_acknowledgements(brief.validation, report)
    brief.validation = report
    brief.completeness_score = report["completeness_score"]
    db.flush()
    return report


def acknowledge_brief_warning(
    db: Session,
    brief: Brief,
    *,
    warning_id: str,
    reason: str,
    user_id: uuid.UUID | None,
) -> dict[str, Any]:
    """Record a reviewer's acknowledgement of one active warning."""
    report = brief.validation if isinstance(brief.validation, dict) else refresh_validation(db, brief)
    report = acknowledge_warning(
        dict(report),
        warning_id=warning_id,
        reason=reason,
        user_id=str(user_id) if user_id else None,
    )
    brief.validation = report
    db.flush()
    return report


def _sections_markdown(brief: Brief) -> str:
    """Render the C6 sections with their provenance and evidence."""
    from app.modules.briefs.intelligence import SECTION_DEFINITIONS

    parts: list[str] = []
    order = {key: index for index, (key, _title) in enumerate(SECTION_DEFINITIONS)}
    ordered = sorted(
        (section for section in (brief.sections or []) if isinstance(section, dict)),
        key=lambda section: order.get(str(section.get("key")), len(order)),
    )
    for section in ordered:
        items = [item for item in section.get("items") or [] if isinstance(item, dict)]
        if not items:
            continue
        parts.append(f"## {section.get('title') or section.get('key')}\n\n")
        for item in items:
            label = {
                "verified_fact": "verified",
                "client_statement": "client-provided",
                "assumption": "assumption",
                "suggestion": "suggestion — review required",
                "finding": "finding",
            }.get(str(item.get("provenance")), "unverified")
            parts.append(f"- {item.get('text')} _({label})_\n")
            for ref in item.get("evidence") or []:
                if not isinstance(ref, dict):
                    continue
                location = ", ".join(
                    part
                    for part in (
                        f"page {ref.get('page')}" if ref.get("page") else None,
                        f"section {ref.get('section')}" if ref.get("section") else None,
                    )
                    if part
                )
                suffix = f" ({location})" if location else ""
                parts.append(
                    f"  - evidence [{ref.get('verification_status', 'unverified')}]: "
                    f"\u201c{ref.get('quote', '')}\u201d{suffix}\n"
                )
        parts.append("\n")
    if brief.validation:
        report = brief.validation if isinstance(brief.validation, dict) else {}
        if report.get("summary"):
            parts.append(f"**Completeness:** {report.get('completeness_score', 0)}/100 — {report['summary']}\n")
    return "".join(parts)


def render_markdown(brief: Brief) -> str:
    def _section(title: str, body) -> str:
        if not body:
            return ""
        if isinstance(body, list):
            items = "\n".join(f"- {x}" for x in body)
        else:
            items = str(body)
        return f"## {title}\n\n{items}\n\n"

    parts = [f"# {brief.title}\n\n"]
    if brief.sections:
        # C6: the evidence-backed composition is the brief itself; legacy flat
        # fields are only rendered for briefs generated before C6.
        parts.append(_sections_markdown(brief))
    else:
        parts.append(_section("Overview", brief.overview))
        parts.append(_section("Business objective", brief.business_objective))
        parts.append(_section("Target users", brief.target_users))
        parts.append(_section("Confirmed deliverables", brief.confirmed_deliverables))
        parts.append(_section("Functional requirements", brief.functional_requirements))
        parts.append(_section("Non-functional requirements", brief.non_functional_requirements))
        parts.append(_section("Technical requirements", brief.technical_requirements))
        parts.append(_section("Design requirements", brief.design_requirements))
        parts.append(_section("Content requirements", brief.content_requirements))
        parts.append(_section("Integrations", brief.integrations))
        parts.append(_section("Client responsibilities", brief.client_responsibilities))
        parts.append(_section("Developer responsibilities", brief.developer_responsibilities))
        parts.append(_section("Deadlines", brief.deadlines))
        parts.append(_section("Budget", brief.budget))
        parts.append(_section("Constraints", brief.constraints))
        parts.append(_section("Exclusions", brief.exclusions))
        parts.append(_section("Unclear", brief.unclear))
        parts.append(_section("Missing", brief.missing))
        parts.append(_section("Conflicts", brief.conflicts))
        parts.append(_section("Acceptance criteria", brief.acceptance_criteria))
        parts.append(_section("Definition of done", brief.definition_of_done))
        parts.append(_section("Pending approvals", brief.pending_approvals))
    if brief.deliverables_checklist:
        parts.append("## Deliverables checklist\n\n")
        for item in brief.deliverables_checklist:
            mark = "x" if item.get("done") else " "
            parts.append(f"- [{mark}] {item.get('title')}\n")
        parts.append("\n")
    parts.append(f"**Readiness score:** {brief.readiness_score or 0}/100\n")
    return "".join(parts)


def render_csv(brief: Brief) -> str:
    import csv
    import io

    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["section", "item"])
    sections = [
        ("confirmed_deliverables", brief.confirmed_deliverables),
        ("functional_requirements", brief.functional_requirements),
        ("non_functional_requirements", brief.non_functional_requirements),
        ("technical_requirements", brief.technical_requirements),
        ("design_requirements", brief.design_requirements),
        ("content_requirements", brief.content_requirements),
        ("integrations", brief.integrations),
        ("client_responsibilities", brief.client_responsibilities),
        ("developer_responsibilities", brief.developer_responsibilities),
        ("deadlines", brief.deadlines),
        ("budget", brief.budget),
        ("constraints", brief.constraints),
        ("exclusions", brief.exclusions),
        ("unclear", brief.unclear),
        ("missing", brief.missing),
        ("conflicts", brief.conflicts),
        ("acceptance_criteria", brief.acceptance_criteria),
        ("definition_of_done", brief.definition_of_done),
        ("pending_approvals", brief.pending_approvals),
    ]
    for name, items in sections:
        if items:
            for item in items:
                w.writerow([name, item])
    return buf.getvalue()


def record_readiness_history(
    db: Session,
    *,
    project: Project,
    brief: Brief | None,
    previous_score: int | None,
    previous_breakdown: dict | None,
    new_score: int,
    new_breakdown: dict | None,
    trigger: str,
    actor_user_id: uuid.UUID | None = None,
    system_generated: bool = False,
    scope_change_id: uuid.UUID | None = None,
    explanation: str | None = None,
) -> ReadinessHistory:
    if scope_change_id is not None:
        existing = db.scalar(
            select(ReadinessHistory).where(
                ReadinessHistory.scope_change_id == scope_change_id,
                ReadinessHistory.trigger == trigger,
            )
        )
    elif brief is not None:
        existing = db.scalar(
            select(ReadinessHistory).where(
                ReadinessHistory.brief_id == brief.id,
                ReadinessHistory.trigger == trigger,
            )
        )
    else:
        existing = None
    if existing is not None:
        return existing

    row = ReadinessHistory(
        workspace_id=project.workspace_id,
        project_id=project.id,
        brief_id=brief.id if brief is not None else None,
        scope_change_id=scope_change_id,
        previous_score=previous_score,
        new_score=new_score,
        previous_breakdown=previous_breakdown,
        new_breakdown=new_breakdown,
        trigger=trigger,
        actor_user_id=actor_user_id,
        system_generated=system_generated,
        explanation=explanation,
    )
    try:
        with db.begin_nested():
            db.add(row)
            db.flush()
    except IntegrityError:
        if scope_change_id is not None:
            existing = db.scalar(
                select(ReadinessHistory).where(
                    ReadinessHistory.scope_change_id == scope_change_id,
                    ReadinessHistory.trigger == trigger,
                )
            )
        elif brief is not None:
            existing = db.scalar(
                select(ReadinessHistory).where(
                    ReadinessHistory.brief_id == brief.id,
                    ReadinessHistory.trigger == trigger,
                )
            )
        else:
            existing = None
        if existing is None:
            raise
        return existing
    return row
