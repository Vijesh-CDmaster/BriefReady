"""Brief, clarification, reply, version and approval endpoints."""

from __future__ import annotations

import hashlib
import uuid
from typing import Any

from fastapi import APIRouter, Query, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.v1.deps import AppSettings, CurrentUser, DbSession, require_project_permission
from app.core.config import Settings
from app.models import AuditEvent, Brief, BriefDecision, BriefVersion, ClientRequest, Project, ReadinessHistory, User
from app.models.brief import ClarificationQuestion
from app.models.enums import SourceType
from app.models.analysis import AnalysisRun
from app.modules.analysis.service import run_analysis
from app.modules.briefs.service import (
    acknowledge_brief_warning,
    generate_brief,
    refresh_validation,
    render_csv,
    render_markdown,
    sanitize_sections,
)
from app.modules.analysis.service import record_clarification_reply
from app.schemas.analysis import ClarificationReplyRequest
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


def _related_brief_ids(db: Session, brief: Brief) -> set[uuid.UUID]:
    """Return the set of brief ids related to the given brief (itself + ancestors + descendants)."""
    result = {brief.id}
    # ancestors
    cur = brief
    seen = set()
    while cur is not None and cur.id not in seen:
        seen.add(cur.id)
        if cur.parent_brief_id is None:
            break
        parent = db.get(Brief, cur.parent_brief_id)
        if parent is None:
            break
        result.add(parent.id)
        cur = parent
    # descendants (one level is enough for current model; walk all)
    changed = True
    while changed:
        changed = False
        for b in db.scalars(select(Brief).where(Brief.parent_brief_id.in_(result))).all():
            if b.id not in result:
                result.add(b.id)
                changed = True
    return result


def _compare_snapshots(sl: dict[str, Any], sr: dict[str, Any]) -> dict[str, Any]:
    fields = [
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
        "sections",
    ]
    diff: dict[str, Any] = {}
    for f in fields:
        a = sl.get(f)
        b = sr.get(f)
        if isinstance(a, list) or isinstance(b, list):
            sa_list = a or []
            sb_list = b or []
            if all(isinstance(x, str) for x in (sa_list + sb_list)):
                set_a = set(sa_list)
                set_b = set(sb_list)
                diff[f] = {
                    "type": "list",
                    "added": sorted(set_b - set_a),
                    "removed": sorted(set_a - set_b),
                    "common": sorted(set_a & set_b),
                }
            else:
                diff[f] = {"type": "list", "left": sa_list, "right": sb_list, "changed": sa_list != sb_list}
        else:
            diff[f] = {"type": "scalar", "left": a, "right": b, "changed": a != b}
    return diff


def _snapshot(brief: Brief) -> dict[str, Any]:
    snap = {c.name: getattr(brief, c.name) for c in brief.__table__.columns}
    for k, v in list(snap.items()):
        if hasattr(v, "isoformat"):
            snap[k] = v.isoformat()
        elif not isinstance(v, (str, int, float, bool, list, dict, type(None))):
            snap[k] = str(v)
    return snap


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
    from app.models.analysis import Requirement

    reqs = list(
        db.scalars(
            select(Requirement).where(Requirement.project_id == brief.project_id)
        ).all()
    )
    stale = any(
        (r.updated_at is not None and r.updated_at > brief.created_at)
        or (r.created_at is not None and r.created_at > brief.created_at)
        for r in reqs
    )
    changed_at = max(
        (r.updated_at for r in reqs if r.updated_at and r.updated_at > brief.created_at),
        default=None,
    )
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
        "sections": brief.sections or [],
        "validation": brief.validation or None,
        "completeness_score": brief.completeness_score,
        "generation_meta": brief.generation_meta or {},
        "readiness_score": brief.readiness_score,
        "readiness_breakdown": brief.readiness_breakdown,
        "status": brief.status,
        "parent_brief_id": str(brief.parent_brief_id) if brief.parent_brief_id else None,
        "stale": stale,
        "is_stale": stale,
        "requirements_changed_at": changed_at.isoformat() if changed_at else None,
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
    if brief.status not in ("draft", "rejected"):
        from fastapi import HTTPException

        raise HTTPException(
            status_code=409,
            detail="Approved or superseded briefs cannot be edited directly. Create a new draft.",
        )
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
        "sections",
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
    if "sections" in payload:
        from fastapi import HTTPException

        try:
            brief.sections = sanitize_sections(
                payload["sections"], previous=brief.sections or []
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    for key, value in payload.items():
        if key in allowed and key != "sections":
            setattr(brief, key, value)
    if brief.sections:
        # Editing content changes coverage and support; recompute honestly.
        refresh_validation(db, brief)
    db.commit()
    db.refresh(brief)
    return {"id": str(brief.id)}


@router.post("/briefs/{brief_id}/validate")
def validate_brief_now(
    brief_id: uuid.UUID, db: DbSession, user: CurrentUser
) -> dict[str, Any]:
    """Recompute the brief's quality report from current project data."""
    brief = db.get(Brief, brief_id)
    if brief is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Brief not found.")
    require_project_permission(db, brief.project_id, user, Permission.PROJECT_UPDATE)
    report = refresh_validation(db, brief)
    db.commit()
    return report


@router.post("/briefs/{brief_id}/warnings/{warning_id}/acknowledge")
def acknowledge_brief_validation_warning(
    brief_id: uuid.UUID,
    warning_id: str,
    payload: dict[str, Any],
    db: DbSession,
    user: CurrentUser,
) -> dict[str, Any]:
    """Record that a reviewer consciously accepted one active warning."""
    brief = db.get(Brief, brief_id)
    if brief is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Brief not found.")
    require_project_permission(db, brief.project_id, user, Permission.PROJECT_UPDATE)
    if brief.status not in ("draft", "rejected"):
        from fastapi import HTTPException

        raise HTTPException(
            status_code=409,
            detail="Warnings can only be acknowledged on a draft brief.",
        )
    reason = str(payload.get("reason") or "")
    try:
        report = acknowledge_brief_warning(
            db,
            brief,
            warning_id=warning_id,
            reason=reason,
            user_id=user.id,
        )
    except ValueError as exc:
        from fastapi import HTTPException

        raise HTTPException(status_code=422, detail=str(exc)) from exc
    db.commit()
    return report


@router.post("/briefs/{brief_id}/new-draft", status_code=201)
def new_draft_from_brief(
    brief_id: uuid.UUID, db: DbSession, user: CurrentUser
) -> dict[str, Any]:
    source = db.get(Brief, brief_id)
    if source is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Brief not found.")
    require_project_permission(db, source.project_id, user, Permission.PROJECT_UPDATE)
    from app.modules.briefs.service import clone_brief_as_draft

    new_brief = clone_brief_as_draft(db, source, user.id, reason="New draft from brief")
    db.commit()
    db.refresh(new_brief)
    return {"id": str(new_brief.id), "parent_brief_id": str(source.id)}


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


@router.post("/questions/{question_id}/reply", status_code=201)
def reply_to_question(
    question_id: uuid.UUID,
    payload: "ClarificationReplyRequest",
    db: DbSession,
    user: CurrentUser,
) -> dict[str, Any]:
    from app.schemas.analysis import ClarificationReplyRequest, ClarificationReplyResponse

    q = db.scalar(
        select(ClarificationQuestion)
        .where(ClarificationQuestion.id == question_id)
        .with_for_update()
    )
    if q is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Question not found.")
    require_project_permission(db, q.project_id, user, Permission.PROJECT_UPDATE)
    try:
        source = record_clarification_reply(db, question=q, user=user, text=payload.text)
        db.commit()
    except Exception as exc:
        db.rollback()
        from app.core.errors import AppError
        if isinstance(exc, AppError):
            from fastapi import HTTPException
            raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
        raise
    return {
        "question_id": str(q.id),
        "source_id": str(source.id),
        "reply_text": source.raw_content,
        "replied_at": q.replied_at.isoformat() if q.replied_at else None,
    }


@router.get("/questions/{question_id}/reply")
def get_question_reply(
    question_id: uuid.UUID, db: DbSession, user: CurrentUser
) -> dict[str, Any]:
    q = db.get(ClarificationQuestion, question_id)
    if q is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Question not found.")
    require_project_permission(db, q.project_id, user, Permission.PROJECT_READ)
    if q.reply_source_id is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="No reply recorded.")
    source = db.get(ClientRequest, q.reply_source_id)
    if source is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Reply source not found.")
    return {
        "question_id": str(q.id),
        "source_id": str(source.id),
        "reply_text": source.raw_content,
        "replied_at": q.replied_at.isoformat() if q.replied_at else None,
        "replied_by": str(q.replied_by_id) if q.replied_by_id else None,
    }


@router.get("/questions/{question_id}")
def get_question(
    question_id: uuid.UUID, db: DbSession, user: CurrentUser
) -> dict[str, Any]:
    q = db.get(ClarificationQuestion, question_id)
    if q is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Question not found.")
    require_project_permission(db, q.project_id, user, Permission.PROJECT_READ)
    return {
        "id": str(q.id),
        "project_id": str(q.project_id),
        "requirement_id": str(q.requirement_id) if q.requirement_id else None,
        "question": q.question,
        "priority": q.priority,
        "status": q.status,
        "reply_source_id": str(q.reply_source_id) if q.reply_source_id else None,
        "replied_at": q.replied_at.isoformat() if q.replied_at else None,
    }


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
    snap = _snapshot(brief)
    version = BriefVersion(
        brief_id=brief.id,
        version_number=n,
        snapshot=snap,
        created_by_id=user.id,
        reason=payload.get("reason"),
        label=payload.get("label"),
        status="draft",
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
    return {"items": [{"id": str(v.id), "version_number": v.version_number, "status": v.status, "label": v.label, "created_at": v.created_at.isoformat(), "reason": v.reason} for v in vs]}


@router.get("/briefs/{brief_id}/versions/compare")
def compare_versions(
    brief_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    left: uuid.UUID = Query(...),
    right: uuid.UUID = Query(...),
) -> dict[str, Any]:
    brief = db.get(Brief, brief_id)
    if brief is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Brief not found.")
    require_project_permission(db, brief.project_id, user, Permission.PROJECT_READ)
    vl = db.get(BriefVersion, left)
    vr = db.get(BriefVersion, right)
    if vl is None or vl.brief_id != brief_id or vr is None or vr.brief_id != brief_id:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Version not found.")
    sl = vl.snapshot or {}
    sr = vr.snapshot or {}
    diff = _compare_snapshots(sl, sr)
    return {
        "left": {"id": str(vl.id), "version_number": vl.version_number, "status": vl.status, "label": vl.label, "created_at": vl.created_at.isoformat()},
        "right": {"id": str(vr.id), "version_number": vr.version_number, "status": vr.status, "label": vr.label, "created_at": vr.created_at.isoformat()},
        "diff": diff,
    }

@router.get("/briefs/{brief_id}/versions/{version_id}")
def get_version(brief_id: uuid.UUID, version_id: uuid.UUID, db: DbSession, user: CurrentUser) -> dict[str, Any]:
    brief = db.get(Brief, brief_id)
    if brief is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Brief not found.")
    require_project_permission(db, brief.project_id, user, Permission.PROJECT_READ)
    v = db.get(BriefVersion, version_id)
    if v is None or v.brief_id != brief_id:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Version not found.")
    return {
        "id": str(v.id),
        "brief_id": str(v.brief_id),
        "version_number": v.version_number,
        "status": v.status,
        "label": v.label,
        "reason": v.reason,
        "created_at": v.created_at.isoformat(),
        "created_by_id": str(v.created_by_id) if v.created_by_id else None,
        "parent_version_id": str(v.parent_version_id) if v.parent_version_id else None,
        "snapshot": v.snapshot or {},
    }

@router.get("/brief-compare-related")
def compare_related_briefs(
    db: DbSession,
    user: CurrentUser,
    left_brief: uuid.UUID = Query(...),
    right_brief: uuid.UUID = Query(...),
    left_version: uuid.UUID | None = Query(default=None),
    right_version: uuid.UUID | None = Query(default=None),
) -> dict[str, Any]:
    lb = db.get(Brief, left_brief)
    rb = db.get(Brief, right_brief)
    if lb is None or rb is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Brief not found.")
    require_project_permission(db, lb.project_id, user, Permission.PROJECT_READ)
    require_project_permission(db, rb.project_id, user, Permission.PROJECT_READ)
    if lb.id not in _related_brief_ids(db, rb) and rb.id not in _related_brief_ids(db, lb):
        from fastapi import HTTPException

        raise HTTPException(status_code=403, detail="Briefs are not related.")
    # resolve versions
    if left_version is None:
        lv = db.scalars(
            select(BriefVersion).where(BriefVersion.brief_id == lb.id).order_by(BriefVersion.version_number.desc()).limit(1)
        ).first()
    else:
        lv = db.get(BriefVersion, left_version)
        if lv is None or lv.brief_id != lb.id:
            from fastapi import HTTPException

            raise HTTPException(status_code=404, detail="Version not found.")
    if right_version is None:
        rv = db.scalars(
            select(BriefVersion).where(BriefVersion.brief_id == rb.id).order_by(BriefVersion.version_number.desc()).limit(1)
        ).first()
    else:
        rv = db.get(BriefVersion, right_version)
        if rv is None or rv.brief_id != rb.id:
            from fastapi import HTTPException

            raise HTTPException(status_code=404, detail="Version not found.")
    # fall back to current brief snapshot if no versions
    sl = (lv.snapshot if lv else None) or _snapshot(lb)
    sr = (rv.snapshot if rv else None) or _snapshot(rb)
    diff = _compare_snapshots(sl, sr)
    return {
        "left": {"brief_id": str(lb.id), "version_id": str(lv.id) if lv else None, "version_number": lv.version_number if lv else None, "status": lb.status},
        "right": {"brief_id": str(rb.id), "version_id": str(rv.id) if rv else None, "version_number": rv.version_number if rv else None, "status": rb.status},
        "diff": diff,
    }


@router.get("/briefs/{brief_id}/decisions")
def list_decisions(brief_id: uuid.UUID, db: DbSession, user: CurrentUser) -> dict[str, Any]:
    brief = db.get(Brief, brief_id)
    if brief is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Brief not found.")
    require_project_permission(db, brief.project_id, user, Permission.PROJECT_READ)
    decisions = list(
        db.scalars(
            select(BriefDecision)
            .where(BriefDecision.brief_id == brief_id)
            .order_by(BriefDecision.created_at.desc())
        ).all()
    )
    # actor lookup
    actor_ids = {d.actor_user_id for d in decisions if d.actor_user_id}
    actors = {}
    if actor_ids:
        for u in db.scalars(select(User).where(User.id.in_(actor_ids))).all():
            actors[u.id] = getattr(u, "email", None) or getattr(u, "display_name", None) or str(u.id)
    return {
        "items": [
            {
                "id": str(d.id),
                "action": d.action,
                "decision_type": d.action,
                "actor_user_id": str(d.actor_user_id) if d.actor_user_id else None,
                "actor": actors.get(d.actor_user_id) if d.actor_user_id else None,
                "reason": d.reason,
                "notes": d.reason,
                "version_id": str(d.version_id) if d.version_id else None,
                "version_number": d.version_number,
                "from_status": d.from_status,
                "to_status": d.to_status,
                "entity_type": d.entity_type,
                "entity_id": str(d.entity_id) if d.entity_id else None,
                "created_at": d.created_at.isoformat(),
            }
            for d in decisions
        ]
    }


@router.post("/briefs/{brief_id}/approve", status_code=200)
def approve_brief(brief_id: uuid.UUID, payload: dict[str, Any], db: DbSession, user: CurrentUser) -> dict[str, Any]:
    brief = db.get(Brief, brief_id)
    if brief is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Brief not found.")
    require_project_permission(db, brief.project_id, user, Permission.PROJECT_UPDATE)
    action = payload.get("action", "approve")
    from_status = brief.status
    notes = payload.get("reason") or payload.get("notes")
    if action == "approve":
        if brief.status == "approved":
            from fastapi import HTTPException

            raise HTTPException(status_code=409, detail="Brief is already approved.")
        # create an approved version snapshot (new baseline)
        last = db.scalars(
            select(BriefVersion).where(BriefVersion.brief_id == brief_id).order_by(BriefVersion.version_number.desc()).limit(1)
        ).first()
        n = (last.version_number if last else 0) + 1
        version = BriefVersion(
            brief_id=brief.id,
            version_number=n,
            status="approved",
            label="Approved baseline",
            snapshot=_snapshot(brief),
            created_by_id=user.id,
            reason=notes,
        )
        db.add(version)
        db.flush()
        brief.status = "approved"
        # supersede the parent approved brief if this is a new draft derived from one
        if brief.parent_brief_id:
            parent = db.get(Brief, brief.parent_brief_id)
            if parent is not None and parent.status == "approved":
                parent.status = "superseded"
        to_status = "approved"
        version_id = version.id
        version_number = version.version_number
    else:
        brief.status = "rejected"
        to_status = "rejected"
        version_id = None
        version_number = None
    decision = BriefDecision(
        brief_id=brief.id,
        actor_user_id=user.id,
        action=action,
        entity_type="brief",
        entity_id=brief.id,
        version_id=version_id,
        version_number=version_number,
        from_status=from_status,
        to_status=to_status,
        reason=notes,
    )
    db.add(decision)
    db.commit()
    db.refresh(brief)
    return {"status": brief.status, "version_id": str(version_id) if version_id else None, "version_number": version_number}


@router.get("/projects/{project_id}/readiness-history")
def list_readiness_history(project_id: uuid.UUID, db: DbSession, user: CurrentUser) -> dict:
    require_project_permission(db, project_id, user, Permission.PROJECT_READ)
    rows = list(
        db.scalars(
            select(ReadinessHistory)
            .where(ReadinessHistory.project_id == project_id)
            .order_by(ReadinessHistory.recorded_at.desc(), ReadinessHistory.id.desc())
        ).all()
    )
    brief_ids = {row.brief_id for row in rows if row.brief_id is not None}
    version_numbers = {}
    if brief_ids:
        version_numbers = dict(
            db.execute(
                select(BriefVersion.brief_id, func.max(BriefVersion.version_number))
                .where(BriefVersion.brief_id.in_(brief_ids))
                .group_by(BriefVersion.brief_id)
            ).all()
        )
    actor_ids = {row.actor_user_id for row in rows if row.actor_user_id is not None}
    actor_names = {}
    if actor_ids:
        actor_names = {
            actor.id: actor.display_name
            for actor in db.scalars(select(User).where(User.id.in_(actor_ids))).all()
        }
    return {
        "items": [
            {
                "id": str(r.id),
                "brief_id": str(r.brief_id) if r.brief_id else None,
                "brief_version_number": version_numbers.get(r.brief_id),
                "scope_change_id": str(r.scope_change_id) if r.scope_change_id else None,
                "previous_score": r.previous_score,
                "new_score": r.new_score,
                "previous_breakdown": r.previous_breakdown,
                "new_breakdown": r.new_breakdown,
                "trigger": r.trigger,
                "system_generated": r.system_generated,
                "actor_user_id": str(r.actor_user_id) if r.actor_user_id else None,
                "actor_display_name": actor_names.get(r.actor_user_id),
                "recorded_at": r.recorded_at.isoformat() if r.recorded_at else None,
                "explanation": r.explanation,
            }
            for r in rows
        ]
    }


@router.get("/projects/{project_id}/audit-events")
def list_audit_events(project_id: uuid.UUID, db: DbSession, user: CurrentUser) -> dict:
    require_project_permission(db, project_id, user, Permission.PROJECT_READ)
    rows = list(db.scalars(select(AuditEvent).where(AuditEvent.project_id == project_id).order_by(AuditEvent.created_at.desc())).all())
    return {
        "items": [
            {
                "id": str(r.id),
                "entity_type": r.entity_type,
                "entity_id": str(r.entity_id),
                "action": r.action,
                "actor_user_id": str(r.actor_user_id) if r.actor_user_id else None,
                "old_value": r.old_value,
                "new_value": r.new_value,
                "reason": r.reason,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]
    }
