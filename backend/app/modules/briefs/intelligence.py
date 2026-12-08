"""Evidence-backed intelligent brief composition (C6).

The generator is deterministic and CPU-only. Every statement it writes is
classified by provenance:

``verified_fact``
    Backed by a requirement whose quotation was verified character-for-character
    against the preserved source.
``client_statement``
    A verbatim excerpt of the preserved client text (never paraphrased).
``assumption``
    A requirement a human explicitly recorded as an assumption.
``suggestion``
    Proposed by a rule or a model and *not* confirmed. Always flagged for review.
``finding``
    An ambiguity, gap, conflict or quality finding reported by analysis.

Nothing is invented: a section without supporting data is left empty (the
validation module then reports it as missing), and acceptance criteria are only
proposed as reviewable suggestions derived from confirmed requirements.

Local BGE embeddings are used when a cached model is available, solely to group
related requirements and to detect paraphrased duplicates. When the model is not
available every behaviour degrades to deterministic text matching.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from typing import Any, Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.analysis import Requirement
from app.models.client_request import ClientRequest
from app.models.dependency import RequirementDependency
from app.models.enums import RequirementStatus
from app.models.scope import ScopeFinding
from app.modules.analysis.evidence import verify_quote

VERIFIED_FACT = "verified_fact"
CLIENT_STATEMENT = "client_statement"
ASSUMPTION = "assumption"
SUGGESTION = "suggestion"
FINDING = "finding"

#: The 13 sections every intelligent brief is composed of, in display order.
SECTION_DEFINITIONS: tuple[tuple[str, str], ...] = (
    ("overview", "Project overview"),
    ("problem_statement", "Problem statement and business context"),
    ("objectives", "Project objectives"),
    ("scope_deliverables", "Scope and deliverables"),
    ("functional_requirements", "Functional requirements"),
    ("non_functional_requirements", "Non-functional requirements"),
    ("dependencies", "Dependencies and prerequisites"),
    ("constraints", "Constraints and limitations"),
    ("assumptions", "Assumptions"),
    ("open_questions", "Open questions and missing information"),
    ("risks_conflicts", "Risks and conflicts"),
    ("acceptance_criteria", "Acceptance criteria"),
    ("evidence_references", "Evidence and source references"),
)

SECTION_TITLES: dict[str, str] = dict(SECTION_DEFINITIONS)

#: Sections that must contain content before a brief may be called complete.
REQUIRED_SECTIONS: tuple[str, ...] = (
    "overview",
    "scope_deliverables",
    "functional_requirements",
    "acceptance_criteria",
)

#: Sections whose statements are factual claims about the project. A statement
#: there without evidence is reported by the validator.
FACTUAL_SECTIONS: tuple[str, ...] = (
    "objectives",
    "scope_deliverables",
    "functional_requirements",
    "non_functional_requirements",
    "constraints",
)

COMMITTING_STATUSES = {
    RequirementStatus.CONFIRMED.value,
    RequirementStatus.APPROVED.value,
}

#: Similarity above which two requirement statements are treated as paraphrased
#: duplicates. Deliberately conservative so distinct features stay distinct.
SEMANTIC_DUPLICATE_THRESHOLD = 0.93

_STOPWORDS = {
    "the", "a", "an", "and", "or", "to", "of", "in", "for", "with", "is", "are",
    "be", "on", "by", "as", "at", "it", "this", "that", "we", "our", "will",
    "must", "should", "need", "needs", "required",
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def normalise(text: str) -> str:
    """Lowercase and collapse whitespace, keeping the meaning untouched."""
    return " ".join((text or "").lower().split())


def _tokens(text: str) -> set[str]:
    return {word for word in re.findall(r"[a-z0-9]{3,}", normalise(text)) if word not in _STOPWORDS}


def _source_metadata(source: ClientRequest | None) -> tuple[str | None, str | None]:
    """Return ``(page, section)`` hints stored with an uploaded document."""
    if source is None or not isinstance(source.source_metadata, dict):
        return None, None
    meta = source.source_metadata
    page = meta.get("page") or meta.get("page_number") or meta.get("pages")
    section = meta.get("section") or meta.get("heading") or meta.get("title")
    if isinstance(page, (list, tuple)):
        page = ", ".join(str(item) for item in page)
    return (
        str(page) if page not in (None, "") else None,
        str(section) if section not in (None, "") else None,
    )


def _evidence_refs(requirement: Requirement, sources: dict[uuid.UUID, ClientRequest]) -> list[dict[str, Any]]:
    """Serialise a requirement's evidence, preserving source/page/section."""
    refs: list[dict[str, Any]] = []
    for evidence in requirement.evidence or []:
        source = sources.get(evidence.source_request_id)
        page, section = _source_metadata(source)
        refs.append(
            {
                "evidence_id": str(evidence.id),
                "source_id": str(evidence.source_request_id),
                "source_label": (
                    source.label if source is not None and source.label else None
                ),
                "quote": evidence.quote,
                "char_start": evidence.char_start,
                "char_end": evidence.char_end,
                "verification_status": evidence.verification_status,
                "match_kind": evidence.match_kind,
                "page": page,
                "section": section,
            }
        )
    return refs


def _provenance_for(requirement: Requirement, refs: list[dict[str, Any]]) -> str:
    """Classify a requirement statement by how well it is supported."""
    if requirement.status == RequirementStatus.ASSUMPTION.value:
        return ASSUMPTION
    verified = any(ref["verification_status"] == "verified" for ref in refs)
    if requirement.status in COMMITTING_STATUSES and verified:
        return VERIFIED_FACT
    if requirement.status in (RequirementStatus.UNCLEAR.value, RequirementStatus.MISSING.value):
        return SUGGESTION
    if requirement.is_explicit and refs:
        return CLIENT_STATEMENT
    return SUGGESTION


def _item(
    text: str,
    *,
    provenance: str,
    evidence: Iterable[dict[str, Any]] | None = None,
    requirement: Requirement | None = None,
    finding: ScopeFinding | None = None,
    requires_review: bool | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    refs = list(evidence or [])
    if requires_review is None:
        requires_review = provenance in (SUGGESTION, ASSUMPTION)
    return {
        "text": text.strip(),
        "provenance": provenance,
        "requires_review": bool(requires_review),
        "evidence": refs,
        "requirement_id": str(requirement.id) if requirement is not None else None,
        "finding_id": str(finding.id) if finding is not None else None,
        "notes": notes,
    }


def _requirement_item(requirement: Requirement, sources: dict[uuid.UUID, ClientRequest]) -> dict[str, Any]:
    refs = _evidence_refs(requirement, sources)
    provenance = _provenance_for(requirement, refs)
    notes = None
    if provenance == SUGGESTION:
        notes = "Not confirmed by verified evidence; review before relying on it."
    elif provenance == ASSUMPTION:
        notes = "Recorded as an assumption; it is not a confirmed client requirement."
    return _item(
        requirement.statement,
        provenance=provenance,
        evidence=refs,
        requirement=requirement,
        notes=notes,
    )


def _by_category(
    requirements: Iterable[Requirement],
    categories: Iterable[str],
    statuses: Iterable[str] | None = None,
) -> list[Requirement]:
    wanted = set(categories)
    allowed = set(statuses) if statuses is not None else None
    return [
        requirement
        for requirement in requirements
        if requirement.category in wanted
        and (allowed is None or requirement.status in allowed)
    ]


def _dedupe_items(items: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop exactly repeated statements while keeping their evidence."""
    seen: dict[str, dict[str, Any]] = {}
    ordered: list[dict[str, Any]] = []
    for item in items:
        key = normalise(item["text"])
        if not key:
            continue
        if key in seen:
            kept = seen[key]
            existing = {ref.get("evidence_id") for ref in kept["evidence"]}
            for ref in item["evidence"]:
                if ref.get("evidence_id") not in existing:
                    kept["evidence"].append(ref)
            continue
        seen[key] = item
        ordered.append(item)
    return ordered


def detect_duplicate_groups(requirements: list[Requirement]) -> list[dict[str, Any]]:
    """Group requirements that repeat each other, exactly or semantically.

    Exact normalised duplicates are always detected. Paraphrased duplicates need
    the cached local embedding model; when it is unavailable only exact
    duplicates are reported, never a guess.
    """
    groups: list[dict[str, Any]] = []
    claimed: set[uuid.UUID] = set()

    by_text: dict[str, list[Requirement]] = {}
    for requirement in requirements:
        key = normalise(requirement.statement)
        if not key:
            continue
        by_text.setdefault(key, []).append(requirement)
    for key, rows in by_text.items():
        if len(rows) < 2:
            continue
        groups.append(
            {
                "kind": "exact",
                "requirement_ids": [str(row.id) for row in rows],
                "statements": [row.statement for row in rows],
                "similarity": 1.0,
            }
        )
        claimed.update(row.id for row in rows)

    semantic = _semantic_duplicate_groups([r for r in requirements if r.id not in claimed])
    groups.extend(semantic)
    return groups


def _semantic_duplicate_groups(requirements: list[Requirement]) -> list[dict[str, Any]]:
    """Paraphrase detection through the local BGE model; empty when unavailable."""
    if len(requirements) < 2:
        return []
    try:
        from app.modules.embeddings import service as embedding_module

        service = embedding_module.get_embedding_service()
        if service is None or not service.is_available():
            return []
        vectors = service.embed_texts([requirement.statement for requirement in requirements])
        if len(vectors) != len(requirements):
            return []
    except Exception:
        return []

    groups: list[dict[str, Any]] = []
    consumed: set[int] = set()
    for index, vector in enumerate(vectors):
        if index in consumed:
            continue
        members = [index]
        best = 0.0
        for other in range(index + 1, len(vectors)):
            if other in consumed:
                continue
            try:
                similarity = embedding_module.EmbeddingService.cosine_similarity(
                    vector, vectors[other]
                )
            except Exception:
                continue
            if similarity >= SEMANTIC_DUPLICATE_THRESHOLD:
                members.append(other)
                best = max(best, similarity)
        if len(members) < 2:
            continue
        consumed.update(members)
        groups.append(
            {
                "kind": "semantic",
                "requirement_ids": [str(requirements[i].id) for i in members],
                "statements": [requirements[i].statement for i in members],
                "similarity": round(best, 3),
            }
        )
    return groups


def embeddings_available() -> bool:
    """True when the cached local embedding model can be used."""
    try:
        from app.modules.embeddings import service as embedding_module

        service = embedding_module.get_embedding_service()
        return bool(service is not None and service.is_available())
    except Exception:
        return False


def _overview_items(project: Any, source: ClientRequest) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    parts: list[str] = []
    if project.name:
        parts.append(f"Project: {project.name}")
    if getattr(project, "project_type", None):
        parts.append(f"Type: {str(project.project_type).replace('_', ' ')}")
    if getattr(project, "description", None):
        parts.append(f"Client description: {project.description}")
    if parts:
        items.append(
            _item(
                "\n".join(parts),
                provenance=CLIENT_STATEMENT,
                requires_review=False,
                notes="Project metadata recorded in BriefReady.",
            )
        )
    excerpt = (source.raw_content or "").strip()[:400]
    if excerpt:
        check = verify_quote(source.raw_content or "", excerpt)
        ref = {
            "evidence_id": None,
            "source_id": str(source.id),
            "source_label": source.label,
            "quote": excerpt,
            "char_start": check.char_start,
            "char_end": check.char_end,
            "verification_status": check.status,
            "match_kind": check.match_kind,
            "page": _source_metadata(source)[0],
            "section": _source_metadata(source)[1],
        }
        items.append(
            _item(
                excerpt,
                provenance=CLIENT_STATEMENT,
                evidence=[ref],
                requires_review=False,
                notes="Verbatim excerpt of the preserved client request.",
            )
        )
    return items


def _problem_items(requirements: list[Requirement], sources: dict[uuid.UUID, ClientRequest]) -> list[dict[str, Any]]:
    """Business context comes only from objective statements and client text."""
    objectives = _by_category(
        requirements, ["objective"], statuses=COMMITTING_STATUSES
    )
    return _dedupe_items(_requirement_item(item, sources) for item in objectives)


def _dependency_items(
    db: Session,
    project_id: uuid.UUID,
    requirements_by_id: dict[uuid.UUID, Requirement],
) -> list[dict[str, Any]]:
    rows = list(
        db.scalars(
            select(RequirementDependency).where(
                RequirementDependency.project_id == project_id,
                RequirementDependency.status.in_(("active", "suggested")),
            )
        ).all()
    )
    items: list[dict[str, Any]] = []
    for row in rows:
        source = requirements_by_id.get(row.source_requirement_id)
        target = requirements_by_id.get(row.target_requirement_id)
        if source is None or target is None:
            continue
        text = f"{source.statement} {row.dependency_type.replace('_', ' ')} {target.statement}"
        if row.explanation:
            text = f"{text} — {row.explanation}"
        items.append(
            _item(
                text,
                provenance=VERIFIED_FACT if row.status == "active" else SUGGESTION,
                requires_review=row.status != "active",
                notes=(
                    "Active dependency recorded in the project."
                    if row.status == "active"
                    else "Suggested dependency awaiting review."
                ),
            )
        )
    return items


def _acceptance_items(
    requirements: list[Requirement],
    sources: dict[uuid.UUID, ClientRequest],
) -> list[dict[str, Any]]:
    """Confirmed acceptance criteria, plus reviewable suggestions when missing."""
    items: list[dict[str, Any]] = [
        _requirement_item(item, sources)
        for item in _by_category(
            requirements, ["acceptance_criteria"], statuses=COMMITTING_STATUSES
        )
    ]
    items = _dedupe_items(items)
    if items:
        return items

    covered: list[Requirement] = []
    for category in ("functional", "feature", "deliverable"):
        covered.extend(
            _by_category(requirements, [category], statuses=COMMITTING_STATUSES)
        )
    seen: set[str] = set()
    suggestions: list[dict[str, Any]] = []
    for requirement in covered:
        key = normalise(requirement.statement)
        if not key or key in seen:
            continue
        seen.add(key)
        suggestions.append(
            _item(
                f"Verify that the delivered work demonstrably satisfies: {requirement.statement}",
                provenance=SUGGESTION,
                evidence=_evidence_refs(requirement, sources),
                requirement=requirement,
                requires_review=True,
                notes=(
                    "Proposed acceptance criterion derived from a confirmed requirement. "
                    "It is a suggestion and needs review; it is not a client-confirmed criterion."
                ),
            )
        )
    return suggestions


def _open_question_items(
    requirements: list[Requirement],
    findings: list[ScopeFinding],
    sources: dict[uuid.UUID, ClientRequest],
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for finding in findings:
        if finding.status != "open":
            continue
        if finding.kind not in {"ambiguity", "gap", "quality"}:
            continue
        text = f"{finding.title}: {finding.detail}"
        if finding.quote:
            text = f"{text} (source: “{finding.quote[:200]}”)"
        items.append(
            _item(
                text,
                provenance=FINDING,
                finding=finding,
                requires_review=True,
                notes=f"{finding.kind} finding, priority {finding.priority}.",
            )
        )
    for requirement in requirements:
        if requirement.status not in {
            RequirementStatus.UNCLEAR.value,
            RequirementStatus.MISSING.value,
        }:
            continue
        items.append(
            _item(
                f"Needs clarification: {requirement.statement}",
                provenance=SUGGESTION,
                evidence=_evidence_refs(requirement, sources),
                requirement=requirement,
                requires_review=True,
                notes="Requirement is not confirmed; it cannot enter the committed scope.",
            )
        )
    return items


def _risk_items(
    requirements: list[Requirement],
    findings: list[ScopeFinding],
    sources: dict[uuid.UUID, ClientRequest],
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for finding in findings:
        if finding.status != "open":
            continue
        if finding.kind not in {"conflict", "risk"}:
            continue
        items.append(
            _item(
                f"{finding.title}: {finding.detail}",
                provenance=FINDING,
                finding=finding,
                requires_review=True,
                notes=(
                    "Unresolved conflict; it must be resolved with the client "
                    "and never silently decided."
                    if finding.kind == "conflict"
                    else "Risk reported by analysis."
                ),
            )
        )
    for requirement in requirements:
        if requirement.status != RequirementStatus.CONFLICTING.value:
            continue
        items.append(
            _item(
                f"Conflicting requirement: {requirement.statement}",
                provenance=SUGGESTION,
                evidence=_evidence_refs(requirement, sources),
                requirement=requirement,
                requires_review=True,
                notes="Marked conflicting by review; both statements are preserved.",
            )
        )
    return items


def _evidence_section(
    requirements: list[Requirement],
    sources: dict[uuid.UUID, ClientRequest],
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for requirement in requirements:
        refs = _evidence_refs(requirement, sources)
        for ref in refs:
            location = ", ".join(
                part
                for part in (
                    f"page {ref['page']}" if ref["page"] else None,
                    f"section {ref['section']}" if ref["section"] else None,
                )
                if part
            )
            items.append(
                _item(
                    (
                        f"{requirement.statement} — evidence: “{ref['quote'][:300]}”"
                        + (f" ({location})" if location else "")
                    ),
                    provenance=(
                        VERIFIED_FACT
                        if ref["verification_status"] == "verified"
                        else CLIENT_STATEMENT
                    ),
                    evidence=[ref],
                    requirement=requirement,
                    requires_review=ref["verification_status"] != "verified",
                    notes=(
                        "Verified against the preserved source."
                        if ref["verification_status"] == "verified"
                        else "Quotation is not verified; do not treat it as a confirmed fact."
                    ),
                )
            )
    return items


def build_sections(
    *,
    db: Session,
    project: Any,
    requirements: list[Requirement],
    findings: list[ScopeFinding],
    source: ClientRequest,
) -> list[dict[str, Any]]:
    """Compose the 13 brief sections from persisted project data."""
    sources: dict[uuid.UUID, ClientRequest] = {source.id: source}
    missing_ids = {
        evidence.source_request_id
        for requirement in requirements
        for evidence in (requirement.evidence or [])
        if evidence.source_request_id not in sources
    }
    if missing_ids:
        for row in db.scalars(
            select(ClientRequest).where(ClientRequest.id.in_(missing_ids))
        ).all():
            sources[row.id] = row

    requirements_by_id = {requirement.id: requirement for requirement in requirements}

    def req_items(categories: Iterable[str], statuses: Iterable[str] = COMMITTING_STATUSES):
        return _dedupe_items(
            _requirement_item(requirement, sources)
            for requirement in _by_category(requirements, categories, statuses)
        )

    sections: list[dict[str, Any]] = [
        {
            "key": "overview",
            "title": SECTION_TITLES["overview"],
            "items": _overview_items(project, source),
        },
        {
            "key": "problem_statement",
            "title": SECTION_TITLES["problem_statement"],
            "items": _problem_items(requirements, sources),
        },
        {
            "key": "objectives",
            "title": SECTION_TITLES["objectives"],
            "items": req_items(["objective"]),
        },
        {
            "key": "scope_deliverables",
            "title": SECTION_TITLES["scope_deliverables"],
            "items": req_items(["deliverable"]) + req_items(["exclusion"]),
        },
        {
            "key": "functional_requirements",
            "title": SECTION_TITLES["functional_requirements"],
            "items": req_items(["functional", "feature", "workflow"]),
        },
        {
            "key": "non_functional_requirements",
            "title": SECTION_TITLES["non_functional_requirements"],
            "items": req_items(["non_functional"]),
        },
        {
            "key": "dependencies",
            "title": SECTION_TITLES["dependencies"],
            "items": _dependency_items(db, project.id, requirements_by_id)
            + req_items(["integration"]),
        },
        {
            "key": "constraints",
            "title": SECTION_TITLES["constraints"],
            "items": req_items(["tech_constraint"]),
        },
        {
            "key": "assumptions",
            "title": SECTION_TITLES["assumptions"],
            "items": _dedupe_items(
                _requirement_item(requirement, sources)
                for requirement in _by_category(
                    requirements, [c.value for c in _all_categories()], [RequirementStatus.ASSUMPTION.value]
                )
            ),
        },
        {
            "key": "open_questions",
            "title": SECTION_TITLES["open_questions"],
            "items": _open_question_items(requirements, findings, sources),
        },
        {
            "key": "risks_conflicts",
            "title": SECTION_TITLES["risks_conflicts"],
            "items": _risk_items(requirements, findings, sources),
        },
        {
            "key": "acceptance_criteria",
            "title": SECTION_TITLES["acceptance_criteria"],
            "items": _acceptance_items(requirements, sources),
        },
        {
            "key": "evidence_references",
            "title": SECTION_TITLES["evidence_references"],
            "items": _evidence_section(requirements, sources),
        },
    ]
    return sections


def _all_categories():
    from app.models.enums import RequirementCategory

    return list(RequirementCategory)


def generation_meta(
    *,
    requirements: list[Requirement],
    sections: list[dict[str, Any]],
    started_at: datetime | None = None,
) -> dict[str, Any]:
    """Describe how the brief was produced, including degraded modes."""
    evidence_count = sum(len(item.get("evidence") or []) for section in sections for item in section["items"])
    return {
        "engine": "deterministic",
        "embeddings_available": embeddings_available(),
        "ai_available": False,
        "ai_note": (
            "Brief composition is deterministic; no external AI call is required."
        ),
        "generated_at": (started_at or _now()).isoformat(),
        "requirement_count": len(requirements),
        "evidence_count": evidence_count,
        "section_count": len(sections),
    }


__all__ = [
    "ASSUMPTION",
    "CLIENT_STATEMENT",
    "FACTUAL_SECTIONS",
    "FINDING",
    "REQUIRED_SECTIONS",
    "SECTION_DEFINITIONS",
    "SECTION_TITLES",
    "SEMANTIC_DUPLICATE_THRESHOLD",
    "SUGGESTION",
    "VERIFIED_FACT",
    "build_sections",
    "detect_duplicate_groups",
    "embeddings_available",
    "generation_meta",
    "normalise",
]
