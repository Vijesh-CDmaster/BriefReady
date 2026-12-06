"""Brief, clarification, reply, version and approval endpoints."""

from __future__ import annotations

import hashlib
import uuid
from typing import Any

from fastapi import APIRouter, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.deps import AppSettings, CurrentUser, DbSession, require_project_permission
from app.core.config import Settings
from app.models import Brief, BriefDecision, BriefVersion, ClientRequest, Project, User
from app.models.enums import SourceType
from app.models.analysis import AnalysisRun
from app.modules.analysis.service import run_analysis
from app.modules.briefs.service import generate_brief, render_csv, render_markdown
from app.modules.briefs.questions import generate_questions
from app.modules.workspaces.permissions import Permission

router = APIRouter(tags=["briefs"])


def _latest_analysis(db: Session, project_id: uuid.UUID) -> AnalysisRun | None:
    return db.scalars(
        select(AnalysisRun).where(AnalysisRun.project_id == project_id).order_by(AnalysisRun.created_at.desc()).limit(1)
    ).first()


def _latest_source(db: Session, project_id: uuid.UUID) -> ClientRequest | None:
    return db.scalars(
        select(ClientRequest).where(ClientRequest.project_id == project_id).order_by(ClientRequest.created_at.desc()).limit(1)
    ).first()


def _latest_brief(db: Session, project_id: uuid.UUID) -> Brief | None:
    return db.scalars(
        select(Brief).where(Brief.project_id == project_id).order_by(Brief.created_at.desc()).limit(1)
    ).first()


@router.post("/projects/{project_id}/briefs", status_code=201)
def create_brief(
    project_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    settings: Any = None,
) -> dict[str, Any]:
    project = require_project_permission(db, project_id, user, Permission.PROJECT_UPDATE)
    analysis = _latest_analysis(db, project_id)
    source = _latest_source(db, project_id)
    if source is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=400, detail="No preserved request.")
    brief = generate_brief(
        db,
        project=project,
        analysis_run_id=analysis.id if analysis else None,
        source=source,
        user_id=user.id,
    )
    db.commit()
    db.refresh(brief)
    return {"id": str(brief.id)}


@router.get("/projects/{project_id}/briefs")
def list_briefs(project_id: uuid.UUID, db: DbSession, user: CurrentUser) -> dict[str, Any]:
    require_project_permission(db, project_id, user, Permission.PROJECT_READ)
    briefs = list(
        db.scalars(select(Brief).where(Brief.project_id == project_id).order_by(Brief.created_at.desc())).all()
    )
    return {"items": [{"id": str(b.id), "title": b.title, "status": b.status, "readiness_score": b.readiness_score, "created_at": b.created_at.isoformat()} for b in briefs]}


@router.get("/briefs/{brief_id}")
def get_brief(brief_id: uuid.UUID, db: DbSession, user: CurrentUser) -> dict[str, Any]:
    brief = db.get(Brief, brief_id)
    if brief is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Brief not found.")
    require_project_permission(db, brief.project_id, user, Permission.PROJECT_READ)
    return {
        "id": str(brief.id),
        "project_id": str(brief.project_id),
        "title": brief.title,
        "overview": brief.overview,
        "business_objective": brief.business_objective,
        "target_users": brief.target_users,
        "confirmed_deliverables": brief.confirmed_deliverables or [],
        "functional_requirements": brief.functional_requirements or [],
        "non_functional_requirements": brief.non_functional_requirements or [],
        "technical_requirements": brief.technical_requirements or [],
        "design_requirements": brief.design_requirements or [],
        "content_requirements": brief.content_requirements or [],
        "integrations": brief.integrations or [],
        "client_responsibilities": brief.client_responsibilities or [],
        "developer_responsibilities": brief.developer_responsibilities or [],
        "deadlines": brief.deadlines or [],
        "budget": brief.budget or [],
        "constraints": brief.constraints or [],
        "exclusions": brief.exclusions or [],
        "unclear": brief.unclear or [],
        "missing": brief.missing or [],
        "conflicts": brief.conflicts or [],
        "acceptance_criteria": brief.acceptance_criteria or [],
        "definition_of_done": brief.definition_of_done or [],
        "pending_approvals": brief.pending_approvals or [],
        "deliverables_checklist": brief.deliverables_checklist or [],
        "readiness_score": brief.readiness_score,
        "status": brief.status,
    }


@router.patch("/briefs/{brief_id}")
def update_brief(
    brief_id: uuid.UUID, payload: dict[str, Any], db: DbSession, user: CurrentUser
) -> dict[str, Any]:
    brief = db.get(Brief, brief_id)
    if brief is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Brief not found.")
    require_project_permission(db, brief.project_id, user, Permission.PROJECT_UPDATE)
    allowed = {
        "title",
        "overview",
        "business_objective",
        "target_users",
        "confirmed_deliverables",
        "functional_requirements",
        "non_functional_requirements",
        "technical_requirements",
        "design_requirements",
        "content_requirements",
        "integrations",
        "client_responsibilities",
        "developer_responsibilities",
        "deadlines",
        "budget",
        "constraints",
        "exclusions",
        "unclear",
        "missing",
        "conflicts",
        "acceptance_criteria",
        "definition_of_done",
        "pending_approvals",
        "deliverables_checklist",
    }
    # Brief status changes must go through the dedicated approval workflow
    # (POST /briefs/{id}/approve), which records a BriefDecision. Direct edits
    # cannot silently flip an approved snapshot to another state.
    if "status" in payload:
        from fastapi import HTTPException

        raise HTTPException(
            status_code=403,
            detail="Brief status can only be changed via the approval workflow.",
        )
    for key, value in payload.items():
        if key in allowed:
            setattr(brief, key, value)
    db.commit()
    db.refresh(brief)
    return {"id": str(brief.id)}


@router.get("/briefs/{brief_id}/export")
def export_brief(
    brief_id: uuid.UUID, db: DbSession, user: CurrentUser, format: str = Query(default="md")
) -> Response:
    brief = db.get(Brief, brief_id)
    if brief is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Brief not found.")
    require_project_permission(db, brief.project_id, user, Permission.PROJECT_READ)
    if format == "csv":
        content = render_csv(brief)
        media = "text/csv"
        filename = "brief.csv"
    else:
        content = render_markdown(brief)
        media = "text/markdown"
        filename = "brief.md"
    return Response(
        content=content,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/projects/{project_id}/questions/generate", status_code=201)
def gen_questions(project_id: uuid.UUID, db: DbSession, user: CurrentUser) -> dict[str, Any]:
    project = require_project_permission(db, project_id, user, Permission.PROJECT_UPDATE)
    analysis = _latest_analysis(db, project_id)
    qs = generate_questions(
        db, project=project, analysis_run_id=analysis.id if analysis else None
    )
    db.commit()
    return {"count": len(qs), "ids": [str(q.id) for q in qs]}


@router.get("/projects/{project_id}/questions")
def list_questions(project_id: uuid.UUID, db: DbSession, user: CurrentUser) -> dict[str, Any]:
    from app.models import ClarificationQuestion

    require_project_permission(db, project_id, user, Permission.PROJECT_READ)
    qs = list(
        db.scalars(
            select(ClarificationQuestion)
            .where(ClarificationQuestion.project_id == project_id)
            .order_by(ClarificationQuestion.created_at.desc())
        ).all()
    )
    return {
        "items": [
            {
                "id": str(q.id),
                "question": q.question,
                "priority": q.priority,
                "status": q.status,
                "finding_id": str(q.finding_id) if q.finding_id else None,
                "answer_options": q.answer_options or [],
            }
            for q in qs
        ]
    }


@router.patch("/questions/{question_id}")
def update_question(
    question_id: uuid.UUID, payload: dict[str, Any], db: DbSession, user: CurrentUser
) -> dict[str, Any]:
    from app.models import ClarificationQuestion

    q = db.get(ClarificationQuestion, question_id)
    if q is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Question not found.")
    require_project_permission(db, q.project_id, user, Permission.PROJECT_UPDATE)
    if "status" in payload:
        q.status = payload["status"]
    db.commit()
    return {"id": str(q.id)}


@router.post("/projects/{project_id}/replies", status_code=201)
def add_reply(
    project_id: uuid.UUID,
    payload: dict[str, Any],
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
) -> dict[str, Any]:
    project = require_project_permission(db, project_id, user, Permission.PROJECT_UPDATE)
    text = (payload.get("text") or "").strip()
    if len(text) < 20:
        from fastapi import HTTPException

        raise HTTPException(status_code=422, detail="Reply must be at least 20 characters.")
    source = ClientRequest(
        workspace_id=project.workspace_id,
        project_id=project.id,
        source=SourceType.CLIENT_REPLY.value,
        raw_content=text,
        content_sha256=hashlib.sha256(text.encode()).hexdigest(),
        pii_redacted=False,
    )
    db.add(source)
    db.flush()
    # run analysis on the reply
    try:
        run = run_analysis(db, project=project, source=source, user=user, settings=settings)
    except Exception:
        db.rollback()
        raise
    db.commit()
    return {"source_id": str(source.id), "analysis_id": str(run.id)}


@router.post("/briefs/{brief_id}/versions", status_code=201)
def create_version(
    brief_id: uuid.UUID, payload: dict[str, Any], db: DbSession, user: CurrentUser
) -> dict[str, Any]:
    brief = db.get(Brief, brief_id)
    if brief is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Brief not found.")
    require_project_permission(db, brief.project_id, user, Permission.PROJECT_UPDATE)
    last = db.scalars(
        select(BriefVersion).where(BriefVersion.brief_id == brief_id).order_by(BriefVersion.version_number.desc()).limit(1)
    ).first()
    n = (last.version_number if last else 0) + 1
    import dataclasses

    snap = {c.name: getattr(brief, c.name) for c in brief.__table__.columns}
    # make JSON-serializable
    for k, v in list(snap.items()):
        if hasattr(v, "isoformat"):
            snap[k] = v.isoformat()
        elif not isinstance(v, (str, int, float, bool, list, dict, type(None))):
            snap[k] = str(v)
    version = BriefVersion(
        brief_id=brief.id,
        version_number=n,
        snapshot=snap,
        created_by_id=user.id,
        reason=payload.get("reason"),
    )
    db.add(version)
    db.commit()
    db.refresh(version)
    return {"id": str(version.id), "version_number": n}


@router.get("/briefs/{brief_id}/versions")
def list_versions(brief_id: uuid.UUID, db: DbSession, user: CurrentUser) -> dict[str, Any]:
    brief = db.get(Brief, brief_id)
    if brief is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Brief not found.")
    require_project_permission(db, brief.project_id, user, Permission.PROJECT_READ)
    vs = list(
        db.scalars(select(BriefVersion).where(BriefVersion.brief_id == brief_id).order_by(BriefVersion.version_number.desc())).all()
    )
    return {"items": [{"id": str(v.id), "version_number": v.version_number, "created_at": v.created_at.isoformat(), "reason": v.reason} for v in vs]}


@router.post("/briefs/{brief_id}/approve", status_code=200)
def approve_brief(brief_id: uuid.UUID, payload: dict[str, Any], db: DbSession, user: CurrentUser) -> dict[str, Any]:
    brief = db.get(Brief, brief_id)
    if brief is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Brief not found.")
    require_project_permission(db, brief.project_id, user, Permission.PROJECT_UPDATE)
    action = payload.get("action", "approve")
    brief.status = "approved" if action == "approve" else "rejected"
    decision = BriefDecision(
        brief_id=brief.id,
        actor_user_id=user.id,
        action=action,
        entity_type="brief",
        entity_id=brief.id,
        reason=payload.get("reason"),
    )
    db.add(decision)
    db.commit()
    return {"status": brief.status}
