"""Scope-intelligence endpoints: ambiguities, gaps, conflicts and resolution."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.deps import CurrentUser, DbSession, require_project_permission
from app.models import ClientRequest, Project, Requirement, User
from app.models.scope import ScopeFinding
from app.modules.workspaces.permissions import Permission
from app.schemas.scope import (
    FindingList,
    FindingResponse,
    ResolveRequest,
    ScopeSummary,
)
from app.modules.analysis.scope_service import detect_and_store, list_findings, resolve

router = APIRouter(tags=["scope"])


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
    status_code=200,
)
def detect_scope(
    project_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
) -> FindingList:
    """Re-run deterministic detection over the newest source and its requirements."""
    project = require_project_permission(db, project_id, user, Permission.PROJECT_UPDATE)

    source = _latest_source(db, project_id)
    if source is None:
        from fastapi import HTTPException, status

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This project has no preserved request yet.",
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
    db: DbSession,
    user: CurrentUser,
    kind: str | None = Query(default=None),
    finding_status: str | None = Query(default=None, alias="status"),
) -> FindingList:
    require_project_permission(db, project_id, user, Permission.PROJECT_READ)
    findings = list_findings(db, project_id, kind=kind, status=finding_status)
    return _as_list(findings, project_id)


@router.get("/projects/{project_id}/scope/summary", response_model=ScopeSummary)
def scope_summary(
    project_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
) -> ScopeSummary:
    require_project_permission(db, project_id, user, Permission.PROJECT_READ)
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


@router.post("/scope-findings/{finding_id}/resolve", response_model=FindingResponse)
def resolve_finding(
    finding_id: uuid.UUID,
    payload: ResolveRequest,
    db: DbSession,
    user: CurrentUser,
) -> ScopeFinding:
    finding = db.get(ScopeFinding, finding_id)
    if finding is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Finding not found.")
    require_project_permission(db, finding.project_id, user, Permission.PROJECT_UPDATE)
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
