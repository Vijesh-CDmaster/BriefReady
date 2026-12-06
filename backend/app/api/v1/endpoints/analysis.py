"""Analysis, requirement and evidence endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter
from sqlalchemy import func, select

from app.api.v1.deps import (
    AppSettings,
    CurrentUser,
    DbSession,
    require_project_permission,
)
from app.core.errors import AppError, ErrorCode
from app.models.analysis import AnalysisRun, Requirement
from app.models.client_request import ClientRequest
from app.modules.analysis.service import (
    create_requirement,
    get_requirement,
    get_run,
    requirement_evidence,
    requirements_for_run,
    run_analysis,
    update_requirement,
    verify_requirement,
)
from app.modules.workspaces.permissions import Permission
from app.schemas.analysis import (
    AnalysisListResponse,
    AnalysisRequest,
    AnalysisResponse,
    AnalysisRunSummary,
    EvidenceResponse,
    RequirementCreateRequest,
    RequirementResponse,
    RequirementUpdateRequest,
)

router = APIRouter(tags=["analysis"])


def _to_requirement(db: DbSession, requirement: Requirement) -> RequirementResponse:
    payload = RequirementResponse.model_validate(requirement)
    evidence = requirement_evidence(db, requirement)
    payload.evidence = (
        [EvidenceResponse.model_validate(evidence)] if evidence is not None else []
    )
    return payload


def _to_analysis(db: DbSession, run: AnalysisRun) -> AnalysisResponse:
    payload = AnalysisResponse.model_validate(run)
    payload.requirements = [
        _to_requirement(db, requirement)
        for requirement in requirements_for_run(db, run)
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
    analysis_id: uuid.UUID, db: DbSession, user: CurrentUser
) -> AnalysisResponse:
    """Return a run the user may read, with requirements and evidence."""
    run = get_run(db, analysis_id)
    require_project_permission(db, run.project_id, user, Permission.PROJECT_READ)
    return _to_analysis(db, run)


@router.post(
    "/requirements/{requirement_id}/verify",
    response_model=RequirementResponse,
    summary="Re-verify a requirement's quotation",
)
def verify_requirement_endpoint(
    requirement_id: uuid.UUID, db: DbSession, user: CurrentUser
) -> RequirementResponse:
    """Recompute the quotation against the preserved source and report."""
    requirement = get_requirement(db, requirement_id)
    require_project_permission(
        db, requirement.project_id, user, Permission.PROJECT_UPDATE
    )
    verify_requirement(db, requirement)
    db.commit()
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
    requirement = get_requirement(db, requirement_id)
    require_project_permission(
        db, requirement.project_id, user, Permission.PROJECT_UPDATE
    )
    update_requirement(
        db,
        requirement=requirement,
        user=user,
        statement=payload.statement,
        category=payload.category.value if payload.category else None,
        status=payload.status.value if payload.status else None,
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
    db.commit()
    return _to_requirement(db, requirement)


__all__ = ["router"]
