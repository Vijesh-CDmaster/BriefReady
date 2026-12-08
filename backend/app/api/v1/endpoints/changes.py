"""C8 change impact endpoints: detection, analysis, review and apply."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.api.v1.deps import CurrentUser, DbSession, require_project_permission
from app.models import ChangeImpact, ChangeRecord, ClarificationQuestion, Requirement
from app.modules.changes import service as change_service
from app.modules.workspaces.permissions import Permission
from app.schemas.changes import ChangeCreate, ChangeDecision

router = APIRouter(tags=["changes"])


def _get_change(db: DbSession, change_id: uuid.UUID) -> ChangeRecord:
    change = db.get(ChangeRecord, change_id)
    if change is None:
        raise HTTPException(status_code=404, detail="Change not found.")
    return change


def _get_impact(db: DbSession, change: ChangeRecord) -> ChangeImpact:
    impact = change_service.change_impact(db, change)
    if impact is None:
        raise HTTPException(status_code=409, detail="This change has no impact record.")
    return impact


@router.get("/projects/{project_id}/changes")
def list_changes(
    project_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    change_type: str | None = Query(default=None),
    status: str | None = Query(default=None),
    entity_type: str | None = Query(default=None),
) -> dict[str, Any]:
    """Change history for one project, newest first."""
    require_project_permission(db, project_id, user, Permission.PROJECT_READ)
    rows = change_service.list_changes(
        db,
        project_id,
        change_type=change_type,
        status=status,
        entity_type=entity_type,
    )
    return {
        "items": [change_service.serialize(db, row) for row in rows],
        "total": len(rows),
        "counts": change_service.status_counts(db, project_id),
    }


@router.post("/projects/{project_id}/changes", status_code=201)
def create_change(
    project_id: uuid.UUID,
    payload: ChangeCreate,
    db: DbSession,
    user: CurrentUser,
) -> dict[str, Any]:
    """Record a change the product does not detect itself (e.g. an objective)."""
    project = require_project_permission(db, project_id, user, Permission.PROJECT_UPDATE)
    if payload.requirement_id is not None:
        requirement = db.get(Requirement, payload.requirement_id)
        if requirement is None or requirement.project_id != project.id:
            raise HTTPException(status_code=404, detail="Requirement not found.")
    if payload.clarification_id is not None:
        question = db.get(ClarificationQuestion, payload.clarification_id)
        if question is None or question.project_id != project.id:
            raise HTTPException(status_code=404, detail="Clarification not found.")
    change = change_service.record_change(
        db,
        project_id=project.id,
        workspace_id=project.workspace_id,
        change_type=payload.change_type,
        entity_type=payload.entity_type,
        entity_id=payload.entity_id,
        requirement_id=payload.requirement_id,
        clarification_id=payload.clarification_id,
        field_name=payload.field_name,
        previous_value=payload.previous_value,
        new_value=payload.new_value,
        reason=payload.reason,
        source_request_id=payload.source_request_id,
        author_user_id=user.id,
    )
    db.commit()
    return change_service.serialize(db, change)


@router.get("/changes/{change_id}")
def get_change(change_id: uuid.UUID, db: DbSession, user: CurrentUser) -> dict[str, Any]:
    change = _get_change(db, change_id)
    require_project_permission(db, change.project_id, user, Permission.PROJECT_READ)
    return change_service.serialize(db, change)


@router.post("/changes/{change_id}/analyse")
def analyse_change(
    change_id: uuid.UUID, db: DbSession, user: CurrentUser
) -> dict[str, Any]:
    """Generate the structured impact report for one change."""
    change = _get_change(db, change_id)
    require_project_permission(db, change.project_id, user, Permission.PROJECT_UPDATE)
    try:
        change_service.analyse(db, change, actor_user_id=user.id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    db.commit()
    return change_service.serialize(db, change)


@router.post("/changes/{change_id}/review")
def review_change(
    change_id: uuid.UUID, db: DbSession, user: CurrentUser
) -> dict[str, Any]:
    change = _get_change(db, change_id)
    require_project_permission(db, change.project_id, user, Permission.PROJECT_UPDATE)
    impact = _get_impact(db, change)
    try:
        change_service.start_review(db, impact, actor_user_id=user.id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    db.commit()
    return change_service.serialize(db, change)


@router.post("/changes/{change_id}/decision")
def decide_change(
    change_id: uuid.UUID,
    payload: ChangeDecision,
    db: DbSession,
    user: CurrentUser,
) -> dict[str, Any]:
    """Accept, reject or request changes on the impact report."""
    change = _get_change(db, change_id)
    require_project_permission(db, change.project_id, user, Permission.PROJECT_UPDATE)
    impact = _get_impact(db, change)
    try:
        change_service.decide(
            db,
            impact,
            action=payload.action,
            reason=payload.reason,
            actor_user_id=user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    db.commit()
    return change_service.serialize(db, change)


@router.post("/changes/{change_id}/apply")
def apply_change_impact(
    change_id: uuid.UUID, db: DbSession, user: CurrentUser
) -> dict[str, Any]:
    """Apply accepted proposed updates to a brief draft (approved briefs are cloned)."""
    change = _get_change(db, change_id)
    require_project_permission(db, change.project_id, user, Permission.PROJECT_UPDATE)
    impact = _get_impact(db, change)
    try:
        result = change_service.apply_impact(db, impact, actor_user_id=user.id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    db.commit()
    return result
