"""Advanced product features endpoints."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.deps import CurrentUser, DbSession, require_project_permission
from app.core.config import get_settings
from app.models import (
    AcceptanceCriterion,
    Project,
    Requirement,
    Comment,
    Milestone,
    MilestoneRequirement,
    ProjectTemplate,
    Proposal,
    RequirementLibraryItem,
    Risk,
    RiskRequirement,
)
from app.modules.workspaces.permissions import Permission

router = APIRouter(tags=["advanced"])


# Project templates
@router.get("/project-templates")
def list_templates(db: DbSession, user: CurrentUser) -> dict:
    rows = list(db.scalars(select(ProjectTemplate).order_by(ProjectTemplate.created_at.desc())).all())
    return {"items": [{"id": str(r.id), "name": r.name, "description": r.description, "project_type": r.project_type, "categories": r.categories, "questions": r.questions, "deliverables": r.deliverables, "brief_sections": r.brief_sections} for r in rows]}

@router.get("/project-templates/{template_id}")
def get_template(template_id: uuid.UUID, db: DbSession, user: CurrentUser) -> dict:
    t = db.get(ProjectTemplate, template_id)
    if t is None:
        return {}
    return {"id": str(t.id), "name": t.name, "description": t.description, "project_type": t.project_type, "categories": t.categories, "questions": t.questions, "deliverables": t.deliverables, "brief_sections": t.brief_sections}

@router.patch("/project-templates/{template_id}")
def update_template(template_id: uuid.UUID, payload: dict, db: DbSession, user: CurrentUser) -> dict:
    t = db.get(ProjectTemplate, template_id)
    if t is None:
        return {"ok": False}
    for k in ["name", "description", "project_type", "categories", "questions", "deliverables", "brief_sections"]:
        if k in payload:
            setattr(t, k, payload[k])
    db.commit()
    return {"ok": True}

@router.delete("/project-templates/{template_id}")
def delete_template(template_id: uuid.UUID, db: DbSession, user: CurrentUser) -> dict:
    t = db.get(ProjectTemplate, template_id)
    if t is None:
        return {"ok": False}
    db.delete(t)
    db.commit()
    return {"ok": True}


@router.post("/project-templates")
def create_template(payload: dict, db: DbSession, user: CurrentUser) -> dict:
    t = ProjectTemplate(
        name=payload.get("name", "Template"),
        description=payload.get("description"),
        project_type=payload.get("project_type", "general"),
        categories=payload.get("categories", []),
        questions=payload.get("questions", []),
        deliverables=payload.get("deliverables", []),
        brief_sections=payload.get("brief_sections", []),
        created_by_id=user.id,
    )
    db.add(t)
    db.commit()
    db.refresh(t)
    return {"id": str(t.id)}


@router.delete("/project-templates/{template_id}")
def delete_template(template_id: uuid.UUID, db: DbSession, user: CurrentUser) -> dict:
    t = db.get(ProjectTemplate, template_id)
    if t is None:
        return {"ok": False}
    db.delete(t)
    db.commit()
    return {"ok": True}


# Requirement library
@router.get("/requirement-library")
def list_library(db: DbSession, user: CurrentUser) -> dict:
    rows = list(db.scalars(select(RequirementLibraryItem).order_by(RequirementLibraryItem.created_at.desc())).all())
    return {"items": [{"id": str(r.id), "statement": r.statement, "category": r.category, "tags": r.tags} for r in rows]}


@router.post("/requirement-library")
def create_library_item(payload: dict, db: DbSession, user: CurrentUser) -> dict:
    item = RequirementLibraryItem(
        statement=payload.get("statement", ""),
        category=payload.get("category", "functional"),
        tags=payload.get("tags", []),
        created_by_id=user.id,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return {"id": str(item.id)}


# Milestones
@router.get("/projects/{project_id}/milestones")
def list_milestones(project_id: uuid.UUID, db: DbSession, user: CurrentUser) -> dict:
    require_project_permission(db, project_id, user, Permission.PROJECT_READ)
    rows = list(db.scalars(select(Milestone).where(Milestone.project_id == project_id).order_by(Milestone.created_at.desc())).all())
    return {"items": [{"id": str(r.id), "title": r.title, "status": r.status, "due_date": str(r.due_date) if r.due_date else None, "priority": r.priority} for r in rows]}


@router.post("/projects/{project_id}/milestones")
def create_milestone(project_id: uuid.UUID, payload: dict, db: DbSession, user: CurrentUser) -> dict:
    project = require_project_permission(db, project_id, user, Permission.PROJECT_UPDATE)
    m = Milestone(
        project_id=project_id,
        workspace_id=project.workspace_id,
        title=payload.get("title", "Milestone"),
        description=payload.get("description"),
        status=payload.get("status", "planned"),
        priority=payload.get("priority", "medium"),
        created_by_id=user.id,
    )
    db.add(m)
    db.commit()
    db.refresh(m)
    return {"id": str(m.id)}


# Risks
@router.get("/projects/{project_id}/risks")
def list_risks(project_id: uuid.UUID, db: DbSession, user: CurrentUser) -> dict:
    require_project_permission(db, project_id, user, Permission.PROJECT_READ)
    rows = list(db.scalars(select(Risk).where(Risk.project_id == project_id).order_by(Risk.created_at.desc())).all())
    return {"items": [{"id": str(r.id), "title": r.title, "severity": r.severity, "status": r.status, "source": r.source} for r in rows]}


@router.post("/projects/{project_id}/risks")
def create_risk(project_id: uuid.UUID, payload: dict, db: DbSession, user: CurrentUser) -> dict:
    project = require_project_permission(db, project_id, user, Permission.PROJECT_UPDATE)
    r = Risk(
        project_id=project_id,
        workspace_id=project.workspace_id,
        title=payload.get("title", "Risk"),
        description=payload.get("description"),
        category=payload.get("category", "scope"),
        likelihood=payload.get("likelihood", "medium"),
        impact=payload.get("impact", "medium"),
        severity=payload.get("severity", "medium"),
        mitigation=payload.get("mitigation"),
        source=payload.get("source", "human"),
        created_by_id=user.id,
    )
    db.add(r)
    db.commit()
    db.refresh(r)
    return {"id": str(r.id)}


# Acceptance criteria
@router.get("/projects/{project_id}/acceptance-criteria")
def list_acceptance(project_id: uuid.UUID, db: DbSession, user: CurrentUser) -> dict:
    require_project_permission(db, project_id, user, Permission.PROJECT_READ)
    rows = list(db.scalars(select(AcceptanceCriterion).where(AcceptanceCriterion.project_id == project_id).order_by(AcceptanceCriterion.created_at.desc())).all())
    return {"items": [{"id": str(r.id), "statement": r.statement, "status": r.status, "source": r.source, "testable": r.testable} for r in rows]}


@router.post("/projects/{project_id}/acceptance-criteria")
def create_acceptance(project_id: uuid.UUID, payload: dict, db: DbSession, user: CurrentUser) -> dict:
    project = require_project_permission(db, project_id, user, Permission.PROJECT_UPDATE)
    a = AcceptanceCriterion(
        project_id=project_id,
        workspace_id=project.workspace_id,
        statement=payload.get("statement", ""),
        testable=bool(payload.get("testable", False)),
        status=payload.get("status", "draft"),
        source=payload.get("source", "human"),
        created_by_id=user.id,
    )
    db.add(a)
    db.commit()
    db.refresh(a)
    return {"id": str(a.id)}


# Proposals
@router.get("/projects/{project_id}/proposals")
def list_proposals(project_id: uuid.UUID, db: DbSession, user: CurrentUser) -> dict:
    require_project_permission(db, project_id, user, Permission.PROJECT_READ)
    rows = list(db.scalars(select(Proposal).where(Proposal.project_id == project_id).order_by(Proposal.created_at.desc())).all())
    return {"items": [{"id": str(r.id), "title": r.title, "status": r.status, "version": r.version} for r in rows]}


@router.post("/projects/{project_id}/proposals")
def create_proposal(project_id: uuid.UUID, payload: dict, db: DbSession, user: CurrentUser) -> dict:
    project = require_project_permission(db, project_id, user, Permission.PROJECT_UPDATE)
    p = Proposal(
        project_id=project_id,
        workspace_id=project.workspace_id,
        title=payload.get("title", "Proposal"),
        content=payload.get("content", {}),
        status=payload.get("status", "draft"),
        created_by_id=user.id,
    )
    db.add(p)
    db.commit()
    db.refresh(p)
    return {"id": str(p.id)}


# Comments
@router.get("/projects/{project_id}/comments")
def list_comments(project_id: uuid.UUID, db: DbSession, user: CurrentUser) -> dict:
    require_project_permission(db, project_id, user, Permission.PROJECT_READ)
    rows = list(db.scalars(select(Comment).where(Comment.project_id == project_id).order_by(Comment.created_at.desc())).all())
    return {"items": [{"id": str(r.id), "body": r.body, "entity_type": r.entity_type, "entity_id": str(r.entity_id), "author_id": str(r.author_id) if r.author_id else None, "created_at": r.created_at.isoformat() if r.created_at else None} for r in rows]}


@router.post("/projects/{project_id}/comments")
def create_comment(project_id: uuid.UUID, payload: dict, db: DbSession, user: CurrentUser) -> dict:
    project = require_project_permission(db, project_id, user, Permission.PROJECT_UPDATE)
    import uuid as _u
    entity_id = payload.get("entity_id") or str(project_id)
    c = Comment(
        project_id=project_id,
        workspace_id=project.workspace_id,
        entity_type=payload.get("entity_type", "project"),
        entity_id=_u.UUID(entity_id),
        body=payload.get("body", ""),
        author_id=user.id,
        parent_id=_u.UUID(payload["parent_id"]) if payload.get("parent_id") else None,
    )
    db.add(c)
    db.commit()
    db.refresh(c)
    return {"id": str(c.id)}


@router.post("/projects/{project_id}/acceptance-criteria/generate")
def generate_acceptance(project_id: uuid.UUID, payload: dict, db: DbSession, user: CurrentUser) -> dict:
    project = require_project_permission(db, project_id, user, Permission.PROJECT_UPDATE)
    from app.models import Requirement as _Req

    req_id = payload.get("requirement_id")
    req = db.get(_Req, uuid.UUID(req_id)) if req_id else None
    statement = req.statement if req is not None else "Requirement"
    # Rule-based fallback criteria
    criteria_texts = [
        f"The implementation satisfies: {statement}",
        "The feature is testable and verifiable by an automated or manual test.",
        "Edge cases and error states are handled and documented.",
    ]
    settings = get_settings()
    source = "human"
    try:
        import httpx
        from app.modules.ai.client import is_configured

        if is_configured(settings):
            prompt = f"Generate 3 measurable acceptance criteria for this requirement: {statement}. Return JSON: {{\"criteria\": [\"...\"]}}"
            resp = httpx.post(
                f"{settings.ai_base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {settings.ai_api_key.get_secret_value()}" if settings.ai_api_key else ""},
                json={"model": settings.ai_model, "messages": [{"role": "user", "content": prompt}], "temperature": 0.2},
                timeout=settings.ai_timeout_seconds,
            )
            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            import json as _json
            parsed = _json.loads(content)
            if isinstance(parsed.get("criteria"), list):
                criteria_texts = [str(c) for c in parsed["criteria"]]
                source = "ai"
    except Exception:
        pass

    created = []
    for text in criteria_texts:
        a = AcceptanceCriterion(
            project_id=project_id,
            workspace_id=project.workspace_id,
            requirement_id=req.id if req is not None else None,
            statement=text,
            testable=True,
            status="draft",
            source=source,
            created_by_id=user.id,
        )
        db.add(a)
        db.flush()
        created.append(str(a.id))
    db.commit()
    return {"ids": created, "source": source}


@router.post("/projects/{project_id}/proposals/generate")
def generate_proposal(project_id: uuid.UUID, payload: dict, db: DbSession, user: CurrentUser) -> dict:
    project = require_project_permission(db, project_id, user, Permission.PROJECT_UPDATE)
    from app.models import Brief, Requirement

    brief = db.scalars(select(Brief).where(Brief.project_id == project_id).order_by(Brief.created_at.desc())).first()
    reqs = list(db.scalars(select(Requirement).where(Requirement.project_id == project_id)).all())
    content = {
        "overview": brief.overview if brief else project.name,
        "objectives": brief.business_objective if brief else "",
        "deliverables": brief.confirmed_deliverables if brief else [],
        "functional_requirements": brief.functional_requirements if brief else [],
        "assumptions": [r.statement for r in reqs if r.status == "assumption"],
        "exclusions": brief.exclusions if brief else [],
        "dependencies": [],
        "milestones": [],
        "acceptance_criteria": [a.statement for a in db.scalars(select(AcceptanceCriterion).where(AcceptanceCriterion.project_id == project_id)).all()],
        "open_questions": brief.missing if brief else [],
    }
    p = Proposal(
        project_id=project_id,
        workspace_id=project.workspace_id,
        title=payload.get("title", f"{project.name} — Proposal"),
        content=content,
        status="draft",
        created_by_id=user.id,
    )
    db.add(p)
    db.commit()
    db.refresh(p)
    return {"id": str(p.id)}


@router.post("/projects/from-template")
def create_project_from_template(payload: dict, db: DbSession, user: CurrentUser) -> dict:
    from app.modules.workspaces.permissions import Permission
    template_id = payload.get("template_id")
    workspace_id = payload.get("workspace_id")
    name = payload.get("name", "New project")
    t = db.get(ProjectTemplate, uuid.UUID(template_id)) if template_id else None
    project = Project(
        workspace_id=uuid.UUID(workspace_id),
        name=name,
        description=(t.description if t else None),
        project_type=(t.project_type if t else payload.get("project_type", "general")),
        created_by_id=user.id,
    )
    db.add(project)
    db.flush()
    # populate basic fields not stored on Project model; no-op for now
    db.commit()
    db.refresh(project)
    return {"id": str(project.id)}
