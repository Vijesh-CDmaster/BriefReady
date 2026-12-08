"""C10 project monitoring endpoints."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.api.v1.deps import CurrentUser, DbSession, require_project_permission
from app.models import MonitoringAlert, Project
from app.modules.monitoring import service as monitoring_service
from app.modules.workspaces.permissions import Permission
from app.schemas.monitoring import MonitoringAlertDecision, MonitoringEvaluateRequest

router = APIRouter(tags=["monitoring"])


def _get_alert(db: DbSession, alert_id: uuid.UUID) -> MonitoringAlert:
    alert = db.get(MonitoringAlert, alert_id)
    if alert is None:
        raise HTTPException(status_code=404, detail="Monitoring alert not found.")
    return alert


@router.get("/projects/{project_id}/monitoring")
def get_monitoring(
    project_id: uuid.UUID, db: DbSession, user: CurrentUser
) -> dict[str, Any]:
    require_project_permission(db, project_id, user, Permission.PROJECT_READ)
    return monitoring_service.get_overview(db, project_id)


@router.post("/projects/{project_id}/monitoring/evaluate")
def evaluate_monitoring(
    project_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    payload: MonitoringEvaluateRequest | None = None,
) -> dict[str, Any]:
    project = require_project_permission(db, project_id, user, Permission.PROJECT_UPDATE)
    trigger = payload.trigger if payload else "manual"
    snapshot = monitoring_service.evaluate(
        db, project, actor_user_id=user.id, trigger=trigger, force=True
    )
    db.commit()
    overview = monitoring_service.get_overview(db, project_id)
    overview["snapshot"] = monitoring_service.serialize_snapshot(db, snapshot)
    return overview


@router.get("/projects/{project_id}/monitoring/history")
def monitoring_history(
    project_id: uuid.UUID, db: DbSession, user: CurrentUser
) -> dict[str, Any]:
    require_project_permission(db, project_id, user, Permission.PROJECT_READ)
    return {"items": monitoring_service.history(db, project_id)}


@router.get("/projects/{project_id}/monitoring/alerts")
def monitoring_alerts(
    project_id: uuid.UUID, db: DbSession, user: CurrentUser
) -> dict[str, Any]:
    require_project_permission(db, project_id, user, Permission.PROJECT_READ)
    alerts = list(
        db.scalars(
            select(MonitoringAlert)
            .where(MonitoringAlert.project_id == project_id)
            .order_by(MonitoringAlert.created_at.desc())
        ).all()
    )
    return {"items": [monitoring_service.serialize_alert(db, item) for item in alerts]}


@router.post("/monitoring/alerts/{alert_id}/acknowledge")
def acknowledge_monitoring_alert(
    alert_id: uuid.UUID, db: DbSession, user: CurrentUser
) -> dict[str, Any]:
    alert = _get_alert(db, alert_id)
    require_project_permission(db, alert.project_id, user, Permission.PROJECT_UPDATE)
    try:
        monitoring_service.acknowledge_alert(db, alert, actor_user_id=user.id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    db.commit()
    return monitoring_service.serialize_alert(db, alert)


@router.post("/monitoring/alerts/{alert_id}/resolve")
def resolve_monitoring_alert(
    alert_id: uuid.UUID,
    payload: MonitoringAlertDecision,
    db: DbSession,
    user: CurrentUser,
) -> dict[str, Any]:
    alert = _get_alert(db, alert_id)
    require_project_permission(db, alert.project_id, user, Permission.PROJECT_UPDATE)
    try:
        monitoring_service.resolve_alert(
            db, alert, actor_user_id=user.id, reason=payload.reason
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    db.commit()
    return monitoring_service.serialize_alert(db, alert)


@router.post("/monitoring/alerts/{alert_id}/reopen")
def reopen_monitoring_alert(
    alert_id: uuid.UUID,
    payload: MonitoringAlertDecision,
    db: DbSession,
    user: CurrentUser,
) -> dict[str, Any]:
    alert = _get_alert(db, alert_id)
    require_project_permission(db, alert.project_id, user, Permission.PROJECT_UPDATE)
    try:
        monitoring_service.reopen_alert(
            db, alert, actor_user_id=user.id, reason=payload.reason
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    db.commit()
    return monitoring_service.serialize_alert(db, alert)
