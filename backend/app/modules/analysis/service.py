"""Analysis orchestration: propose, verify, classify, persist.

Order of operations is the product guarantee:

1. candidates come from the AI (if configured) or the rule extractor;
2. every quotation is located by :func:`verify_quote` in the preserved source;
3. a requirement is only written as ``confirmed`` after its verified evidence
   row exists, so the ORM guard and the PostgreSQL trigger both accept it;
4. anything unverified stays ``unclear`` and can never commit the freelancer.
"""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.models import RequirementDecision
from app.models.analysis import (
    COMMITTING_STATUSES,
    AnalysisRun,
    Requirement,
    RequirementEvidence,
    RequirementSource,
)
from app.models.brief import ClarificationQuestion
from app.models.client_request import ClientRequest
from app.models.enums import (
    AnalysisEngine,
    AnalysisStatus,
    EvidenceMatch,
    EvidenceStatus,
    RequirementCategory,
    RequirementProvenance,
    RequirementStatus,
    SourceType,
)
from app.models.project import Project
from app.models.user import User
from app.modules.ai.client import AiError, extract_with_ai, is_configured
from app.modules.analysis.evidence import EvidenceCheck, verify_quote
from app.modules.analysis.rule_extractor import RequirementCandidate, extract_requirements
from app.modules.audit.service import record_event

AI_FALLBACK_NOTICE = "Limited analysis mode: AI extraction unavailable."

#: Cosine-similarity threshold above which two requirement statements are
#: treated as paraphrased duplicates. Conservative on purpose: distinct
#: requirements (e.g. "login" vs "registration") must stay separate.
SEMANTIC_DEDUP_THRESHOLD = 0.90


def _embedding_service():
    """Return the shared embedding service, or ``None`` when unavailable."""
    try:
        from app.modules.embeddings import service as _emb

        return _emb.get_embedding_service()
    except Exception:
        return None


def _semantic_dedup_requirements(
    candidates: list["RequirementCandidate"],
) -> list["RequirementCandidate"]:
    """Drop paraphrased duplicate requirements, keeping the longer one.

    Exact deduplication is assumed to have run already. This pass is optional:
    when the embedding model is unavailable or any error occurs, the input is
    returned unchanged so rules-based behaviour is preserved.
    """
    if len(candidates) < 2:
        return list(candidates)

    try:
        from app.modules.embeddings import service as _emb

        service = _embedding_service()
        if service is None or not service.is_available():
            return list(candidates)

        statements = [c.statement for c in candidates]
        vectors = service.embed_texts(statements)
        if len(vectors) != len(candidates):
            return list(candidates)
    except Exception:
        return list(candidates)

    survivors: list[tuple["RequirementCandidate", list[float]]] = []
    for candidate, vector in zip(candidates, vectors):
        match_index: int | None = None
        for idx, (_existing_candidate, existing_vector) in enumerate(survivors):
            try:
                similarity = _emb.EmbeddingService.cosine_similarity(
                    vector, existing_vector
                )
            except Exception:
                similarity = 0.0
            if similarity >= SEMANTIC_DEDUP_THRESHOLD:
                match_index = idx
                break

        if match_index is None:
            survivors.append((candidate, vector))
            continue

        # Keep the longer, more specific statement.
        existing_candidate, existing_vector = survivors[match_index]
        if len(candidate.statement) > len(existing_candidate.statement):
            survivors[match_index] = (candidate, vector)

    return [candidate for candidate, _ in survivors]

#: Statuses a human may set by hand. ``missing`` is reserved for gap analysis
#: and ``approved`` belongs to the brief approval workflow (Milestone 7).
HUMAN_EDITABLE_STATUSES: frozenset[str] = frozenset(
    {
        RequirementStatus.CONFIRMED.value,
        RequirementStatus.UNCLEAR.value,
        RequirementStatus.SUGGESTED.value,
        RequirementStatus.ASSUMPTION.value,
        RequirementStatus.CONFLICTING.value,
        RequirementStatus.REJECTED.value,
        RequirementStatus.TO_BE_CONFIRMED.value,
    }
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def classify_status(
    check: EvidenceCheck, *, is_explicit: bool, quote: str = ""
) -> str:
    """Map a verifier verdict to a requirement status.

    Only an exact, verified quotation may produce ``confirmed``. An
    interpretive (whitespace-only) match is visible but stays ``unclear``.
    A verified quote that still contains vague terms is downgraded to
    ``unclear`` so a vague commitment can never become confirmed.
    """
    if check.status == EvidenceStatus.VERIFIED.value:
        from app.modules.analysis.rule_extractor import vague_terms_in

        if vague_terms_in(quote):
            return RequirementStatus.UNCLEAR.value
        return (
            RequirementStatus.CONFIRMED.value
            if is_explicit
            else RequirementStatus.SUGGESTED.value
        )
    return RequirementStatus.UNCLEAR.value


def _candidates_from_ai(
    source: ClientRequest,
    project: Project,
    settings: Settings,
    source_text: str | None = None,
) -> tuple[list[RequirementCandidate], str] | None:
    if not is_configured(settings):
        return None
    text = source_text if source_text is not None else source.raw_content
    payloads, model = extract_with_ai(
        text, project_type=project.project_type, settings=settings
    )
    candidates = [
        RequirementCandidate(
            statement=payload.statement.strip(),
            category=payload.category.value,
            quote=payload.quote,
            is_explicit=payload.is_explicit,
            confidence=payload.confidence,
        )
        for payload in payloads
    ]
    return candidates, model


def run_analysis(
    db: Session,
    *,
    project: Project,
    source: ClientRequest,
    user: User,
    settings: Settings,
    use_ai: bool = True,
    redactions: list[tuple[int, int]] | None = None,
) -> AnalysisRun:
    """Run one extraction pass and persist the verified requirements."""
    started = time.monotonic()
    run = AnalysisRun(
        workspace_id=project.workspace_id,
        project_id=project.id,
        source_request_id=source.id,
        engine=AnalysisEngine.RULE.value,
        status=AnalysisStatus.RUNNING.value,
        ai_available=is_configured(settings),
    )
    db.add(run)
    db.flush()

    candidates: list[RequirementCandidate] = []
    engine = AnalysisEngine.RULE.value
    notice: str | None = None
    failure_code: str | None = None
    failure_message: str | None = None

    if use_ai and is_configured(settings):
        from app.core.redaction import contains_pii, redact_pii

        if redactions:
            from app.core.redaction import redact_spans

            redacted = redact_spans(source.raw_content, redactions)
            source.pii_redacted = True
        else:
            redacted = redact_pii(source.raw_content)
            if redacted != source.raw_content:
                source.pii_redacted = True
        try:
            ai_result = _candidates_from_ai(
                source, project, settings, source_text=redacted
            )
        except AiError as exc:
            failure_code = exc.code
            failure_message = exc.message[:300]
            notice = AI_FALLBACK_NOTICE
            ai_result = None
        if ai_result is not None:
            candidates, run.ai_model = ai_result
            engine = AnalysisEngine.AI.value
    elif use_ai:
        notice = AI_FALLBACK_NOTICE

    if engine != AnalysisEngine.AI.value:
        candidates = extract_requirements(source.raw_content, project.project_type)

    # First pass: exact normalized deduplication (rules-based, unchanged).
    exact_unique: list[RequirementCandidate] = []
    seen: set[str] = set()
    for candidate in candidates:
        key = " ".join(candidate.statement.lower().split())
        if not key or key in seen:
            continue
        seen.add(key)
        exact_unique.append(candidate)

    # Second pass: semantic deduplication of paraphrased duplicates.
    # Optional and gated on model availability; never weakens exact dedup.
    deduped_candidates = _semantic_dedup_requirements(exact_unique)

    created = 0
    for candidate in deduped_candidates:
        key = " ".join(candidate.statement.lower().split())
        if not key:
            continue

        check = verify_quote(source.raw_content, candidate.quote)
        target_status = classify_status(
            check, is_explicit=candidate.is_explicit, quote=candidate.quote
        )

        # Insert with a non-committing status first: the guard only accepts a
        # confirmed row once its verified evidence exists.
        requirement = Requirement(
            workspace_id=project.workspace_id,
            project_id=project.id,
            analysis_run_id=run.id,
            category=candidate.category
            if candidate.category in {category.value for category in RequirementCategory}
            else RequirementCategory.FUNCTIONAL.value,
            statement=candidate.statement[:4000],
            status=(
                RequirementStatus.SUGGESTED.value
                if target_status in COMMITTING_STATUSES
                else target_status
            ),
            is_explicit=candidate.is_explicit,
            confidence=candidate.confidence,
            provenance=RequirementProvenance.RULE.value
            if engine != AnalysisEngine.AI.value
            else RequirementProvenance.AI.value,
        )
        db.add(requirement)
        db.flush()

        db.add(
            RequirementEvidence(
                requirement_id=requirement.id,
                workspace_id=project.workspace_id,
                source_request_id=source.id,
                quote=candidate.quote,
                char_start=check.char_start,
                char_end=check.char_end,
                verification_status=check.status,
                match_kind=check.match_kind,
                source_sha256=source.content_sha256,
                verified_at=_now() if check.is_verified else None,
            )
        )
        db.flush()

        if target_status in COMMITTING_STATUSES:
            requirement.status = target_status
            db.flush()

        db.add(
            RequirementSource(
                requirement_id=requirement.id,
                workspace_id=project.workspace_id,
                source_request_id=source.id,
                relation="original",
            )
        )
        created += 1

    run.engine = engine
    run.notice = notice[:200] if notice else None
    run.failure_code = failure_code
    run.failure_message = failure_message
    run.requirement_count = created
    run.latency_ms = int((time.monotonic() - started) * 1000)
    run.status = AnalysisStatus.SUCCEEDED.value
    run.completed_at = _now()
    db.flush()

    record_event(
        db,
        workspace_id=project.workspace_id,
        project_id=project.id,
        action="analysed",
        entity_type="analysis_run",
        entity_id=run.id,
        actor_user_id=user.id,
        new_value={
            "engine": run.engine,
            "requirements": created,
            "source_request_id": str(source.id),
        },
    )
    db.flush()
    return run


def requirement_evidence(db: Session, requirement: Requirement) -> RequirementEvidence | None:
    """Return the requirement's first evidence row, if any."""
    return db.scalar(
        select(RequirementEvidence)
        .where(RequirementEvidence.requirement_id == requirement.id)
        .order_by(RequirementEvidence.created_at)
        .limit(1)
    )


def requirements_for_run(
    db: Session, run: AnalysisRun, *, include_archived: bool = False
) -> list[Requirement]:
    """Return the requirements of one run, newest first."""
    statement = select(Requirement).where(Requirement.analysis_run_id == run.id)
    if not include_archived:
        statement = statement.where(Requirement.archived_at.is_(None))
    statement = statement.order_by(Requirement.created_at, Requirement.id)
    return list(db.scalars(statement).all())


def verify_requirement(
    db: Session,
    requirement: Requirement,
    *,
    expected_version: int,
) -> RequirementEvidence | None:
    """Re-check a stored quotation against the preserved source text.

    A quote that no longer resolves is marked ``rejected`` and the requirement
    loses any committing status. The verified span itself is never rewritten:
    the database trigger refuses that, so history stays intact.

    Version policy: a successful verification that changes persisted
    requirement state increments the version once; a no-op does not.
    """
    if expected_version != requirement.version:
        raise AppError(
            ErrorCode.INVALID_INPUT,
            f"Stale version: expected {expected_version}, current {requirement.version}. Refresh and retry.",
            409,
        )
    evidence = requirement_evidence(db, requirement)
    if evidence is None:
        if requirement.status in COMMITTING_STATUSES:
            requirement.status = RequirementStatus.UNCLEAR.value
            requirement.version = (requirement.version or 1) + 1
            db.flush()
        return None

    source = db.get(ClientRequest, evidence.source_request_id)
    if source is None:
        evidence.verification_status = EvidenceStatus.REJECTED.value
        if requirement.status != RequirementStatus.UNCLEAR.value:
            requirement.status = RequirementStatus.UNCLEAR.value
            requirement.version = (requirement.version or 1) + 1
        db.flush()
        return evidence

    if source.content_sha256 != evidence.source_sha256:
        # The source hash changed: nothing verified against it can be trusted.
        evidence.verification_status = EvidenceStatus.REJECTED.value
        if requirement.status != RequirementStatus.UNCLEAR.value:
            requirement.status = RequirementStatus.UNCLEAR.value
            requirement.version = (requirement.version or 1) + 1
        db.flush()
        return evidence

    if evidence.verification_status == EvidenceStatus.VERIFIED.value:
        # Already verified and the source is unchanged; re-check for the report.
        check = verify_quote(
            source.raw_content, evidence.quote, evidence.char_start
        )
        if check.status != EvidenceStatus.VERIFIED.value:
            evidence.verification_status = EvidenceStatus.REJECTED.value
            if requirement.status != RequirementStatus.UNCLEAR.value:
                requirement.status = RequirementStatus.UNCLEAR.value
                requirement.version = (requirement.version or 1) + 1
            db.flush()
        return evidence

    check = verify_quote(source.raw_content, evidence.quote)
    evidence.verification_status = check.status
    evidence.match_kind = check.match_kind
    evidence.char_start = check.char_start
    evidence.char_end = check.char_end
    evidence.verified_at = _now() if check.is_verified else None
    db.flush()
    return evidence


def update_requirement(
    db: Session,
    *,
    requirement: Requirement,
    user: User,
    statement: str | None = None,
    category: str | None = None,
    status: str | None = None,
    note: str | None = None,
    expected_version: int | None = None,
) -> Requirement:
    """Apply a human edit and audit it. Humans can confirm only with evidence.

    Version policy: increments version exactly once only when persisted
    requirement state actually changes; rejected/failed/no-op do not.
    """
    if requirement.archived_at is not None:
        raise AppError(
            ErrorCode.INVALID_INPUT,
            "Archived requirements cannot be edited until restored.",
            409,
        )
    if expected_version is not None and expected_version != requirement.version:
        raise AppError(
            ErrorCode.INVALID_INPUT,
            f"Stale version: expected {expected_version}, current {requirement.version}. Refresh and retry.",
            409,
        )
    old_value: dict[str, object] = {}
    new_value: dict[str, object] = {}

    if statement is not None and statement.strip() and statement.strip() != requirement.statement:
        old_value["statement"] = requirement.statement
        requirement.statement = statement.strip()[:4000]
        new_value["statement"] = requirement.statement

    if category is not None and category != requirement.category:
        if category not in {value.value for value in RequirementCategory}:
            raise AppError(ErrorCode.INVALID_INPUT, "Unknown requirement category.", 422)
        old_value["category"] = requirement.category
        requirement.category = category
        new_value["category"] = category

    if status is not None and status != requirement.status:
        if status not in HUMAN_EDITABLE_STATUSES:
            raise AppError(
                ErrorCode.INVALID_INPUT,
                "That status cannot be set by hand.",
                422,
            )
        if status in COMMITTING_STATUSES:
            evidence = requirement_evidence(db, requirement)
            if evidence is None or evidence.verification_status != EvidenceStatus.VERIFIED.value:
                raise AppError(
                    ErrorCode.UNVERIFIED_REQUIREMENT,
                    "A requirement needs a verified quotation before it can be confirmed.",
                    409,
                )
        old_value["status"] = requirement.status
        requirement.status = status
        new_value["status"] = status

    if note is not None and note != requirement.review_note:
        old_value["review_note"] = requirement.review_note
        requirement.review_note = note
        new_value["review_note"] = note

    if new_value:
        requirement.provenance = RequirementProvenance.HUMAN.value
        requirement.version = (requirement.version or 1) + 1
        record_event(
            db,
            workspace_id=requirement.workspace_id,
            project_id=requirement.project_id,
            action="edited",
            entity_type="requirement",
            entity_id=requirement.id,
            actor_user_id=user.id,
            old_value=old_value,
            new_value=new_value,
            reason="Human review",
        )
        db.flush()
    return requirement


def _has_verified_evidence(db: Session, requirement: Requirement) -> bool:
    evidence = requirement_evidence(db, requirement)
    return evidence is not None and evidence.verification_status == EvidenceStatus.VERIFIED.value


def review_requirement(
    db: Session,
    *,
    requirement: Requirement,
    user: User,
    action: str,
    note: str | None = None,
    expected_version: int | None = None,
) -> Requirement:
    """Apply one human review action and record an append-only decision."""
    if requirement.archived_at is not None:
        raise AppError(
            ErrorCode.INVALID_INPUT,
            "Archived requirements cannot be reviewed until restored.",
            409,
        )
    if expected_version is not None and expected_version != requirement.version:
        raise AppError(
            ErrorCode.INVALID_INPUT,
            f"Stale version: expected {expected_version}, current {requirement.version}. Refresh and retry.",
            409,
        )
    from app.modules.analysis.transitions import validate_review_transition

    if action not in {
        "approve",
        "reject",
        "mark_unclear",
        "mark_conflicting",
        "mark_missing",
        "accept_assumption",
        "reject_assumption",
        "reconsider_assumption",
    }:
        raise AppError(ErrorCode.INVALID_INPUT, "Unknown review action.", 422)

    old_status = requirement.status
    new_status = validate_review_transition(
        requirement, action, has_verified_evidence=_has_verified_evidence(db, requirement)
    )

    requirement.status = new_status
    requirement.provenance = RequirementProvenance.HUMAN.value
    requirement.reviewed_by_id = user.id
    requirement.reviewed_at = _now()
    requirement.review_note = note
    requirement.version = (requirement.version or 1) + 1
    db.flush()

    db.add(
        RequirementDecision(
            requirement_id=requirement.id,
            workspace_id=requirement.workspace_id,
            project_id=requirement.project_id,
            actor_user_id=user.id,
            action=action,
            previous_status=old_status,
            new_status=new_status,
            note=note,
            created_at=_now(),
        )
    )

    record_event(
        db,
        workspace_id=requirement.workspace_id,
        project_id=requirement.project_id,
        action="reviewed",
        entity_type="requirement",
        entity_id=requirement.id,
        actor_user_id=user.id,
        old_value={"status": old_status},
        new_value={"status": new_status, "review_action": action, "note": note},
        reason=note or "Human review",
    )
    db.flush()
    return requirement


def convert_assumption_to_confirmed(
    db: Session,
    *,
    requirement: Requirement,
    user: User,
    source: ClientRequest,
    quote: str | None,
    statement: str | None = None,
    note: str | None = None,
    expected_version: int | None = None,
) -> Requirement:
    """Create an evidence-backed confirmed requirement from an assumption.

    The original assumption and its decision history are preserved; a new
    requirement is created instead of overwriting the assumption.
    """
    if expected_version is not None and expected_version != requirement.version:
        raise AppError(
            ErrorCode.INVALID_INPUT,
            f"Stale version: expected {expected_version}, current {requirement.version}. Refresh and retry.",
            409,
        )
    if requirement.status != RequirementStatus.ASSUMPTION.value:
        raise AppError(
            ErrorCode.INVALID_INPUT,
            "Only an assumption can be converted to a confirmed requirement.",
            409,
        )

    existing_conversion = db.scalar(
        select(Requirement).where(Requirement.converted_from_id == requirement.id).limit(1)
    )
    if existing_conversion is not None:
        raise AppError(
            ErrorCode.INVALID_INPUT,
            "This assumption has already been converted.",
            409,
        )
    if source.project_id != requirement.project_id:
        raise AppError(ErrorCode.SOURCE_NOT_FOUND, "Source not found.", 404)
    if source.workspace_id != requirement.workspace_id:
        raise AppError(ErrorCode.SOURCE_NOT_FOUND, "Source not found.", 404)

    if not quote or not quote.strip():
        raise AppError(
            ErrorCode.UNVERIFIED_REQUIREMENT,
            "Verified evidence is required to convert an assumption.",
            409,
        )
    check = verify_quote(source.raw_content, quote)
    if check.status != EvidenceStatus.VERIFIED.value:
        raise AppError(
            ErrorCode.UNVERIFIED_REQUIREMENT,
            "The quotation could not be verified against the source.",
            409,
        )

    # Create with a non-committing status first, then attach verified evidence.
    new_requirement = Requirement(
        workspace_id=requirement.workspace_id,
        project_id=requirement.project_id,
        analysis_run_id=requirement.analysis_run_id,
        category=requirement.category,
        statement=(statement.strip() if statement else requirement.statement)[:4000],
        status=RequirementStatus.SUGGESTED.value,
        is_explicit=True,
        confidence=requirement.confidence,
        provenance=RequirementProvenance.HUMAN.value,
        converted_from_id=requirement.id,
    )
    db.add(new_requirement)
    db.flush()

    db.add(
        RequirementEvidence(
            requirement_id=new_requirement.id,
            workspace_id=requirement.workspace_id,
            source_request_id=source.id,
            quote=quote,
            char_start=check.char_start,
            char_end=check.char_end,
            verification_status=check.status,
            match_kind=check.match_kind,
            source_sha256=source.content_sha256,
            verified_at=_now(),
        )
    )
    db.flush()
    new_requirement.status = RequirementStatus.CONFIRMED.value
    db.flush()

    db.add(
        RequirementSource(
            requirement_id=new_requirement.id,
            workspace_id=requirement.workspace_id,
            source_request_id=source.id,
            relation="original",
        )
    )

    # Preserve the original assumption and record the conversion decision.
    requirement.version = (requirement.version or 1) + 1
    db.add(
        RequirementDecision(
            requirement_id=requirement.id,
            workspace_id=requirement.workspace_id,
            project_id=requirement.project_id,
            actor_user_id=user.id,
            action="converted_to_confirmed",
            previous_status=requirement.status,
            new_status=requirement.status,
            note=note,
            created_at=_now(),
        )
    )

    record_event(
        db,
        workspace_id=requirement.workspace_id,
        project_id=requirement.project_id,
        action="converted",
        entity_type="requirement",
        entity_id=requirement.id,
        actor_user_id=user.id,
        old_value={"status": requirement.status},
        new_value={
            "converted_requirement_id": str(new_requirement.id),
            "evidence_source_id": str(source.id),
            "note": note,
        },
        reason=note or "Assumption converted to confirmed requirement",
    )
    db.flush()
    return new_requirement


def request_clarification(
    db: Session,
    *,
    requirement: Requirement,
    user: User,
    question: str | None = None,
    priority: str = "medium",
    note: str | None = None,
) -> ClarificationQuestion:
    """Create a clarification question linked to a requirement/assumption."""
    if priority not in {"blocker", "high", "medium", "low"}:
        priority = "medium"
    cq = ClarificationQuestion(
        workspace_id=requirement.workspace_id,
        project_id=requirement.project_id,
        analysis_run_id=requirement.analysis_run_id,
        requirement_id=requirement.id,
        question=(question.strip() if question else f"Please clarify: {requirement.statement}")[:2000],
        priority=priority,
        answer_options=["Yes", "No", "Partially", "Not applicable"],
        status="open",
    )
    db.add(cq)
    db.flush()
    record_event(
        db,
        workspace_id=requirement.workspace_id,
        project_id=requirement.project_id,
        action="clarification_requested",
        entity_type="requirement",
        entity_id=requirement.id,
        actor_user_id=user.id,
        new_value={"clarification_question_id": str(cq.id), "note": note},
        reason=note or "Clarification requested for assumption",
    )
    db.flush()
    return cq


def get_run(db: Session, run_id: uuid.UUID) -> AnalysisRun:
    """Load an analysis run or raise a safe 404."""
    run = db.get(AnalysisRun, run_id)
    if run is None:
        raise AppError(ErrorCode.ANALYSIS_NOT_FOUND, "Analysis not found.", 404)
    return run


def get_requirement(db: Session, requirement_id: uuid.UUID, *, lock: bool = False) -> Requirement:
    """Load a requirement or raise a safe 404."""
    if lock:
        requirement = db.scalar(
            select(Requirement).where(Requirement.id == requirement_id).with_for_update()
        )
    else:
        requirement = db.get(Requirement, requirement_id)
    if requirement is None:
        raise AppError(ErrorCode.REQUIREMENT_NOT_FOUND, "Requirement not found.", 404)
    return requirement


def create_requirement(
    db: Session,
    *,
    project: Project,
    source: ClientRequest,
    user: User,
    statement: str,
    category: str,
    status: str = RequirementStatus.UNCLEAR.value,
    quote: str | None = None,
    analysis_run_id: uuid.UUID | None = None,
) -> Requirement:
    """Create a manually reviewed requirement without weakening evidence rules."""
    if analysis_run_id is None:
        run = db.scalars(
            select(AnalysisRun)
            .where(AnalysisRun.project_id == project.id)
            .order_by(AnalysisRun.created_at.desc())
            .limit(1)
        ).first()
        if run is None:
            run = AnalysisRun(
                workspace_id=project.workspace_id,
                project_id=project.id,
                source_request_id=source.id,
                engine=AnalysisEngine.RULE.value,
                status=AnalysisStatus.SUCCEEDED.value,
            )
            db.add(run)
            db.flush()
        analysis_run_id = run.id

    if status not in HUMAN_EDITABLE_STATUSES and status not in COMMITTING_STATUSES:
        raise AppError(ErrorCode.INVALID_INPUT, "Unknown requirement status.", 422)
    if category not in {value.value for value in RequirementCategory}:
        raise AppError(ErrorCode.INVALID_INPUT, "Unknown requirement category.", 422)

    requirement = Requirement(
        workspace_id=project.workspace_id,
        project_id=project.id,
        analysis_run_id=analysis_run_id,
        category=category,
        statement=statement.strip()[:4000],
        status=RequirementStatus.SUGGESTED.value
        if status in COMMITTING_STATUSES
        else status,
        is_explicit=True,
        provenance=RequirementProvenance.HUMAN.value,
    )
    db.add(requirement)
    db.flush()

    if status in COMMITTING_STATUSES:
        if not quote:
            raise AppError(
                ErrorCode.UNVERIFIED_REQUIREMENT,
                "A confirmed requirement needs a verified quotation.",
                409,
            )
        check = verify_quote(source.raw_content, quote)
        if check.status != EvidenceStatus.VERIFIED.value:
            raise AppError(
                ErrorCode.UNVERIFIED_REQUIREMENT,
                "The quotation could not be verified against the source.",
                409,
            )
        db.add(
            RequirementEvidence(
                requirement_id=requirement.id,
                workspace_id=project.workspace_id,
                source_request_id=source.id,
                quote=quote,
                char_start=check.char_start,
                char_end=check.char_end,
                verification_status=check.status,
                match_kind=check.match_kind,
                source_sha256=source.content_sha256,
                verified_at=datetime.now(timezone.utc),
            )
        )
        db.flush()
        requirement.status = status
        db.flush()

    db.add(
        RequirementSource(
            requirement_id=requirement.id,
            workspace_id=project.workspace_id,
            source_request_id=source.id,
            relation="original",
        )
    )
    db.flush()
    return requirement


def archive_requirement(
    db: Session,
    *,
    requirement: Requirement,
    user: User,
    expected_version: int | None = None,
) -> Requirement:
    """Soft-archive a requirement while preserving evidence and history."""
    if expected_version is not None and expected_version != requirement.version:
        raise AppError(
            ErrorCode.INVALID_INPUT,
            f"Stale version: expected {expected_version}, current {requirement.version}. Refresh and retry.",
            409,
        )
    if requirement.archived_at is None:
        requirement.archived_at = _now()
        requirement.archived_by_id = user.id
        requirement.version = (requirement.version or 1) + 1
        record_event(
            db,
            workspace_id=requirement.workspace_id,
            project_id=requirement.project_id,
            action="archived",
            entity_type="requirement",
            entity_id=requirement.id,
            actor_user_id=user.id,
            old_value={"archived": False},
            new_value={"archived": True},
            reason="Requirement archived",
        )
        db.flush()
    return requirement


def restore_requirement(
    db: Session,
    *,
    requirement: Requirement,
    user: User,
    expected_version: int | None = None,
) -> Requirement:
    """Restore a soft-archived requirement."""
    if expected_version is not None and expected_version != requirement.version:
        raise AppError(
            ErrorCode.INVALID_INPUT,
            f"Stale version: expected {expected_version}, current {requirement.version}. Refresh and retry.",
            409,
        )
    if requirement.archived_at is not None:
        requirement.archived_at = None
        requirement.archived_by_id = None
        requirement.version = (requirement.version or 1) + 1
        record_event(
            db,
            workspace_id=requirement.workspace_id,
            project_id=requirement.project_id,
            action="restored",
            entity_type="requirement",
            entity_id=requirement.id,
            actor_user_id=user.id,
            old_value={"archived": True},
            new_value={"archived": False},
            reason="Requirement restored",
        )
        db.flush()
    return requirement


__all__ = [
    "AI_FALLBACK_NOTICE",
    "HUMAN_EDITABLE_STATUSES",
    "classify_status",
    "archive_requirement",
    "attach_reply_evidence",
    "convert_assumption_to_confirmed",
    "create_requirement",
    "get_requirement",
    "get_run",
    "requirement_evidence",
    "requirements_for_run",
    "record_clarification_reply",
    "request_clarification",
    "restore_requirement",
    "review_requirement",
    "run_analysis",
    "update_requirement",
    "verify_requirement",
]


def record_clarification_reply(
    db: Session,
    *,
    question: "ClarificationQuestion",
    user: User,
    text: str,
) -> "ClientRequest":
    """Record a client reply against a clarification question.

    The reply is preserved as an immutable ``client_reply`` source record and
    linked back to the question. It does not confirm anything by itself.
    """
    from app.models.brief import ClarificationQuestion as _CQ

    if question.reply_source_id is not None:
        raise AppError(
            ErrorCode.INVALID_INPUT,
            "A reply has already been recorded for this question.",
            409,
        )
    project = db.get(Project, question.project_id)
    if project is None:
        raise AppError(ErrorCode.SOURCE_NOT_FOUND, "Project not found.", 404)

    import hashlib

    source = ClientRequest(
        workspace_id=question.workspace_id,
        project_id=question.project_id,
        created_by_id=user.id,
        raw_content=text,
        content_sha256=hashlib.sha256(text.encode()).hexdigest(),
        source=SourceType.CLIENT_REPLY.value,
        label=f"Reply to clarification question {question.id}",
        pii_redacted=False,
    )
    db.add(source)
    db.flush()

    question.reply_source_id = source.id
    question.replied_at = _now()
    question.replied_by_id = user.id
    question.status = "answered"
    db.flush()

    record_event(
        db,
        workspace_id=question.workspace_id,
        project_id=question.project_id,
        action="clarification_replied",
        entity_type="clarification_question",
        entity_id=question.id,
        actor_user_id=user.id,
        new_value={"reply_source_id": str(source.id)},
        reason="Client reply recorded",
    )
    db.flush()
    return source


def attach_reply_evidence(
    db: Session,
    *,
    requirement: Requirement,
    user: User,
    source: "ClientRequest",
    quote: str,
    note: str | None = None,
) -> RequirementEvidence:
    """Create a verified evidence reference from a client reply.

    The quotation is verified against the immutable reply text. Does not
    change the requirement status; a human must review afterwards.
    """
    if source.workspace_id != requirement.workspace_id or source.project_id != requirement.project_id:
        raise AppError(ErrorCode.SOURCE_NOT_FOUND, "Source not found.", 404)
    if source.source != SourceType.CLIENT_REPLY.value:
        raise AppError(ErrorCode.INVALID_INPUT, "Source is not a client reply.", 422)

    # prevent duplicate evidence attachment for the same span
    check = verify_quote(source.raw_content, quote)
    if check.status != EvidenceStatus.VERIFIED.value:
        raise AppError(
            ErrorCode.UNVERIFIED_REQUIREMENT,
            "The quotation could not be verified against the reply.",
            409,
        )

    # duplicate span check
    existing = db.scalar(
        select(RequirementEvidence).where(
            RequirementEvidence.requirement_id == requirement.id,
            RequirementEvidence.source_request_id == source.id,
            RequirementEvidence.char_start == check.char_start,
            RequirementEvidence.char_end == check.char_end,
        )
    )
    if existing is not None:
        return existing

    evidence = RequirementEvidence(
        requirement_id=requirement.id,
        workspace_id=requirement.workspace_id,
        source_request_id=source.id,
        quote=quote,
        char_start=check.char_start,
        char_end=check.char_end,
        verification_status=check.status,
        match_kind=check.match_kind,
        source_sha256=source.content_sha256,
        verified_at=_now(),
    )
    db.add(evidence)
    db.flush()

    # link requirement <-> source as reply if not already
    existing_link = db.scalar(
        select(RequirementSource).where(
            RequirementSource.requirement_id == requirement.id,
            RequirementSource.source_request_id == source.id,
        )
    )
    if existing_link is None:
        db.add(
            RequirementSource(
                requirement_id=requirement.id,
                workspace_id=requirement.workspace_id,
                source_request_id=source.id,
                relation="reply",
            )
        )
        db.flush()

    record_event(
        db,
        workspace_id=requirement.workspace_id,
        project_id=requirement.project_id,
        action="reply_evidence_attached",
        entity_type="requirement",
        entity_id=requirement.id,
        actor_user_id=user.id,
        new_value={"source_id": str(source.id), "note": note},
        reason=note or "Client reply evidence attached",
    )
    db.flush()
    return evidence
