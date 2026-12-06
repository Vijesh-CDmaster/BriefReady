"""Dependency management service: CRUD, graph, cycles, blocking, suggestions."""

from __future__ import annotations

import uuid
from collections import deque

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ClientRequest, Project, Requirement, User
from app.models.audit_event import AuditEvent
from app.models.dependency import (
    BLOCKING_DEPENDENCY_TYPES,
    DEPENDENCY_STATUSES,
    DEPENDENCY_TYPES,
    RequirementDependency,
)
from app.modules.audit.service import record_event
from app.modules.dependencies.detection import suggest_dependencies

ENTITY = "requirement_dependency"

VALID_TRANSITIONS: dict[str, set[str]] = {
    "suggested": {"active", "rejected"},
    "active": {"completed", "rejected"},
    "completed": set(),
    "rejected": set(),
}


def _requirements_in_project(db: Session, project_id: uuid.UUID) -> list[Requirement]:
    return list(db.scalars(select(Requirement).where(Requirement.project_id == project_id)).all())


def _get_dep(db: Session, dep_id: uuid.UUID) -> RequirementDependency | None:
    return db.get(RequirementDependency, dep_id)


def _cycle_introduced(
    db: Session, project_id: uuid.UUID, source_id: uuid.UUID, target_id: uuid.UUID
) -> bool:
    """True if adding source->target (blocking-type) creates a cycle."""
    # Build adjacency of active blocking edges, then check if target can reach source.
    deps = db.scalars(
        select(RequirementDependency).where(
            RequirementDependency.project_id == project_id,
            RequirementDependency.status.in_(("active", "suggested")),
        )
    ).all()
    adj: dict[uuid.UUID, list[uuid.UUID]] = {}
    for d in deps:
        if d.dependency_type not in BLOCKING_DEPENDENCY_TYPES:
            continue
        adj.setdefault(d.source_requirement_id, []).append(d.target_requirement_id)
    # Add candidate edge.
    adj.setdefault(source_id, []).append(target_id)
    # DFS from target to see if source reachable.
    visited: set[uuid.UUID] = set()
    stack = [target_id]
    while stack:
        node = stack.pop()
        if node == source_id:
            return True
        if node in visited:
            continue
        visited.add(node)
        for nxt in adj.get(node, []):
            if nxt not in visited:
                stack.append(nxt)
    return False


def _find_cycles(db: Session, project_id: uuid.UUID) -> list[list[uuid.UUID]]:
    deps = db.scalars(
        select(RequirementDependency).where(
            RequirementDependency.project_id == project_id,
            RequirementDependency.status.in_(("active", "suggested")),
        )
    ).all()
    adj: dict[uuid.UUID, list[uuid.UUID]] = {}
    for d in deps:
        if d.dependency_type not in BLOCKING_DEPENDENCY_TYPES:
            continue
        adj.setdefault(d.source_requirement_id, []).append(d.target_requirement_id)
    # Johnson-style simple cycle enumeration (limited to small graphs).
    cycles: list[list[uuid.UUID]] = []
    seen_cycles: set[tuple[uuid.UUID, ...]] = set()

    def dfs(start: uuid.UUID, node: uuid.UUID, path: list[uuid.UUID], visited: set[uuid.UUID]) -> None:
        for nxt in adj.get(node, []):
            if nxt == start and len(path) >= 2:
                cyc = tuple(path)
                key = tuple(sorted(cyc))
                if key not in seen_cycles:
                    seen_cycles.add(key)
                    cycles.append(list(cyc))
            elif nxt not in visited and nxt >= start if False else True:
                if nxt not in path:
                    path.append(nxt)
                    visited.add(nxt)
                    dfs(start, nxt, path, visited)
                    path.pop()
                    visited.discard(nxt)

    nodes = list(adj.keys())
    for start in nodes:
        dfs(start, start, [start], {start})
    # Filter to cycles that actually start/end correctly: keep as found.
    # Remove duplicates by sorted key already handled.
    # Limit cycle length sanity.
    return cycles


def create_dependency(
    db: Session,
    *,
    project: Project,
    source_requirement_id: uuid.UUID,
    target_requirement_id: uuid.UUID,
    dependency_type: str,
    explanation: str,
    is_system_suggested: bool,
    source_request_id: uuid.UUID | None,
    created_by_id: uuid.UUID | None,
    force_cycle_justification: str | None = None,
) -> RequirementDependency:
    reqs = {r.id: r for r in _requirements_in_project(db, project.id)}
    if source_requirement_id not in reqs or target_requirement_id not in reqs:
        raise ValueError("Both requirements must belong to the same project.")
    if source_requirement_id == target_requirement_id:
        raise ValueError("A requirement cannot depend on itself.")
    if reqs[source_requirement_id].workspace_id != project.workspace_id or reqs[target_requirement_id].workspace_id != project.workspace_id:
        raise ValueError("Requirements must belong to the same workspace.")

    # Duplicate check.
    existing = db.scalar(
        select(RequirementDependency).where(
            RequirementDependency.source_requirement_id == source_requirement_id,
            RequirementDependency.target_requirement_id == target_requirement_id,
            RequirementDependency.dependency_type == dependency_type,
        )
    )
    if existing is not None:
        raise ValueError("This dependency already exists.")

    blocking = dependency_type in BLOCKING_DEPENDENCY_TYPES
    if blocking and _cycle_introduced(db, project.id, source_requirement_id, target_requirement_id):
        if not (force_cycle_justification and len(force_cycle_justification.strip()) >= 10):
            raise ValueError("This dependency would introduce a circular dependency.")
        explanation = f"{explanation}\n\nCycle justification: {force_cycle_justification.strip()}"

    status = "suggested" if is_system_suggested else "active"

    dep = RequirementDependency(
        workspace_id=project.workspace_id,
        project_id=project.id,
        source_requirement_id=source_requirement_id,
        target_requirement_id=target_requirement_id,
        dependency_type=dependency_type,
        status=status,
        explanation=explanation,
        is_system_suggested=is_system_suggested,
        source_request_id=source_request_id,
        created_by_id=created_by_id,
    )
    db.add(dep)
    db.flush()
    return dep


def list_dependencies(
    db: Session,
    project_id: uuid.UUID,
    *,
    status: str | None = None,
    dependency_type: str | None = None,
    requirement_id: uuid.UUID | None = None,
) -> list[RequirementDependency]:
    stmt = select(RequirementDependency).where(RequirementDependency.project_id == project_id)
    if status:
        stmt = stmt.where(RequirementDependency.status == status)
    if dependency_type:
        stmt = stmt.where(RequirementDependency.dependency_type == dependency_type)
    if requirement_id:
        from sqlalchemy import or_

        stmt = stmt.where(
            or_(
                RequirementDependency.source_requirement_id == requirement_id,
                RequirementDependency.target_requirement_id == requirement_id,
            )
        )
    stmt = stmt.order_by(RequirementDependency.created_at.desc())
    return list(db.scalars(stmt).all())


def update_dependency(
    db: Session,
    dep: RequirementDependency,
    *,
    dependency_type: str | None = None,
    explanation: str | None = None,
    status: str | None = None,
) -> RequirementDependency:
    if dependency_type is not None:
        dep.dependency_type = dependency_type
    if explanation is not None:
        dep.explanation = explanation
    if status is not None:
        if status not in DEPENDENCY_STATUSES:
            raise ValueError("Invalid status.")
        if status not in VALID_TRANSITIONS.get(dep.status, set()) and status != dep.status:
            raise ValueError(f"Invalid transition: {dep.status} -> {status}")
        dep.status = status
    db.flush()
    return dep


def approve_dependency(db: Session, dep: RequirementDependency) -> RequirementDependency:
    if dep.status != "suggested":
        raise ValueError("Only suggested dependencies can be approved.")
    # Cycle check on activation.
    if dep.dependency_type in BLOCKING_DEPENDENCY_TYPES and _cycle_introduced(
        db, dep.project_id, dep.source_requirement_id, dep.target_requirement_id
    ):
        raise ValueError("Approving this dependency would introduce a circular dependency.")
    dep.status = "active"
    db.flush()
    return dep


def reject_dependency(db: Session, dep: RequirementDependency) -> RequirementDependency:
    if dep.status in ("completed", "rejected"):
        raise ValueError("Dependency is already terminal.")
    dep.status = "rejected"
    db.flush()
    return dep


def complete_dependency(db: Session, dep: RequirementDependency) -> RequirementDependency:
    if dep.status != "active":
        raise ValueError("Only active dependencies can be completed.")
    dep.status = "completed"
    db.flush()
    return dep


def delete_dependency(db: Session, dep: RequirementDependency) -> None:
    db.delete(dep)
    db.flush()


def detect_and_store_suggestions(
    db: Session,
    *,
    project: Project,
    statements: list[str],
    requirement_ids_by_statement: dict[str, uuid.UUID],
    created_by_id: uuid.UUID | None = None,
) -> list[RequirementDependency]:
    from app.modules.dependencies.detection import suggest_dependencies

    suggestions = suggest_dependencies(statements)
    created: list[RequirementDependency] = []
    for s in suggestions:
        src_id = requirement_ids_by_statement.get(s.source_statement)
        tgt_id = requirement_ids_by_statement.get(s.target_statement)
        if src_id is None or tgt_id is None or src_id == tgt_id:
            continue
        # Skip duplicates.
        existing = db.scalar(
            select(RequirementDependency).where(
                RequirementDependency.source_requirement_id == src_id,
                RequirementDependency.target_requirement_id == tgt_id,
                RequirementDependency.dependency_type == s.dependency_type,
            )
        )
        if existing is not None:
            continue
        dep = create_dependency(
            db,
            project=project,
            source_requirement_id=src_id,
            target_requirement_id=tgt_id,
            dependency_type=s.dependency_type,
            explanation=s.explanation,
            is_system_suggested=True,
            source_request_id=None,
            created_by_id=created_by_id,
        )
        created.append(dep)
    return created


def blocked_requirements(db: Session, project_id: uuid.UUID) -> list[uuid.UUID]:
    deps = db.scalars(
        select(RequirementDependency).where(
            RequirementDependency.project_id == project_id,
            RequirementDependency.status == "active",
        )
    ).all()
    blocked: set[uuid.UUID] = set()
    for d in deps:
        if d.dependency_type in BLOCKING_DEPENDENCY_TYPES:
            blocked.add(d.target_requirement_id)
    # Remove those whose dependency is completed (already filtered by status).
    return sorted(blocked, key=lambda x: str(x))


def upstream(db: Session, project_id: uuid.UUID, requirement_id: uuid.UUID) -> list[uuid.UUID]:
    deps = db.scalars(
        select(RequirementDependency).where(
            RequirementDependency.project_id == project_id,
            RequirementDependency.status.in_(("active", "suggested")),
        )
    ).all()
    # upstream = prerequisites of requirement_id = sources targeting it
    adj: dict[uuid.UUID, list[uuid.UUID]] = {}
    for d in deps:
        if d.dependency_type not in BLOCKING_DEPENDENCY_TYPES:
            continue
        adj.setdefault(d.target_requirement_id, []).append(d.source_requirement_id)
    out: list[uuid.UUID] = []
    visited: set[uuid.UUID] = set()
    q = deque([requirement_id])
    visited.add(requirement_id)
    while q:
        node = q.popleft()
        for nxt in adj.get(node, []):
            if nxt not in visited:
                visited.add(nxt)
                out.append(nxt)
                q.append(nxt)
    return out


def downstream(db: Session, project_id: uuid.UUID, requirement_id: uuid.UUID) -> list[uuid.UUID]:
    deps = db.scalars(
        select(RequirementDependency).where(
            RequirementDependency.project_id == project_id,
            RequirementDependency.status.in_(("active", "suggested")),
        )
    ).all()
    adj: dict[uuid.UUID, list[uuid.UUID]] = {}
    for d in deps:
        if d.dependency_type not in BLOCKING_DEPENDENCY_TYPES:
            continue
        adj.setdefault(d.source_requirement_id, []).append(d.target_requirement_id)
    out: list[uuid.UUID] = []
    visited: set[uuid.UUID] = set()
    q = deque([requirement_id])
    visited.add(requirement_id)
    while q:
        node = q.popleft()
        for nxt in adj.get(node, []):
            if nxt not in visited:
                visited.add(nxt)
                out.append(nxt)
                q.append(nxt)
    return out


def graph(db: Session, project_id: uuid.UUID) -> dict:
    deps = db.scalars(
        select(RequirementDependency).where(RequirementDependency.project_id == project_id)
    ).all()
    nodes = sorted({d.source_requirement_id for d in deps} | {d.target_requirement_id for d in deps}, key=lambda x: str(x))
    edges = [
        {
            "id": str(d.id),
            "source": str(d.source_requirement_id),
            "target": str(d.target_requirement_id),
            "type": d.dependency_type,
            "status": d.status,
        }
        for d in deps
    ]
    cycles = _find_cycles(db, project_id)
    blocked = blocked_requirements(db, project_id)
    counts = {
        "total": len(deps),
        "active": sum(1 for d in deps if d.status == "active"),
        "suggested": sum(1 for d in deps if d.status == "suggested"),
        "completed": sum(1 for d in deps if d.status == "completed"),
        "rejected": sum(1 for d in deps if d.status == "rejected"),
    }
    incomplete_prereqs = sum(1 for d in deps if d.status in ("active", "suggested") and d.dependency_type in BLOCKING_DEPENDENCY_TYPES)
    return {
        "nodes": nodes,
        "edges": edges,
        "total": counts["total"],
        "active": counts["active"],
        "suggested": counts["suggested"],
        "completed": counts["completed"],
        "rejected": counts["rejected"],
        "blocked_requirements": blocked,
        "circular_dependency_count": len(cycles),
        "incomplete_prerequisites": incomplete_prereqs,
    }


__all__ = [
    "ENTITY",
    "VALID_TRANSITIONS",
    "approve_dependency",
    "blocked_requirements",
    "complete_dependency",
    "create_dependency",
    "delete_dependency",
    "detect_and_store_suggestions",
    "downstream",
    "graph",
    "list_dependencies",
    "reject_dependency",
    "update_dependency",
    "upstream",
]