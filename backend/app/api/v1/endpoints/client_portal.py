"""Project-scoped client invitation links and external reply endpoints."""

from __future__ import annotations

import hashlib
import json
import math
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.deps import CurrentUser, DbSession, require_project_permission
from app.models import (
    Brief,
    BriefDecision,
    BriefVersion,
    ClientInvitation,
    ClientRequest,
    ClarificationQuestion,
    Project,
)
from app.models.enums import SourceType
from app.modules.audit.service import record_event
from app.modules.clarifications.service import record_response
from app.modules.workspaces.permissions import Permission
from app.schemas.client_portal import (
    ClientInvitationCreate,
    ClientPortalBriefDecision,
    ClientPortalMessage,
    ClientPortalQuestionResponse,
)

router = APIRouter(tags=["client portal"])

_ACTIVE_CLIENT_STATUSES = ("pending_client", "further_clarification")
_INVALID_INVITATION = "This client invitation is invalid, revoked, or expired."
_PUBLIC_REQUEST_LIMIT = 120
_PUBLIC_REQUEST_WINDOW = timedelta(hours=1)


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def _serialize_invitation(invitation: ClientInvitation) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    expires_at = _utc(invitation.expires_at)
    status = (
        "revoked"
        if invitation.revoked_at is not None
        else "expired"
        if expires_at <= now
        else "active"
    )
    return {
        "id": str(invitation.id),
        "project_id": str(invitation.project_id),
        "recipient_email": invitation.recipient_email,
        "status": status,
        "created_at": invitation.created_at.isoformat() if invitation.created_at else None,
        "expires_at": expires_at.isoformat(),
        "revoked_at": invitation.revoked_at.isoformat() if invitation.revoked_at else None,
    }


def _active_invitation(
    db: Session, token: str, *, lock: bool = False
) -> ClientInvitation:
    if not token or len(token) > 200:
        raise HTTPException(status_code=404, detail=_INVALID_INVITATION)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    statement = select(ClientInvitation).where(
        ClientInvitation.token_hash == token_hash
    )
    if lock:
        statement = statement.with_for_update()
    invitation = db.scalar(statement)
    if (
        invitation is None
        or invitation.revoked_at is not None
        or _utc(invitation.expires_at) <= datetime.now(timezone.utc)
    ):
        raise HTTPException(status_code=404, detail=_INVALID_INVITATION)
    return invitation


def _consume_public_request(db: Session, invitation_id: uuid.UUID) -> None:
    """Persist a fixed-window request count before processing a public action."""
    invitation = db.scalar(
        select(ClientInvitation)
        .where(ClientInvitation.id == invitation_id)
        .with_for_update()
    )
    now = datetime.now(timezone.utc)
    if (
        invitation is None
        or invitation.revoked_at is not None
        or _utc(invitation.expires_at) <= now
    ):
        db.rollback()
        raise HTTPException(status_code=404, detail=_INVALID_INVITATION)

    window_start = (
        _utc(invitation.request_window_started_at)
        if invitation.request_window_started_at is not None
        else None
    )
    if window_start is None or now >= window_start + _PUBLIC_REQUEST_WINDOW:
        invitation.request_window_started_at = now
        invitation.request_count = 1
    elif invitation.request_count >= _PUBLIC_REQUEST_LIMIT:
        retry_after = max(
            1,
            math.ceil(
                (window_start + _PUBLIC_REQUEST_WINDOW - now).total_seconds()
            ),
        )
        db.rollback()
        raise HTTPException(
            status_code=429,
            detail="This invitation has reached its request limit. Try again later.",
            headers={"Retry-After": str(retry_after)},
        )
    else:
        invitation.request_count += 1

    # Keep abuse-control state even if the request later fails validation or
    # the caller retries an already-answered question.
    db.commit()


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Robots-Tag"] = "noindex, nofollow"


_CLIENT_REVIEW_FIELDS = (
    ("business_objective", "Business objective", False),
    ("target_users", "Target users", False),
    ("confirmed_deliverables", "Deliverables", True),
    ("functional_requirements", "Functional requirements", True),
    ("non_functional_requirements", "Non-functional requirements", True),
    ("technical_requirements", "Technical requirements", True),
    ("design_requirements", "Design requirements", True),
    ("content_requirements", "Content requirements", True),
    ("integrations", "Integrations", True),
    ("client_responsibilities", "Client responsibilities", True),
    ("developer_responsibilities", "Developer responsibilities", True),
    ("deadlines", "Deadlines", True),
    ("budget", "Budget", True),
    ("constraints", "Constraints", True),
    ("exclusions", "Exclusions", True),
    ("acceptance_criteria", "Acceptance criteria", True),
    ("definition_of_done", "Definition of done", True),
)


def _client_review_from_snapshot(snapshot: dict[str, Any]) -> dict[str, Any]:
    sections: list[dict[str, Any]] = []
    overview = snapshot.get("overview")
    if isinstance(overview, str) and overview.strip():
        sections.append({"title": "Overview", "items": [overview.strip()]})
    for field, title, is_list in _CLIENT_REVIEW_FIELDS:
        value = snapshot.get(field)
        if is_list:
            values = value if isinstance(value, list) else []
            items = []
            for item in values:
                text = item if isinstance(item, str) else (
                    next(
                        (
                            item.get(key)
                            for key in ("text", "statement", "title", "description", "name")
                            if isinstance(item, dict)
                            and isinstance(item.get(key), str)
                            and item.get(key).strip()
                        ),
                        None,
                    )
                    if isinstance(item, dict)
                    else None
                )
                if isinstance(text, str) and text.strip():
                    items.append(text.strip())
        else:
            items = [value.strip()] if isinstance(value, str) and value.strip() else []
        if items:
            sections.append({"title": title, "items": items})
    return {
        "brief_id": str(snapshot.get("id", "")),
        "title": snapshot.get("title") or "Project brief",
        "sections": sections,
    }


def _brief_snapshot(brief: Brief) -> dict[str, Any]:
    def json_safe(value: Any) -> Any:
        if isinstance(value, dict):
            return {str(key): json_safe(item) for key, item in value.items()}
        if isinstance(value, list):
            return [json_safe(item) for item in value]
        if hasattr(value, "isoformat"):
            return value.isoformat()
        if isinstance(value, (str, int, float, bool, type(None))):
            return value
        return str(value)

    return {
        column.name: json_safe(getattr(brief, column.name))
        for column in brief.__table__.columns
    }


def _review_hash(review: dict[str, Any]) -> str:
    encoded = json.dumps(
        review, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _latest_draft_brief(db: Session, project_id: uuid.UUID, *, lock: bool = False) -> Brief | None:
    statement = (
        select(Brief)
        .where(Brief.project_id == project_id, Brief.status == "draft")
        .order_by(Brief.created_at.desc(), Brief.id.desc())
        .limit(1)
    )
    if lock:
        statement = statement.with_for_update()
    return db.scalar(statement)


@router.post("/projects/{project_id}/client-invitations", status_code=201)
def create_client_invitation(
    project_id: uuid.UUID,
    payload: ClientInvitationCreate,
    db: DbSession,
    user: CurrentUser,
    response: Response,
) -> dict[str, Any]:
    _no_store(response)
    project = require_project_permission(
        db, project_id, user, Permission.PROJECT_UPDATE
    )
    token = secrets.token_urlsafe(32)
    invitation = ClientInvitation(
        workspace_id=project.workspace_id,
        project_id=project.id,
        token_hash=hashlib.sha256(token.encode("utf-8")).hexdigest(),
        recipient_email=payload.recipient_email,
        created_by_id=user.id,
        expires_at=datetime.now(timezone.utc)
        + timedelta(days=payload.expires_in_days),
    )
    db.add(invitation)
    db.flush()
    record_event(
        db,
        workspace_id=project.workspace_id,
        project_id=project.id,
        action="created",
        entity_type="client_invitation",
        entity_id=invitation.id,
        actor_user_id=user.id,
        new_value={"expires_at": invitation.expires_at.isoformat()},
    )
    db.commit()
    return {**_serialize_invitation(invitation), "token": token}


@router.get("/projects/{project_id}/client-invitations")
def list_client_invitations(
    project_id: uuid.UUID, db: DbSession, user: CurrentUser, response: Response
) -> dict[str, Any]:
    _no_store(response)
    require_project_permission(db, project_id, user, Permission.PROJECT_READ)
    invitations = list(
        db.scalars(
            select(ClientInvitation)
            .where(ClientInvitation.project_id == project_id)
            .order_by(ClientInvitation.created_at.desc(), ClientInvitation.id.desc())
        ).all()
    )
    return {"items": [_serialize_invitation(item) for item in invitations]}


@router.post(
    "/projects/{project_id}/client-invitations/{invitation_id}/revoke"
)
def revoke_client_invitation(
    project_id: uuid.UUID,
    invitation_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
) -> dict[str, Any]:
    project = require_project_permission(
        db, project_id, user, Permission.PROJECT_UPDATE
    )
    invitation = db.scalar(
        select(ClientInvitation)
        .where(
            ClientInvitation.id == invitation_id,
            ClientInvitation.project_id == project.id,
        )
        .with_for_update()
    )
    if invitation is None:
        raise HTTPException(status_code=404, detail="Client invitation not found.")
    if invitation.revoked_at is None:
        invitation.revoked_at = datetime.now(timezone.utc)
        record_event(
            db,
            workspace_id=project.workspace_id,
            project_id=project.id,
            action="revoked",
            entity_type="client_invitation",
            entity_id=invitation.id,
            actor_user_id=user.id,
        )
        db.commit()
    return _serialize_invitation(invitation)


@router.get("/client-portal/{token}")
def get_client_portal(
    token: str, db: DbSession, response: Response
) -> dict[str, Any]:
    _no_store(response)
    invitation = _active_invitation(db, token)
    _consume_public_request(db, invitation.id)
    invitation = _active_invitation(db, token, lock=True)
    project = db.get(Project, invitation.project_id)
    if project is None:
        raise HTTPException(status_code=404, detail=_INVALID_INVITATION)
    questions = list(
        db.scalars(
            select(ClarificationQuestion)
            .where(
                ClarificationQuestion.project_id == project.id,
                ClarificationQuestion.status.in_(_ACTIVE_CLIENT_STATUSES),
            )
            .order_by(ClarificationQuestion.created_at, ClarificationQuestion.id)
        ).all()
    )
    brief = _latest_draft_brief(db, project.id)
    brief_review = None
    if brief is not None:
        brief_review = _client_review_from_snapshot(_brief_snapshot(brief))
        brief_review["content_sha256"] = _review_hash(brief_review)
    return {
        "project_name": project.name,
        "client_label": project.client_label,
        "expires_at": _utc(invitation.expires_at).isoformat(),
        "brief_review": brief_review,
        "questions": [
            {
                "id": str(question.id),
                "question": question.question,
                "why_clarification": question.why_clarification,
                "impact_if_unanswered": question.impact_if_unanswered,
                "suggested_format": question.suggested_format,
                "priority": question.priority,
                "answer_options": question.answer_options or [],
            }
            for question in questions
        ],
    }


@router.post("/client-portal/{token}/brief-decision", status_code=201)
def submit_client_portal_brief_decision(
    token: str,
    payload: ClientPortalBriefDecision,
    db: DbSession,
    response: Response,
) -> dict[str, Any]:
    _no_store(response)
    invitation = _active_invitation(db, token)
    _consume_public_request(db, invitation.id)
    invitation = _active_invitation(db, token, lock=True)
    brief = _latest_draft_brief(db, invitation.project_id, lock=True)
    if brief is None or brief.id != payload.brief_id:
        raise HTTPException(
            status_code=409,
            detail="This brief is no longer available for client review.",
        )

    snapshot = _brief_snapshot(brief)
    review = _client_review_from_snapshot(snapshot)
    current_hash = _review_hash(review)
    if current_hash != payload.content_sha256:
        raise HTTPException(
            status_code=409,
            detail="The brief changed after you opened it. Reload the page before responding.",
        )
    if not review["sections"]:
        raise HTTPException(
            status_code=409,
            detail="The project team has not prepared a brief for client review.",
        )

    previous_decisions = db.scalars(
        select(BriefDecision).where(
            BriefDecision.brief_id == brief.id,
            BriefDecision.entity_type == "client_invitation",
            BriefDecision.entity_id == invitation.id,
        )
    ).all()
    for previous in previous_decisions:
        version = db.get(BriefVersion, previous.version_id) if previous.version_id else None
        if (
            version is not None
            and _review_hash(_client_review_from_snapshot(version.snapshot or {}))
            == current_hash
        ):
            raise HTTPException(
                status_code=409,
                detail="A response has already been recorded for this version of the brief.",
            )

    last_version = db.scalar(
        select(BriefVersion)
        .where(BriefVersion.brief_id == brief.id)
        .order_by(BriefVersion.version_number.desc())
        .limit(1)
        .with_for_update()
    )
    version_number = (last_version.version_number if last_version else 0) + 1
    version = BriefVersion(
        brief_id=brief.id,
        version_number=version_number,
        status="client_reviewed",
        label="Client review",
        snapshot=snapshot,
        reason=payload.reason.strip() or None,
        created_by_id=None,
    )
    db.add(version)
    db.flush()

    action = (
        "client_approved"
        if payload.action == "approve"
        else "client_changes_requested"
    )
    db.add(
        BriefDecision(
            brief_id=brief.id,
            actor_user_id=None,
            version_id=version.id,
            version_number=version_number,
            from_status=brief.status,
            to_status=brief.status,
            action=action,
            entity_type="client_invitation",
            entity_id=invitation.id,
            reason=payload.reason.strip() or None,
        )
    )
    record_event(
        db,
        workspace_id=invitation.workspace_id,
        project_id=invitation.project_id,
        action=action,
        entity_type="client_invitation",
        entity_id=invitation.id,
        new_value={
            "brief_id": str(brief.id),
            "version_id": str(version.id),
            "version_number": version_number,
            "content_sha256": current_hash,
        },
        reason=payload.reason.strip() or None,
    )
    db.commit()
    return {
        "decision": action,
        "version_id": str(version.id),
        "version_number": version_number,
    }


@router.post("/client-portal/{token}/responses", status_code=201)
def submit_client_portal_response(
    token: str,
    payload: ClientPortalQuestionResponse,
    db: DbSession,
    response: Response,
) -> dict[str, bool]:
    _no_store(response)
    invitation = _active_invitation(db, token)
    _consume_public_request(db, invitation.id)
    invitation = _active_invitation(db, token, lock=True)
    question = db.scalar(
        select(ClarificationQuestion)
        .where(
            ClarificationQuestion.id == payload.question_id,
            ClarificationQuestion.project_id == invitation.project_id,
        )
        .with_for_update()
    )
    if question is None:
        raise HTTPException(status_code=404, detail="Client question not found.")
    try:
        record_response(
            db,
            question,
            user=None,
            text=payload.text,
            response_state=payload.response_state,
            source_metadata={
                "channel": "client_portal",
                "invitation_id": str(invitation.id),
            },
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    record_event(
        db,
        workspace_id=invitation.workspace_id,
        project_id=invitation.project_id,
        action="question_answered",
        entity_type="client_invitation",
        entity_id=invitation.id,
        new_value={"question_id": str(question.id)},
    )
    db.commit()
    return {"received": True}


@router.post("/client-portal/{token}/messages", status_code=201)
def submit_client_portal_message(
    token: str,
    payload: ClientPortalMessage,
    db: DbSession,
    response: Response,
) -> dict[str, bool]:
    _no_store(response)
    invitation = _active_invitation(db, token)
    _consume_public_request(db, invitation.id)
    invitation = _active_invitation(db, token, lock=True)
    text = payload.text.strip()
    if len(text) < 20:
        raise HTTPException(
            status_code=422, detail="A message must be at least 20 characters."
        )
    source = ClientRequest(
        workspace_id=invitation.workspace_id,
        project_id=invitation.project_id,
        created_by_id=None,
        raw_content=text,
        content_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        source=SourceType.CLIENT_REPLY.value,
        label="Client portal message",
        source_metadata={
            "channel": "client_portal",
            "invitation_id": str(invitation.id),
        },
    )
    db.add(source)
    db.flush()
    record_event(
        db,
        workspace_id=invitation.workspace_id,
        project_id=invitation.project_id,
        action="message_received",
        entity_type="client_invitation",
        entity_id=invitation.id,
        new_value={"source_id": str(source.id), "characters": len(text)},
    )
    db.commit()
    return {"received": True}
