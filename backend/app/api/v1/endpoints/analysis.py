"""Analysis, requirement and evidence endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.v1.deps import (
    AppSettings,
    CurrentUser,
    DbSession,
    require_project_permission,
)
from app.core.errors import AppError, ErrorCode
from app.models.analysis import AnalysisRun, Requirement, RequirementEvidence
from app.models.client_request import ClientRequest
from app.modules.analysis.service import (
    archive_requirement,
    attach_reply_evidence,
    convert_assumption_to_confirmed,
    create_requirement,
    get_requirement,
    get_run,
    record_clarification_reply,
    request_clarification,
    requirement_evidence,
    requirements_for_run,
    restore_requirement,
    review_requirement,
    run_analysis,
    update_requirement,
    verify_requirement,
)
from app.modules.workspaces.permissions import Permission
from app.models import RequirementDecision, User
from app.schemas.analysis import (
    AnalysisListResponse,
    AnalysisRequest,
    AnalysisResponse,
    AnalysisRunSummary,
    AttachReplyEvidenceRequest,
    EvidenceResponse,
    ClarificationRequest,
    RequirementConversionRequest,
    RequirementCreateRequest,
    RequirementDecisionResponse,
    RequirementResponse,
    RequirementReviewRequest,
    RequirementUpdateRequest,
)

router = APIRouter(tags=["analysis"])


def _to_requirement(db: DbSession, requirement: Requirement) -> RequirementResponse:
    payload = RequirementResponse.model_validate(requirement)
    evidences = list(
        db.scalars(
            select(RequirementEvidence)
            .where(RequirementEvidence.requirement_id == requirement.id)
            .order_by(RequirementEvidence.created_at)
        ).all()
    )
    payload.evidence = [EvidenceResponse.model_validate(e) for e in evidences]
    if requirement.reviewed_by_id is not None:
        reviewer = db.get(User, requirement.reviewed_by_id)
        if reviewer is not None:
            payload.reviewed_by = getattr(reviewer, "display_name", None) or getattr(
                reviewer, "email", None
            )
    return payload


def _to_analysis(
    db: DbSession, run: AnalysisRun, *, include_archived: bool = False
) -> AnalysisResponse:
    payload = AnalysisResponse.model_validate(run)
    payload.requirements = [
        _to_requirement(db, requirement)
        for requirement in requirements_for_run(db, run, include_archived=include_archived)
    ]
    return payload


@router.post(
    "/projects/{project_id}/analysis",
    response_model=AnalysisResponse,
    status_code=201,
    summary="Analyse a preserved client request",
)
def create_analysis(
    project_id: uuid.UUID,
    payload: AnalysisRequest,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
) -> AnalysisResponse:
    """Extract requirements, verify every quotation and persist the result."""
    project = require_project_permission(db, project_id, user, Permission.PROJECT_UPDATE)

    source = db.get(ClientRequest, payload.source_id)
    if source is None or source.project_id != project.id:
        raise AppError(ErrorCode.SOURCE_NOT_FOUND, "Source not found.", 404)

    run = run_analysis(
        db,
        project=project,
        source=source,
        user=user,
        settings=settings,
        use_ai=payload.use_ai,
        redactions=[(r.get("start"), r.get("end")) for r in (payload.redactions or []) if r.get("start") is not None and r.get("end") is not None],
    )
    db.commit()
    return _to_analysis(db, run)


@router.get(
    "/projects/{project_id}/analysis",
    response_model=AnalysisListResponse,
    summary="List analysis runs for a project",
)
def list_analysis(
    project_id: uuid.UUID, db: DbSession, user: CurrentUser
) -> AnalysisListResponse:
    """Return the project's analysis history, newest first."""
    project = require_project_permission(db, project_id, user, Permission.PROJECT_READ)
    items = list(
        db.scalars(
            select(AnalysisRun)
            .where(AnalysisRun.project_id == project.id)
            .order_by(AnalysisRun.created_at.desc(), AnalysisRun.id.desc())
        ).all()
    )
    total = db.scalar(
        select(func.count())
        .select_from(AnalysisRun)
        .where(AnalysisRun.project_id == project.id)
    )
    return AnalysisListResponse(
        items=[AnalysisRunSummary.model_validate(item) for item in items],
        total=int(total or 0),
    )


@router.get(
    "/analysis/{analysis_id}",
    response_model=AnalysisResponse,
    summary="Read one analysis run with its requirements",
)
def read_analysis(
    analysis_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    include_archived: bool = Query(default=False),
) -> AnalysisResponse:
    """Return a run the user may read, with requirements and evidence."""
    run = get_run(db, analysis_id)
    require_project_permission(db, run.project_id, user, Permission.PROJECT_READ)
    return _to_analysis(db, run, include_archived=include_archived)


@router.get(
    "/requirements/{requirement_id}",
    response_model=RequirementResponse,
    summary="Read one requirement",
)
def get_requirement_endpoint(
    requirement_id: uuid.UUID, db: DbSession, user: CurrentUser
) -> RequirementResponse:
    """Return a single requirement the user may read."""
    requirement = get_requirement(db, requirement_id)
    require_project_permission(
        db, requirement.project_id, user, Permission.PROJECT_READ
    )
    return _to_requirement(db, requirement)


@router.post(
    "/requirements/{requirement_id}/verify",
    response_model=RequirementResponse,
    summary="Re-verify a requirement's quotation",
)
def verify_requirement_endpoint(
    requirement_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    version: int = Query(..., ge=1),
) -> RequirementResponse:
    """Recompute the quotation against the preserved source and report."""
    requirement = get_requirement(db, requirement_id, lock=True)
    require_project_permission(
        db, requirement.project_id, user, Permission.PROJECT_UPDATE
    )
    try:
        verify_requirement(db, requirement, expected_version=version)
        db.commit()
    except AppError as exc:
        db.rollback()
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    except Exception:
        db.rollback()
        raise
    return _to_requirement(db, requirement)


@router.patch(
    "/requirements/{requirement_id}",
    response_model=RequirementResponse,
    summary="Correct a requirement",
)
def update_requirement_endpoint(
    requirement_id: uuid.UUID,
    payload: RequirementUpdateRequest,
    db: DbSession,
    user: CurrentUser,
) -> RequirementResponse:
    """Apply a human edit; a confirmation still needs verified evidence."""
    requirement = get_requirement(db, requirement_id, lock=True)
    require_project_permission(
        db, requirement.project_id, user, Permission.PROJECT_UPDATE
    )
    from app.modules.changes import service as change_service

    before = {
        "statement": requirement.statement,
        "category": requirement.category,
        "status": requirement.status,
    }
    update_requirement(
        db,
        requirement=requirement,
        user=user,
        statement=payload.statement,
        category=payload.category.value if payload.category else None,
        status=payload.status.value if payload.status else None,
        note=payload.note,
        expected_version=payload.version,
    )
    change_service.record_requirement_diff(
        db,
        requirement=requirement,
        previous=before,
        new={
            "statement": requirement.statement,
            "category": requirement.category,
            "status": requirement.status,
        },
        reason=payload.note or "Requirement edited",
        author_user_id=user.id,
    )
    db.commit()
    return _to_requirement(db, requirement)


@router.post(
    "/projects/{project_id}/requirements",
    response_model=RequirementResponse,
    status_code=201,
    summary="Manually add a requirement",
)
def create_requirement_endpoint(
    project_id: uuid.UUID,
    payload: RequirementCreateRequest,
    db: DbSession,
    user: CurrentUser,
) -> RequirementResponse:
    project = require_project_permission(db, project_id, user, Permission.PROJECT_UPDATE)
    source = db.get(ClientRequest, payload.source_id)
    if source is None or source.project_id != project.id:
        raise AppError(ErrorCode.SOURCE_NOT_FOUND, "Source not found.", 404)
    requirement = create_requirement(
        db,
        project=project,
        source=source,
        user=user,
        statement=payload.statement,
        category=payload.category.value,
        status=payload.status.value,
        quote=payload.quote,
        analysis_run_id=payload.analysis_run_id,
    )
    from app.modules.changes import service as change_service

    change_service.record_change(
        db,
        project_id=project.id,
        workspace_id=project.workspace_id,
        change_type="addition",
        entity_type="requirement",
        entity_id=requirement.id,
        requirement_id=requirement.id,
        new_value={
            "statement": requirement.statement,
            "category": requirement.category,
            "status": requirement.status,
        },
        reason="Requirement added",
        source_request_id=source.id,
        author_user_id=user.id,
    )
    db.commit()
    return _to_requirement(db, requirement)


@router.post(
    "/requirements/{requirement_id}/review",
    response_model=RequirementResponse,
    summary="Review a requirement",
)
def review_requirement_endpoint(
    requirement_id: uuid.UUID,
    payload: RequirementReviewRequest,
    db: DbSession,
    user: CurrentUser,
) -> RequirementResponse:
    """Apply one human review action and record its decision."""
    requirement = get_requirement(db, requirement_id, lock=True)
    require_project_permission(
        db, requirement.project_id, user, Permission.PROJECT_UPDATE
    )
    before_status = requirement.status
    review_requirement(
        db,
        requirement=requirement,
        user=user,
        action=payload.action,
        note=payload.note,
        expected_version=payload.version,
    )
    if requirement.status != before_status:
        from app.modules.changes import service as change_service

        change_service.record_requirement_diff(
            db,
            requirement=requirement,
            previous={"status": before_status},
            new={"status": requirement.status},
            reason=f"Review action: {payload.action}",
            author_user_id=user.id,
        )
    db.commit()
    return _to_requirement(db, requirement)


@router.get(
    "/requirements/{requirement_id}/decisions",
    response_model=list[RequirementDecisionResponse],
    summary="List requirement review decisions",
)
def list_requirement_decisions(
    requirement_id: uuid.UUID, db: DbSession, user: CurrentUser
) -> list[RequirementDecisionResponse]:
    """Return the chronological review history for one requirement."""
    requirement = get_requirement(db, requirement_id)
    require_project_permission(
        db, requirement.project_id, user, Permission.PROJECT_READ
    )
    decisions = list(
        db.scalars(
            select(RequirementDecision)
            .where(RequirementDecision.requirement_id == requirement.id)
            .order_by(RequirementDecision.created_at.asc(), RequirementDecision.id.asc())
        ).all()
    )
    actor_ids = {d.actor_user_id for d in decisions if d.actor_user_id}
    actors: dict[uuid.UUID, str] = {}
    if actor_ids:
        for u in db.scalars(select(User).where(User.id.in_(actor_ids))).all():
            actors[u.id] = getattr(u, "display_name", None) or getattr(u, "email", None) or str(u.id)
    result: list[RequirementDecisionResponse] = []
    for decision in decisions:
        payload = RequirementDecisionResponse.model_validate(decision)
        payload.actor = actors.get(decision.actor_user_id) if decision.actor_user_id else None
        result.append(payload)
    return result


@router.post(
    "/requirements/{requirement_id}/convert",
    response_model=RequirementResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Convert an assumption to a confirmed requirement",
)
def convert_requirement_endpoint(
    requirement_id: uuid.UUID,
    payload: RequirementConversionRequest,
    db: DbSession,
    user: CurrentUser,
) -> RequirementResponse:
    requirement = get_requirement(db, requirement_id, lock=True)
    require_project_permission(
        db, requirement.project_id, user, Permission.PROJECT_UPDATE
    )
    if payload.source_id is not None:
        source = db.get(ClientRequest, payload.source_id)
    elif requirement.evidence:
        source = db.get(ClientRequest, requirement.evidence[0].source_request_id)
    else:
        source = db.scalars(
            select(ClientRequest)
            .where(ClientRequest.project_id == requirement.project_id)
            .order_by(ClientRequest.created_at.desc())
        ).first()
    if source is None or source.project_id != requirement.project_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source not found")
    try:
        converted = convert_assumption_to_confirmed(
            db,
            requirement=requirement,
            user=user,
            source=source,
            quote=payload.quote,
            statement=payload.statement,
            note=payload.note,
            expected_version=payload.version,
        )
        db.commit()
    except AppError as exc:
        db.rollback()
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This assumption has already been converted.",
        )
    except Exception:
        db.rollback()
        raise
    db.refresh(converted)
    return _to_requirement(db, converted)


@router.post(
    "/requirements/{requirement_id}/clarify",
    status_code=status.HTTP_201_CREATED,
    summary="Request clarification for a requirement",
)
def clarify_requirement_endpoint(
    requirement_id: uuid.UUID,
    payload: ClarificationRequest,
    db: DbSession,
    user: CurrentUser,
) -> dict:
    requirement = get_requirement(db, requirement_id)
    require_project_permission(
        db, requirement.project_id, user, Permission.PROJECT_UPDATE
    )
    try:
        question = request_clarification(
            db,
            requirement=requirement,
            user=user,
            question=payload.question,
            priority=payload.priority,
            note=payload.note,
        )
        db.commit()
    except AppError as exc:
        db.rollback()
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    except Exception:
        db.rollback()
        raise
    return {"id": str(question.id), "question": question.question, "status": question.status}


@router.post(
    "/requirements/{requirement_id}/reply-evidence",
    response_model=RequirementResponse,
    status_code=201,
    summary="Attach verified evidence from a client reply",
)
def attach_reply_evidence_endpoint(
    requirement_id: uuid.UUID,
    payload: AttachReplyEvidenceRequest,
    db: DbSession,
    user: CurrentUser,
) -> RequirementResponse:
    requirement = get_requirement(db, requirement_id, lock=True)
    require_project_permission(
        db, requirement.project_id, user, Permission.PROJECT_UPDATE
    )
    if payload.source_id is not None:
        source = db.get(ClientRequest, payload.source_id)
    else:
        # find a reply source linked via clarification question for this requirement
        from app.models.brief import ClarificationQuestion

        q = db.scalars(
            select(ClarificationQuestion)
            .where(ClarificationQuestion.requirement_id == requirement.id)
            .order_by(ClarificationQuestion.created_at.desc())
        ).first()
        source = db.get(ClientRequest, q.reply_source_id) if (q and q.reply_source_id) else None
    if source is None or source.project_id != requirement.project_id:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Reply source not found")
    try:
        attach_reply_evidence(
            db,
            requirement=requirement,
            user=user,
            source=source,
            quote=payload.quote,
            note=payload.note,
        )
        db.commit()
    except AppError as exc:
        db.rollback()
        from fastapi import HTTPException

        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    except Exception:
        db.rollback()
        raise
    db.refresh(requirement)
    return _to_requirement(db, requirement)


@router.post(
    "/requirements/{requirement_id}/archive",
    response_model=RequirementResponse,
    summary="Archive a requirement",
)
def archive_requirement_endpoint(
    requirement_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    version: int = Query(..., ge=1),
) -> RequirementResponse:
    """Soft-archive a requirement without deleting evidence or history."""
    requirement = get_requirement(db, requirement_id, lock=True)
    require_project_permission(
        db, requirement.project_id, user, Permission.PROJECT_UPDATE
    )
    archive_requirement(db, requirement=requirement, user=user, expected_version=version)
    from app.modules.changes import service as change_service

    change_service.record_change(
        db,
        project_id=requirement.project_id,
        workspace_id=requirement.workspace_id,
        change_type="removal",
        entity_type="requirement",
        entity_id=requirement.id,
        requirement_id=requirement.id,
        previous_value={"statement": requirement.statement},
        new_value={"archived": True},
        reason="Requirement archived",
        author_user_id=user.id,
    )
    db.commit()
    return _to_requirement(db, requirement)


@router.post(
    "/requirements/{requirement_id}/restore",
    response_model=RequirementResponse,
    summary="Restore an archived requirement",
)
def restore_requirement_endpoint(
    requirement_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    version: int = Query(..., ge=1),
) -> RequirementResponse:
    """Restore a soft-archived requirement."""
    requirement = get_requirement(db, requirement_id, lock=True)
    require_project_permission(
        db, requirement.project_id, user, Permission.PROJECT_UPDATE
    )
    restore_requirement(db, requirement=requirement, user=user, expected_version=version)
    from app.modules.changes import service as change_service

    change_service.record_change(
        db,
        project_id=requirement.project_id,
        workspace_id=requirement.workspace_id,
        change_type="reversion",
        entity_type="requirement",
        entity_id=requirement.id,
        requirement_id=requirement.id,
        previous_value={"archived": True},
        new_value={"statement": requirement.statement, "archived": False},
        reason="Requirement restored",
        author_user_id=user.id,
    )
    db.commit()
    return _to_requirement(db, requirement)


# Compatibility alias for clients that use the source-style "unarchive" name.
@router.post(
    "/requirements/{requirement_id}/unarchive",
    response_model=RequirementResponse,
    summary="Restore an archived requirement",
)
def unarchive_requirement_endpoint(
    requirement_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    version: int = Query(..., ge=1),
) -> RequirementResponse:
    return restore_requirement_endpoint(requirement_id, db, user, version=version)


__all__ = ["router"]
