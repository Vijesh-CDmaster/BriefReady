"""C9 project risk endpoints: detection, lifecycle and dashboard summary."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select

from app.api.v1.deps import CurrentUser, DbSession, require_project_permission
from app.models import RiskRecord
from app.modules.risks import service as risk_service
from app.modules.workspaces.permissions import Permission
from app.schemas.risks import (
    RiskDecision,
    RiskMitigation,
    RiskOwner,
    RiskReview,
)

router = APIRouter(tags=["risks"])


def _get_risk(db: DbSession, risk_id: uuid.UUID) -> RiskRecord:
    risk = db.get(RiskRecord, risk_id)
    if risk is None:
        raise HTTPException(status_code=404, detail="Risk not found.")
    return risk


@router.get("/projects/{project_id}/risks")
def list_risks(
    project_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    category: str | None = Query(default=None),
    status: str | None = Query(default=None),
    severity: str | None = Query(default=None),
) -> dict[str, Any]:
    """Risk register for one project, most severe first."""
    require_project_permission(db, project_id, user, Permission.PROJECT_READ)
    stmt = select(RiskRecord).where(RiskRecord.project_id == project_id)
    if category:
        stmt = stmt.where(RiskRecord.category == category)
    if status:
        stmt = stmt.where(RiskRecord.status == status)
    if severity:
        stmt = stmt.where(RiskRecord.severity == severity)
    rows = list(db.scalars(stmt).all())
    ordering = {"critical": 0, "high": 1, "medium": 2, "low": 3, "unknown": 4}
    rows.sort(key=lambda risk: (ordering.get(risk.severity, 5), -(risk.score or 0)))
    return {
        "items": [risk_service.serialize(db, row, with_intelligence=False) for row in rows],
        "total": len(rows),
        "summary": risk_service.summary(db, project_id),
    }


@router.get("/projects/{project_id}/risks/summary")
def risk_summary(
    project_id: uuid.UUID, db: DbSession, user: CurrentUser
) -> dict[str, Any]:
    require_project_permission(db, project_id, user, Permission.PROJECT_READ)
    return risk_service.summary(db, project_id)


@router.post("/projects/{project_id}/risks/detect")
def detect_risks(
    project_id: uuid.UUID, db: DbSession, user: CurrentUser
) -> dict[str, Any]:
    """Run deterministic detection; idempotent per risk source."""
    project = require_project_permission(db, project_id, user, Permission.PROJECT_UPDATE)
    result = risk_service.detect(db, project, actor_user_id=user.id)
    db.commit()
    result["summary"] = risk_service.summary(db, project_id)
    return result


@router.get("/risks/{risk_id}")
def get_risk(risk_id: uuid.UUID, db: DbSession, user: CurrentUser) -> dict[str, Any]:
    risk = _get_risk(db, risk_id)
    require_project_permission(db, risk.project_id, user, Permission.PROJECT_READ)
    return risk_service.serialize(db, risk)


@router.post("/risks/{risk_id}/assess")
def assess_risk(risk_id: uuid.UUID, db: DbSession, user: CurrentUser) -> dict[str, Any]:
    risk = _get_risk(db, risk_id)
    require_project_permission(db, risk.project_id, user, Permission.PROJECT_UPDATE)
    risk_service.assess(db, risk, actor_user_id=user.id)
    db.commit()
    return risk_service.serialize(db, risk)


@router.post("/risks/{risk_id}/review")
def review_risk(
    risk_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    payload: RiskReview | None = None,
) -> dict[str, Any]:
    risk = _get_risk(db, risk_id)
    require_project_permission(db, risk.project_id, user, Permission.PROJECT_UPDATE)
    try:
        risk_service.start_review(
            db, risk, actor_user_id=user.id, note=payload.note if payload else None
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    db.commit()
    return risk_service.serialize(db, risk)


@router.post("/risks/{risk_id}/mitigation")
def plan_risk_mitigation(
    risk_id: uuid.UUID,
    payload: RiskMitigation,
    db: DbSession,
    user: CurrentUser,
) -> dict[str, Any]:
    risk = _get_risk(db, risk_id)
    require_project_permission(db, risk.project_id, user, Permission.PROJECT_UPDATE)
    try:
        risk_service.plan_mitigation(
            db,
            risk,
            plan=payload.plan,
            links=payload.links,
            actor_user_id=user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    db.commit()
    return risk_service.serialize(db, risk)


@router.post("/risks/{risk_id}/monitor")
def monitor_risk(risk_id: uuid.UUID, db: DbSession, user: CurrentUser) -> dict[str, Any]:
    risk = _get_risk(db, risk_id)
    require_project_permission(db, risk.project_id, user, Permission.PROJECT_UPDATE)
    try:
        risk_service.start_monitoring(db, risk, actor_user_id=user.id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    db.commit()
    return risk_service.serialize(db, risk)


@router.post("/risks/{risk_id}/resolve")
def resolve_risk(
    risk_id: uuid.UUID,
    payload: RiskDecision,
    db: DbSession,
    user: CurrentUser,
) -> dict[str, Any]:
    risk = _get_risk(db, risk_id)
    require_project_permission(db, risk.project_id, user, Permission.PROJECT_UPDATE)
    try:
        risk_service.resolve(
            db, risk, reason=payload.reason, actor_user_id=user.id
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    db.commit()
    return risk_service.serialize(db, risk)


@router.post("/risks/{risk_id}/accept")
def accept_risk(
    risk_id: uuid.UUID,
    payload: RiskDecision,
    db: DbSession,
    user: CurrentUser,
) -> dict[str, Any]:
    """Deliberate risk acceptance; requires a rationale and never happens automatically."""
    risk = _get_risk(db, risk_id)
    require_project_permission(db, risk.project_id, user, Permission.PROJECT_UPDATE)
    try:
        risk_service.accept(db, risk, reason=payload.reason, actor_user_id=user.id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    db.commit()
    return risk_service.serialize(db, risk)


@router.post("/risks/{risk_id}/reopen")
def reopen_risk(
    risk_id: uuid.UUID,
    payload: RiskDecision,
    db: DbSession,
    user: CurrentUser,
) -> dict[str, Any]:
    risk = _get_risk(db, risk_id)
    require_project_permission(db, risk.project_id, user, Permission.PROJECT_UPDATE)
    try:
        risk_service.reopen(db, risk, reason=payload.reason, actor_user_id=user.id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    db.commit()
    return risk_service.serialize(db, risk)


@router.patch("/risks/{risk_id}/owner")
def assign_risk_owner(
    risk_id: uuid.UUID,
    payload: RiskOwner,
    db: DbSession,
    user: CurrentUser,
) -> dict[str, Any]:
    risk = _get_risk(db, risk_id)
    require_project_permission(db, risk.project_id, user, Permission.PROJECT_UPDATE)
    try:
        risk_service.assign_owner(
            db,
            risk,
            owner_user_id=payload.owner_user_id,
            actor_user_id=user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    db.commit()
    return risk_service.serialize(db, risk)
