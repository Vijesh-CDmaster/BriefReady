"""Requirement dependency endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.deps import CurrentUser, DbSession, require_project_permission
from app.models import ClientRequest, Project, Requirement, User
from app.models.dependency import RequirementDependency
from app.modules.dependencies import service as dep_service
from app.modules.workspaces.permissions import Permission
from app.schemas.dependencies import (
    DependencyActionRequest,
    DependencyCreate,
    DependencyGraph,
    DependencyList,
    DependencyResponse,
    DependencyUpdate,
)

router = APIRouter(tags=["dependencies"])


def _get_dep_or_404(db: Session, dep_id: uuid.UUID) -> RequirementDependency:
    dep = db.get(RequirementDependency, dep_id)
    if dep is None:
        raise HTTPException(status_code=404, detail="Dependency not found.")
    return dep


def _project(db: Session, project_id: uuid.UUID) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    return project


@router.post("/projects/{project_id}/dependencies", response_model=DependencyResponse, status_code=201)
def create_dependency(
    project_id: uuid.UUID,
    payload: DependencyCreate,
    db: DbSession,
    user: CurrentUser,
) -> RequirementDependency:
    project = require_project_permission(db, project_id, user, Permission.PROJECT_UPDATE)
    try:
        dep = dep_service.create_dependency(
            db,
            project=project,
            source_requirement_id=payload.source_requirement_id,
            target_requirement_id=payload.target_requirement_id,
            dependency_type=payload.dependency_type,
            explanation=payload.explanation,
            is_system_suggested=False,
            source_request_id=payload.source_request_id,
            created_by_id=user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    db.commit()
    db.refresh(dep)
    dep_service_record = None
    from app.modules.audit.service import record_event

    record_event(
        db,
        workspace_id=project.workspace_id,
        action="dependency_created",
        entity_type=dep_service.ENTITY,
        entity_id=dep.id,
        actor_user_id=user.id,
        project_id=project.id,
        new_value={"type": dep.dependency_type, "status": dep.status},
    )
    from app.modules.changes import service as change_service

    change_service.record_change(
        db,
        project_id=project.id,
        workspace_id=project.workspace_id,
        change_type="addition",
        entity_type="dependency",
        entity_id=dep.id,
        new_value={
            "source": str(dep.source_requirement_id),
            "target": str(dep.target_requirement_id),
            "dependency_type": dep.dependency_type,
            "status": dep.status,
        },
        reason="Dependency created",
        source_request_id=dep.source_request_id,
        author_user_id=user.id,
    )
    db.commit()
    return dep


@router.get("/projects/{project_id}/dependencies", response_model=DependencyList)
def list_dependencies(
    project_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    dep_status: str | None = Query(default=None, alias="status"),
    dependency_type: str | None = Query(default=None, alias="type"),
    requirement_id: uuid.UUID | None = Query(default=None),
) -> DependencyList:
    require_project_permission(db, project_id, user, Permission.PROJECT_READ)
    items = dep_service.list_dependencies(
        db,
        project_id,
        status=dep_status,
        dependency_type=dependency_type,
        requirement_id=requirement_id,
    )
    counts: dict[str, int] = {}
    for d in items:
        counts[d.status] = counts.get(d.status, 0) + 1
    return DependencyList(items=items, total=len(items), counts=counts)


@router.get("/dependencies/{dependency_id}", response_model=DependencyResponse)
def get_dependency(dependency_id: uuid.UUID, db: DbSession, user: CurrentUser) -> RequirementDependency:
    dep = _get_dep_or_404(db, dependency_id)
    require_project_permission(db, dep.project_id, user, Permission.PROJECT_READ)
    return dep


@router.patch("/dependencies/{dependency_id}", response_model=DependencyResponse)
def update_dependency(
    dependency_id: uuid.UUID,
    payload: DependencyUpdate,
    db: DbSession,
    user: CurrentUser,
) -> RequirementDependency:
    dep = _get_dep_or_404(db, dependency_id)
    project = _project(db, dep.project_id)
    require_project_permission(db, dep.project_id, user, Permission.PROJECT_UPDATE)
    before = {
        "dependency_type": dep.dependency_type,
        "status": dep.status,
        "explanation": dep.explanation,
    }
    try:
        dep_service.update_dependency(
            db,
            dep,
            dependency_type=payload.dependency_type,
            explanation=payload.explanation,
            status=payload.status,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    from app.modules.changes import service as change_service

    after = {
        "dependency_type": dep.dependency_type,
        "status": dep.status,
        "explanation": dep.explanation,
    }
    changed = {key: value for key, value in after.items() if before.get(key) != value}
    if changed:
        change_service.record_change(
            db,
            project_id=project.id,
            workspace_id=project.workspace_id,
            change_type="modification",
            entity_type="dependency",
            entity_id=dep.id,
            field_name=",".join(sorted(changed))[:60],
            previous_value={key: before[key] for key in changed},
            new_value=changed,
            reason="Dependency updated",
            source_request_id=dep.source_request_id,
            author_user_id=user.id,
        )
    from app.modules.audit.service import record_event

    record_event(
        db,
        workspace_id=project.workspace_id,
        action="dependency_updated",
        entity_type=dep_service.ENTITY,
        entity_id=dep.id,
        actor_user_id=user.id,
        project_id=project.id,
        new_value={"type": dep.dependency_type, "status": dep.status},
    )
    db.commit()
    db.refresh(dep)
    return dep


@router.post("/dependencies/{dependency_id}/approve", response_model=DependencyResponse)
def approve_dependency(dependency_id: uuid.UUID, db: DbSession, user: CurrentUser) -> RequirementDependency:
    dep = _get_dep_or_404(db, dependency_id)
    project = _project(db, dep.project_id)
    require_project_permission(db, dep.project_id, user, Permission.PROJECT_UPDATE)
    try:
        dep_service.approve_dependency(db, dep)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    from app.modules.audit.service import record_event

    record_event(
        db,
        workspace_id=project.workspace_id,
        action="dependency_approved",
        entity_type=dep_service.ENTITY,
        entity_id=dep.id,
        actor_user_id=user.id,
        project_id=project.id,
        new_value={"status": dep.status},
    )
    db.commit()
    db.refresh(dep)
    return dep


@router.post("/dependencies/{dependency_id}/reject", response_model=DependencyResponse)
def reject_dependency(
    dependency_id: uuid.UUID,
    payload: DependencyActionRequest,
    db: DbSession,
    user: CurrentUser,
) -> RequirementDependency:
    dep = _get_dep_or_404(db, dependency_id)
    project = _project(db, dep.project_id)
    require_project_permission(db, dep.project_id, user, Permission.PROJECT_UPDATE)
    try:
        dep_service.reject_dependency(db, dep)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    from app.modules.audit.service import record_event

    record_event(
        db,
        workspace_id=project.workspace_id,
        action="dependency_rejected",
        entity_type=dep_service.ENTITY,
        entity_id=dep.id,
        actor_user_id=user.id,
        project_id=project.id,
        reason=(payload.reason or "").strip() or None,
        new_value={"status": dep.status},
    )
    db.commit()
    db.refresh(dep)
    return dep


@router.post("/dependencies/{dependency_id}/complete", response_model=DependencyResponse)
def complete_dependency(dependency_id: uuid.UUID, db: DbSession, user: CurrentUser) -> RequirementDependency:
    dep = _get_dep_or_404(db, dependency_id)
    project = _project(db, dep.project_id)
    require_project_permission(db, dep.project_id, user, Permission.PROJECT_UPDATE)
    try:
        dep_service.complete_dependency(db, dep)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    from app.modules.audit.service import record_event

    record_event(
        db,
        workspace_id=project.workspace_id,
        action="dependency_completed",
        entity_type=dep_service.ENTITY,
        entity_id=dep.id,
        actor_user_id=user.id,
        project_id=project.id,
        new_value={"status": dep.status},
    )
    db.commit()
    db.refresh(dep)
    return dep


@router.delete("/dependencies/{dependency_id}", status_code=204)
def delete_dependency(dependency_id: uuid.UUID, db: DbSession, user: CurrentUser) -> None:
    dep = _get_dep_or_404(db, dependency_id)
    project = _project(db, dep.project_id)
    require_project_permission(db, dep.project_id, user, Permission.PROJECT_UPDATE)
    from app.modules.audit.service import record_event

    record_event(
        db,
        workspace_id=project.workspace_id,
        action="dependency_deleted",
        entity_type=dep_service.ENTITY,
        entity_id=dep.id,
        actor_user_id=user.id,
        project_id=project.id,
        old_value={"type": dep.dependency_type, "status": dep.status},
    )
    from app.modules.changes import service as change_service

    change_service.record_change(
        db,
        project_id=project.id,
        workspace_id=project.workspace_id,
        change_type="removal",
        entity_type="dependency",
        entity_id=dep.id,
        previous_value={
            "source": str(dep.source_requirement_id),
            "target": str(dep.target_requirement_id),
            "dependency_type": dep.dependency_type,
            "status": dep.status,
        },
        new_value={"deleted": True},
        reason="Dependency deleted",
        source_request_id=dep.source_request_id,
        author_user_id=user.id,
    )
    dep_service.delete_dependency(db, dep)
    db.commit()


@router.get("/projects/{project_id}/dependencies/graph", response_model=DependencyGraph)
def get_graph(project_id: uuid.UUID, db: DbSession, user: CurrentUser) -> dict:
    require_project_permission(db, project_id, user, Permission.PROJECT_READ)
    return dep_service.graph(db, project_id)


@router.get("/projects/{project_id}/dependencies/cycles")
def get_cycles(project_id: uuid.UUID, db: DbSession, user: CurrentUser) -> dict:
    require_project_permission(db, project_id, user, Permission.PROJECT_READ)
    cycles = dep_service._find_cycles(db, project_id)
    return {"cycles": cycles, "count": len(cycles)}


@router.get("/projects/{project_id}/dependencies/blocked")
def get_blocked(project_id: uuid.UUID, db: DbSession, user: CurrentUser) -> dict:
    require_project_permission(db, project_id, user, Permission.PROJECT_READ)
    return {"blocked_requirements": dep_service.blocked_requirements(db, project_id)}


@router.get("/projects/{project_id}/dependencies/upstream/{requirement_id}")
def get_upstream(project_id: uuid.UUID, requirement_id: uuid.UUID, db: DbSession, user: CurrentUser) -> dict:
    require_project_permission(db, project_id, user, Permission.PROJECT_READ)
    return {"requirement_id": str(requirement_id), "upstream": dep_service.upstream(db, project_id, requirement_id)}


@router.get("/projects/{project_id}/dependencies/downstream/{requirement_id}")
def get_downstream(project_id: uuid.UUID, requirement_id: uuid.UUID, db: DbSession, user: CurrentUser) -> dict:
    require_project_permission(db, project_id, user, Permission.PROJECT_READ)
    return {"requirement_id": str(requirement_id), "downstream": dep_service.downstream(db, project_id, requirement_id)}


@router.post("/projects/{project_id}/dependencies/detect")
def detect_dependencies(project_id: uuid.UUID, db: DbSession, user: CurrentUser) -> dict:
    project = require_project_permission(db, project_id, user, Permission.PROJECT_UPDATE)
    reqs = dep_service._requirements_in_project(db, project_id)
    statements = [r.statement for r in reqs]
    id_map = {r.statement: r.id for r in reqs}
    created = dep_service.detect_and_store_suggestions(
        db,
        project=project,
        statements=statements,
        requirement_ids_by_statement=id_map,
        created_by_id=user.id,
    )
    from app.modules.audit.service import record_event

    for dep in created:
        record_event(
            db,
            workspace_id=project.workspace_id,
            action="dependency_suggested",
            entity_type=dep_service.ENTITY,
            entity_id=dep.id,
            actor_user_id=user.id,
            project_id=project.id,
            new_value={"type": dep.dependency_type, "status": dep.status},
        )
    db.commit()
    return {"created": len(created), "ids": [str(d.id) for d in created]}