"""Scope-intelligence endpoints: ambiguities, gaps, conflicts and resolution."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.deps import current_user, get_db, require_project_permission
from app.models import ClientRequest, Project, Requirement, User
from app.models.permissions import Permission
from app.models.scope import ScopeFinding
from app.schemas.scope import (
    FindingList,
    FindingResponse,
    ResolveRequest,
    ScopeSummary,
)
from app.modules.analysis.scope_service import detect_and_store, list_findings, resolve

router = APIRouter()


def _load_project(db: Session, project_id: uuid.UUID, user: User) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    require_project_permission(db, project_id, user, Permission.PROJECT_READ)
    return project


def _latest_source(db: Session, project_id: uuid.UUID) -> ClientRequest | None:
    return db.scalars(
        select(ClientRequest)
        .where(ClientRequest.project_id == project_id)
        .order_by(ClientRequest.created_at.desc())
        .limit(1)
    ).first()


@router.post(
    "/projects/{project_id}/scope/detect",
    response_model=FindingList,
    status_code=status.HTTP_200_OK,
)
def detect_scope(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> FindingList:
    """Re-run deterministic detection over the newest source and its requirements.

    Existing findings keep their resolution, so this is safe to call repeatedly.
    """
    project = _load_project(db, project_id, user)
    require_project_permission(db, project_id, user, Permission.PROJECT_UPDATE)

    source = _latest_source(db, project_id)
    if source is None:
        raise HTTPException(
            status_code=400, detail="This project has no preserved request yet."
        )

    statements = [
        row
        for row in db.scalars(
            select(Requirement.statement).where(Requirement.project_id == project_id)
        ).all()
    ]
    detect_and_store(db, project, source, statements)
    db.commit()

    findings = list_findings(db, project_id)
    return _as_list(findings, project_id)


@router.get("/projects/{project_id}/scope", response_model=FindingList)
def get_scope(
    project_id: uuid.UUID,
    kind: str | None = Query(default=None),
    finding_status: str | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> FindingList:
    _load_project(db, project_id, user)
    findings = list_findings(db, project_id, kind=kind, status=finding_status)
    return _as_list(findings, project_id)


@router.get("/projects/{project_id}/scope/summary", response_model=ScopeSummary)
def scope_summary(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> ScopeSummary:
    _load_project(db, project_id, user)
    findings = list_findings(db, project_id)
    return ScopeSummary(
        ambiguities=sum(1 for f in findings if f.kind == "ambiguity"),
        gaps=sum(1 for f in findings if f.kind == "gap"),
        conflicts=sum(1 for f in findings if f.kind == "conflict"),
        blockers=sum(
            1 for f in findings if f.priority == "blocker" and f.status == "open"
        ),
        open=sum(1 for f in findings if f.status == "open"),
        resolved=sum(1 for f in findings if f.status == "resolved"),
    )


@router.post(
    "/scope-findings/{finding_id}/resolve", response_model=FindingResponse
)
def resolve_finding(
    finding_id: uuid.UUID,
    payload: ResolveRequest,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> ScopeFinding:
    finding = db.get(ScopeFinding, finding_id)
    if finding is None:
        raise HTTPException(status_code=404, detail="Finding not found.")
    require_project_permission(
        db, finding.project_id, user, Permission.PROJECT_UPDATE
    )
    resolve(
        db,
        finding,
        status=payload.status,
        reason=payload.reason,
        user_id=user.id,
    )
    db.commit()
    db.refresh(finding)
    return finding


def _as_list(findings: list[ScopeFinding], project_id: uuid.UUID) -> FindingList:
    counts: dict[str, int] = {}
    for finding in findings:
        counts[finding.kind] = counts.get(finding.kind, 0) + 1
    return FindingList(
        items=[FindingResponse.model_validate(finding) for finding in findings],
        total=len(findings),
        counts=counts,
    )
