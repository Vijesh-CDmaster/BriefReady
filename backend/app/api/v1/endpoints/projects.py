"""Project management endpoints with workspace-scoped authorisation."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.v1.deps import CurrentUser, DbSession, require_project_permission, require_workspace_permission
from app.models.client_request import ClientRequest
from app.models.enums import ModeSource, ProjectStatus, mode_for_type
from app.models.project import Project
from app.modules.audit.service import record_event
from app.modules.projects.detection import detect_project_type
from app.modules.workspaces.permissions import Permission
from app.schemas.project import (
    DetectTypeRequest,
    DetectTypeResponse,
    ProjectCreate,
    ProjectListResponse,
    ProjectResponse,
    ProjectUpdate,
)

router = APIRouter(tags=["projects"])

MAX_LIMIT = 100


def _source_counts(db: Session, project_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    if not project_ids:
        return {}
    rows = db.execute(
        select(ClientRequest.project_id, func.count())
        .where(ClientRequest.project_id.in_(project_ids), ClientRequest.deleted_at.is_(None))
        .group_by(ClientRequest.project_id)
    ).all()
    return {row[0]: int(row[1]) for row in rows}


def _to_response(project: Project, source_count: int = 0) -> ProjectResponse:
    payload = ProjectResponse.model_validate(project)
    payload.source_count = source_count
    return payload


@router.post(
    "/workspaces/{workspace_id}/projects",
    response_model=ProjectResponse,
    status_code=201,
    summary="Create a project",
)
def create_project(
    workspace_id: uuid.UUID,
    payload: ProjectCreate,
    db: DbSession,
    user: CurrentUser,
) -> ProjectResponse:
    """Create a project; its mode family is derived from the chosen type."""
    require_workspace_permission(db, workspace_id, user, Permission.PROJECT_CREATE)

    project = Project(
        workspace_id=workspace_id,
        name=payload.name.strip(),
        client_label=(payload.client_label or "").strip() or None,
        description=(payload.description or "").strip() or None,
        project_type=payload.project_type.value,
        project_mode=mode_for_type(payload.project_type).value,
        mode_source=ModeSource.USER_SELECTED.value,
        status=ProjectStatus.DRAFT.value,
        created_by_id=user.id,
    )
    db.add(project)
    db.flush()

    record_event(
        db,
        workspace_id=workspace_id,
        project_id=project.id,
        action="created",
        entity_type="project",
        entity_id=project.id,
        actor_user_id=user.id,
        new_value={
            "name": project.name,
            "project_type": project.project_type,
            "client_label": project.client_label,
        },
    )
    db.flush()
    return _to_response(project, 0)


@router.get(
    "/workspaces/{workspace_id}/projects",
    response_model=ProjectListResponse,
    summary="List projects in a workspace",
)
def list_projects(
    workspace_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    limit: int = Query(default=20, ge=1, le=MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
    include_archived: bool = Query(default=False),
) -> ProjectListResponse:
    """Return projects newest first with a stable id tiebreaker."""
    require_workspace_permission(db, workspace_id, user, Permission.PROJECT_READ)

    conditions = [Project.workspace_id == workspace_id]
    if not include_archived:
        conditions.append(Project.status != ProjectStatus.ARCHIVED.value)

    total = db.scalar(select(func.count()).select_from(Project).where(*conditions))
    rows = list(
        db.scalars(
            select(Project)
            .where(*conditions)
            .order_by(Project.updated_at.desc(), Project.id.desc())
            .limit(limit + 1)
            .offset(offset)
        ).all()
    )
    has_more = len(rows) > limit
    page = rows[:limit]
    counts = _source_counts(db, [project.id for project in page])

    return ProjectListResponse(
        items=[_to_response(project, counts.get(project.id, 0)) for project in page],
        total=int(total or 0),
        has_more=has_more,
    )


@router.post(
    "/workspaces/{workspace_id}/projects/detect-type",
    response_model=DetectTypeResponse,
    summary="Detect a project type from request text (rules only)",
)
def detect_type(
    workspace_id: uuid.UUID,
    payload: DetectTypeRequest,
    db: DbSession,
    user: CurrentUser,
) -> DetectTypeResponse:
    """Explain the deterministic type detection for the supplied text."""
    require_workspace_permission(db, workspace_id, user, Permission.PROJECT_CREATE)
    result = detect_project_type(payload.text)
    return DetectTypeResponse(
        project_type=result.project_type.value,
        project_mode=result.project_mode,
        confidence=result.confidence,
        matched_signals=list(result.matched_signals),
        runner_up=result.runner_up.value if result.runner_up else None,
        runner_up_score=result.runner_up_score,
    )


@router.get("/projects/{project_id}", response_model=ProjectResponse, summary="Project detail")
def get_project(project_id: uuid.UUID, db: DbSession, user: CurrentUser) -> ProjectResponse:
    """Return one project the user may read."""
    project = require_project_permission(db, project_id, user, Permission.PROJECT_READ)
    counts = _source_counts(db, [project.id])
    return _to_response(project, counts.get(project.id, 0))


@router.patch(
    "/projects/{project_id}",
    response_model=ProjectResponse,
    summary="Update project metadata or type",
)
def update_project(
    project_id: uuid.UUID,
    payload: ProjectUpdate,
    db: DbSession,
    user: CurrentUser,
) -> ProjectResponse:
    """Apply a partial update and audit the changed fields."""
    project = require_project_permission(db, project_id, user, Permission.PROJECT_UPDATE)

    old_value: dict[str, object] = {}
    new_value: dict[str, object] = {}

    if payload.name is not None and payload.name.strip() != project.name:
        old_value["name"] = project.name
        project.name = payload.name.strip()
        new_value["name"] = project.name
    if payload.client_label is not None:
        label = payload.client_label.strip() or None
        if label != project.client_label:
            old_value["client_label"] = project.client_label
            project.client_label = label
            new_value["client_label"] = project.client_label
    if payload.description is not None:
        description = payload.description.strip() or None
        if description != project.description:
            old_value["description"] = project.description
            project.description = description
            new_value["description"] = project.description
    if payload.project_type is not None:
        new_mode = mode_for_type(payload.project_type).value
        if payload.project_type.value != project.project_type:
            old_value["project_type"] = project.project_type
            project.project_type = payload.project_type.value
            project.project_mode = new_mode
            project.mode_source = ModeSource.USER_SELECTED.value
            new_value["project_type"] = project.project_type
            new_value["project_mode"] = project.project_mode

    if new_value:
        project.updated_at = datetime.now(timezone.utc)
        from app.modules.changes import service as change_service

        change_service.record_change(
            db,
            project_id=project.id,
            workspace_id=project.workspace_id,
            change_type="modification",
            entity_type="project",
            entity_id=project.id,
            field_name=",".join(sorted(new_value))[:60],
            previous_value={key: old_value.get(key) for key in new_value},
            new_value=dict(new_value),
            reason="Project details edited",
            author_user_id=user.id,
        )
        record_event(
            db,
            workspace_id=project.workspace_id,
            project_id=project.id,
            action="edited",
            entity_type="project",
            entity_id=project.id,
            actor_user_id=user.id,
            old_value=old_value,
            new_value=new_value,
        )
        db.flush()

    counts = _source_counts(db, [project.id])
    return _to_response(project, counts.get(project.id, 0))


@router.post(
    "/projects/{project_id}/archive",
    response_model=ProjectResponse,
    summary="Archive a project",
)
def archive_project(
    project_id: uuid.UUID, db: DbSession, user: CurrentUser
) -> ProjectResponse:
    """Archive rather than delete, so evidence and history survive."""
    project = require_project_permission(db, project_id, user, Permission.PROJECT_DELETE)
    if project.status != ProjectStatus.ARCHIVED.value:
        previous = project.status
        project.status = ProjectStatus.ARCHIVED.value
        project.updated_at = datetime.now(timezone.utc)
        record_event(
            db,
            workspace_id=project.workspace_id,
            project_id=project.id,
            action="archived",
            entity_type="project",
            entity_id=project.id,
            actor_user_id=user.id,
            old_value={"status": previous},
            new_value={"status": project.status},
        )
        db.flush()
    counts = _source_counts(db, [project.id])
    return _to_response(project, counts.get(project.id, 0))
