"""C7 clarification review endpoints.

These extend the existing clarification questions created by
``/projects/{id}/questions/generate``; they do not add a second question model.
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.deps import CurrentUser, DbSession, require_project_permission
from app.models import (
    AnalysisRun,
    ClarificationQuestion,
    ClientRequest,
    Project,
    Requirement,
    RequirementEvidence,
    ScopeFinding,
    User,
)
from app.models.audit_event import AuditEvent
from app.modules.briefs.questions import generate_questions
from app.modules.clarifications.service import (
    analyse_impact,
    apply_impact,
    decide,
    edit_question,
    record_response,
    responses_for,
    start_review,
    submit_for_client,
)
from app.modules.workspaces.permissions import Permission

router = APIRouter(tags=["clarifications"])


def _get_question(db: Session, question_id: uuid.UUID) -> ClarificationQuestion:
    question = db.get(ClarificationQuestion, question_id)
    if question is None:
        raise HTTPException(status_code=404, detail="Question not found.")
    return question


def _serialize(db: Session, question: ClarificationQuestion) -> dict[str, Any]:
    return {
        "id": str(question.id),
        "project_id": str(question.project_id),
        "analysis_run_id": str(question.analysis_run_id) if question.analysis_run_id else None,
        "requirement_id": str(question.requirement_id) if question.requirement_id else None,
        "finding_id": str(question.finding_id) if question.finding_id else None,
        "source_request_id": str(question.source_request_id) if question.source_request_id else None,
        "source_key": question.source_key,
        "question": question.question,
        "why_clarification": question.why_clarification,
        "impact_if_unanswered": question.impact_if_unanswered,
        "suggested_format": question.suggested_format,
        "priority": question.priority,
        "status": question.status,
        "answer_options": question.answer_options or [],
        "response_state": question.response_state,
        "reply_source_id": str(question.reply_source_id) if question.reply_source_id else None,
        "replied_at": question.replied_at.isoformat() if question.replied_at else None,
        "replied_by_id": str(question.replied_by_id) if question.replied_by_id else None,
        "submitted_at": question.submitted_at.isoformat() if question.submitted_at else None,
        "submitted_by_id": str(question.submitted_by_id) if question.submitted_by_id else None,
        "decided_at": question.decided_at.isoformat() if question.decided_at else None,
        "decided_by_id": str(question.decided_by_id) if question.decided_by_id else None,
        "decision_reason": question.decision_reason,
        "impact": question.impact,
        "created_at": question.created_at.isoformat() if question.created_at else None,
        "updated_at": question.updated_at.isoformat() if question.updated_at else None,
    }


def _history(db: Session, question: ClarificationQuestion) -> list[dict[str, Any]]:
    rows = list(
        db.scalars(
            select(AuditEvent)
            .where(
                AuditEvent.entity_type == "clarification_question",
                AuditEvent.entity_id == question.id,
            )
            .order_by(AuditEvent.created_at.desc())
        ).all()
    )
    actors: dict[uuid.UUID, str] = {}
    actor_ids = {row.actor_user_id for row in rows if row.actor_user_id}
    if actor_ids:
        for user in db.scalars(select(User).where(User.id.in_(actor_ids))).all():
            actors[user.id] = user.email or user.display_name or str(user.id)
    return [
        {
            "id": str(row.id),
            "action": row.action,
            "actor": actors.get(row.actor_user_id) if row.actor_user_id else None,
            "reason": row.reason,
            "old_value": row.old_value,
            "new_value": row.new_value,
            "created_at": row.created_at.isoformat(),
        }
        for row in rows
    ]


def _detail(db: Session, question: ClarificationQuestion) -> dict[str, Any]:
    data = _serialize(db, question)
    requirement = db.get(Requirement, question.requirement_id) if question.requirement_id else None
    if requirement is not None:
        evidence_rows = list(
            db.scalars(
                select(RequirementEvidence)
                .where(RequirementEvidence.requirement_id == requirement.id)
                .order_by(RequirementEvidence.created_at)
            ).all()
        )
        sources = {
            row.id: row
            for row in db.scalars(
                select(ClientRequest).where(
                    ClientRequest.id.in_({row.source_request_id for row in evidence_rows})
                )
            ).all()
        }
        data["requirement"] = {
            "id": str(requirement.id),
            "statement": requirement.statement,
            "status": requirement.status,
            "category": requirement.category,
            "version": requirement.version,
            "evidence": [
                {
                    "id": str(row.id),
                    "source_id": str(row.source_request_id),
                    "source_label": sources[row.source_request_id].label
                    if row.source_request_id in sources
                    else None,
                    "quote": row.quote,
                    "verification_status": row.verification_status,
                    "char_start": row.char_start,
                    "char_end": row.char_end,
                }
                for row in evidence_rows
            ],
        }
    else:
        data["requirement"] = None

    finding = db.get(ScopeFinding, question.finding_id) if question.finding_id else None
    data["finding"] = (
        {
            "id": str(finding.id),
            "kind": finding.kind,
            "title": finding.title,
            "detail": finding.detail,
            "priority": finding.priority,
            "status": finding.status,
            "quote": finding.quote,
        }
        if finding is not None
        else None
    )

    source = db.get(ClientRequest, question.source_request_id) if question.source_request_id else None
    data["source"] = (
        {
            "id": str(source.id),
            "label": source.label,
            "source": source.source,
            "excerpt": source.raw_content[:500],
            "source_metadata": source.source_metadata,
        }
        if source is not None
        else None
    )
    data["responses"] = responses_for(db, question)
    data["history"] = _history(db, question)
    return data


@router.get("/projects/{project_id}/clarifications")
def list_clarifications(
    project_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    status: str | None = Query(default=None),
    priority: str | None = Query(default=None),
) -> dict[str, Any]:
    require_project_permission(db, project_id, user, Permission.PROJECT_READ)
    stmt = select(ClarificationQuestion).where(ClarificationQuestion.project_id == project_id)
    if status:
        stmt = stmt.where(ClarificationQuestion.status == status)
    if priority:
        stmt = stmt.where(ClarificationQuestion.priority == priority)
    rows = list(db.scalars(stmt.order_by(ClarificationQuestion.created_at.desc())).all())
    counts: dict[str, int] = {}
    for row in rows:
        counts[row.status] = counts.get(row.status, 0) + 1
    return {"items": [_serialize(db, row) for row in rows], "total": len(rows), "counts": counts}


@router.post("/projects/{project_id}/clarifications/generate", status_code=201)
def generate_clarifications(
    project_id: uuid.UUID, db: DbSession, user: CurrentUser
) -> dict[str, Any]:
    project = require_project_permission(db, project_id, user, Permission.PROJECT_UPDATE)
    analysis = db.scalars(
        select(AnalysisRun)
        .where(AnalysisRun.project_id == project_id)
        .order_by(AnalysisRun.created_at.desc())
        .limit(1)
    ).first()
    created = generate_questions(
        db,
        project=project,
        analysis_run_id=analysis.id if analysis else None,
        created_by_id=user.id,
    )
    db.commit()
    return {
        "created": len(created),
        "items": [_serialize(db, row) for row in created],
    }


@router.get("/clarifications/{question_id}")
def get_clarification(
    question_id: uuid.UUID, db: DbSession, user: CurrentUser
) -> dict[str, Any]:
    question = _get_question(db, question_id)
    require_project_permission(db, question.project_id, user, Permission.PROJECT_READ)
    return _detail(db, question)


@router.patch("/clarifications/{question_id}")
def update_clarification(
    question_id: uuid.UUID, payload: dict[str, Any], db: DbSession, user: CurrentUser
) -> dict[str, Any]:
    question = _get_question(db, question_id)
    require_project_permission(db, question.project_id, user, Permission.PROJECT_UPDATE)
    try:
        edit_question(
            db,
            question,
            question_text=payload.get("question"),
            why=payload.get("why_clarification"),
            impact=payload.get("impact_if_unanswered"),
            suggested_format=payload.get("suggested_format"),
            priority=payload.get("priority"),
            actor_user_id=user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    db.commit()
    return _detail(db, question)


@router.post("/clarifications/{question_id}/submit")
def submit_clarification(
    question_id: uuid.UUID, db: DbSession, user: CurrentUser
) -> dict[str, Any]:
    question = _get_question(db, question_id)
    require_project_permission(db, question.project_id, user, Permission.PROJECT_UPDATE)
    try:
        submit_for_client(db, question, actor_user_id=user.id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    db.commit()
    return _detail(db, question)


@router.post("/clarifications/{question_id}/responses", status_code=201)
def add_clarification_response(
    question_id: uuid.UUID, payload: dict[str, Any], db: DbSession, user: CurrentUser
) -> dict[str, Any]:
    question = _get_question(db, question_id)
    require_project_permission(db, question.project_id, user, Permission.PROJECT_UPDATE)
    try:
        record_response(
            db,
            question,
            user=user,
            text=str(payload.get("text") or ""),
            response_state=str(payload.get("response_state") or "answered"),
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    db.commit()
    return _detail(db, question)


@router.get("/clarifications/{question_id}/responses")
def list_clarification_responses(
    question_id: uuid.UUID, db: DbSession, user: CurrentUser
) -> dict[str, Any]:
    question = _get_question(db, question_id)
    require_project_permission(db, question.project_id, user, Permission.PROJECT_READ)
    return {"items": responses_for(db, question)}


@router.post("/clarifications/{question_id}/review")
def review_clarification(
    question_id: uuid.UUID, db: DbSession, user: CurrentUser
) -> dict[str, Any]:
    question = _get_question(db, question_id)
    require_project_permission(db, question.project_id, user, Permission.PROJECT_UPDATE)
    try:
        start_review(db, question, actor_user_id=user.id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    db.commit()
    return _detail(db, question)


@router.post("/clarifications/{question_id}/decision")
def decide_clarification(
    question_id: uuid.UUID, payload: dict[str, Any], db: DbSession, user: CurrentUser
) -> dict[str, Any]:
    question = _get_question(db, question_id)
    require_project_permission(db, question.project_id, user, Permission.PROJECT_UPDATE)
    action = str(payload.get("action") or "")
    try:
        decide(
            db,
            question,
            action=action,
            reason=str(payload.get("reason") or ""),
            actor_user_id=user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if action == "accept":
        # C8: an accepted clarification is a project decision worth tracking.
        from app.modules.changes import service as change_service

        change_service.record_change(
            db,
            project_id=question.project_id,
            workspace_id=question.workspace_id,
            change_type="modification",
            entity_type="clarification",
            entity_id=question.id,
            requirement_id=question.requirement_id,
            clarification_id=question.id,
            new_value={
                "question": question.question,
                "decision_reason": question.decision_reason,
                "response_state": question.response_state,
            },
            reason="Clarification answer accepted",
            source_request_id=question.reply_source_id,
            author_user_id=user.id,
        )
    db.commit()
    return _detail(db, question)


@router.post("/clarifications/{question_id}/impact")
def preview_clarification_impact(
    question_id: uuid.UUID, db: DbSession, user: CurrentUser
) -> dict[str, Any]:
    """Read-only impact preview for an answered question (applies nothing)."""
    question = _get_question(db, question_id)
    require_project_permission(db, question.project_id, user, Permission.PROJECT_READ)
    if isinstance(question.impact, dict):
        return question.impact
    source = db.get(ClientRequest, question.reply_source_id) if question.reply_source_id else None
    return analyse_impact(db, question, answer=source.raw_content if source else "")


@router.post("/clarifications/{question_id}/apply")
def apply_clarification_impact(
    question_id: uuid.UUID, db: DbSession, user: CurrentUser
) -> dict[str, Any]:
    question = _get_question(db, question_id)
    require_project_permission(db, question.project_id, user, Permission.PROJECT_UPDATE)
    try:
        result = apply_impact(db, question, actor_user_id=user.id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    db.commit()
    return result
