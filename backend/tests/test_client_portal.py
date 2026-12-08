"""Project-scoped client invitations and reply portal."""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.csrf import CSRF_HEADER_NAME
from app.models import (
    Brief,
    BriefDecision,
    BriefVersion,
    ClientInvitation,
    ClientRequest,
    ClarificationQuestion,
    ClarificationResponse,
    AuditEvent,
)


def _register(client: TestClient, email: str = "owner@example.com") -> dict:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "correct horse battery",
            "display_name": "Project Owner",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _project(client: TestClient, auth: dict) -> dict:
    response = client.post(
        f"/api/v1/workspaces/{auth['workspace']['id']}/projects",
        json={"name": "Client portal project", "project_type": "website"},
        headers={CSRF_HEADER_NAME: auth["csrf_token"]},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _question(db: Session, project: dict, status: str) -> ClarificationQuestion:
    question = ClarificationQuestion(
        workspace_id=uuid.UUID(project["workspace_id"]),
        project_id=uuid.UUID(project["id"]),
        question="Which payment provider should we use?",
        why_clarification="The choice affects implementation and fees.",
        impact_if_unanswered="Payment work cannot be finalized.",
        suggested_format="Provider name",
        priority="high",
        status=status,
    )
    db.add(question)
    db.commit()
    return question


def _brief(db: Session, project: dict) -> Brief:
    brief = Brief(
        workspace_id=uuid.UUID(project["workspace_id"]),
        project_id=uuid.UUID(project["id"]),
        title="Website brief",
        overview="A public website for the customer.",
        business_objective="Increase qualified inquiries.",
        confirmed_deliverables=["Responsive landing page"],
        functional_requirements=["Contact form sends an email"],
        validation={"internal_warning": "Do not expose"},
        generation_meta={"engine": "internal"},
    )
    db.add(brief)
    db.commit()
    return brief


def _create_invitation(client: TestClient, auth: dict, project: dict) -> dict:
    response = client.post(
        f"/api/v1/projects/{project['id']}/client-invitations",
        json={"recipient_email": "Client@Example.com", "expires_in_days": 14},
        headers={CSRF_HEADER_NAME: auth["csrf_token"]},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_invitation_token_is_hashed_and_portal_only_shows_client_questions(
    api_client: TestClient, db: Session
) -> None:
    auth = _register(api_client)
    project = _project(api_client, auth)
    pending = _question(db, project, "pending_client")
    _question(db, project, "draft")

    invitation = _create_invitation(api_client, auth, project)
    token = invitation["token"]
    stored = db.get(ClientInvitation, uuid.UUID(invitation["id"]))
    assert stored is not None
    assert stored.token_hash == hashlib.sha256(token.encode()).hexdigest()
    assert stored.token_hash != token
    assert invitation["recipient_email"] == "client@example.com"
    invite_audit = db.scalar(
        select(AuditEvent).where(
            AuditEvent.entity_type == "client_invitation",
            AuditEvent.entity_id == uuid.UUID(invitation["id"]),
            AuditEvent.action == "created",
        )
    )
    assert invite_audit is not None
    assert "recipient_email" not in (invite_audit.new_value or {})

    listing = api_client.get(
        f"/api/v1/projects/{project['id']}/client-invitations"
    )
    assert listing.status_code == 200
    assert "token" not in listing.json()["items"][0]

    api_client.cookies.clear()
    portal = api_client.get(f"/api/v1/client-portal/{token}")
    assert portal.status_code == 200
    assert portal.headers["cache-control"] == "no-store"
    assert portal.headers["referrer-policy"] == "no-referrer"
    body = portal.json()
    assert body["project_name"] == project["name"]
    assert [item["id"] for item in body["questions"]] == [str(pending.id)]
    assert "raw_content" not in body
    assert "history" not in body


def test_client_decision_is_versioned_audited_and_does_not_approve_internally(
    api_client: TestClient, db: Session
) -> None:
    auth = _register(api_client)
    project = _project(api_client, auth)
    brief = _brief(db, project)
    invitation = _create_invitation(api_client, auth, project)
    api_client.cookies.clear()

    portal = api_client.get(f"/api/v1/client-portal/{invitation['token']}")
    assert portal.status_code == 200
    review = portal.json()["brief_review"]
    assert review["brief_id"] == str(brief.id)
    assert review["title"] == brief.title
    assert review["sections"][0] == {
        "title": "Overview",
        "items": ["A public website for the customer."],
    }
    assert "internal_warning" not in portal.text
    assert "generation_meta" not in portal.text

    decision = api_client.post(
        f"/api/v1/client-portal/{invitation['token']}/brief-decision",
        json={
            "brief_id": review["brief_id"],
            "content_sha256": review["content_sha256"],
            "action": "approve",
            "reason": "The listed project scope is accurate.",
        },
    )
    assert decision.status_code == 201, decision.text
    body = decision.json()
    assert body["decision"] == "client_approved"
    assert body["version_number"] == 1

    db.refresh(brief)
    assert brief.status == "draft"
    version = db.get(BriefVersion, uuid.UUID(body["version_id"]))
    assert version is not None
    assert version.status == "client_reviewed"
    assert version.snapshot["overview"] == "A public website for the customer."
    saved_decision = db.scalar(
        select(BriefDecision).where(BriefDecision.version_id == version.id)
    )
    assert saved_decision is not None
    assert saved_decision.actor_user_id is None
    assert saved_decision.action == "client_approved"
    assert saved_decision.entity_id == uuid.UUID(invitation["id"])
    assert saved_decision.from_status == saved_decision.to_status == "draft"
    event = db.scalar(
        select(AuditEvent).where(
            AuditEvent.entity_type == "client_invitation",
            AuditEvent.entity_id == uuid.UUID(invitation["id"]),
            AuditEvent.action == "client_approved",
        )
    )
    assert event is not None
    assert event.new_value["content_sha256"] == review["content_sha256"]

    replay = api_client.post(
        f"/api/v1/client-portal/{invitation['token']}/brief-decision",
        json={
            "brief_id": review["brief_id"],
            "content_sha256": review["content_sha256"],
            "action": "approve",
        },
    )
    assert replay.status_code == 409
    assert len(
        db.scalars(
            select(BriefDecision).where(
                BriefDecision.entity_id == uuid.UUID(invitation["id"])
            )
        ).all()
    ) == 1


def test_client_decision_rejects_stale_brief_and_unexplained_change_request(
    api_client: TestClient, db: Session
) -> None:
    auth = _register(api_client)
    project = _project(api_client, auth)
    brief = _brief(db, project)
    invitation = _create_invitation(api_client, auth, project)
    api_client.cookies.clear()

    review = api_client.get(
        f"/api/v1/client-portal/{invitation['token']}"
    ).json()["brief_review"]
    brief.overview = "The internal team updated this scope after the page loaded."
    db.commit()

    stale = api_client.post(
        f"/api/v1/client-portal/{invitation['token']}/brief-decision",
        json={
            "brief_id": review["brief_id"],
            "content_sha256": review["content_sha256"],
            "action": "approve",
        },
    )
    assert stale.status_code == 409
    assert db.scalar(select(BriefDecision)) is None
    assert db.scalar(select(BriefVersion)) is None

    current_review = api_client.get(
        f"/api/v1/client-portal/{invitation['token']}"
    ).json()["brief_review"]
    invalid = api_client.post(
        f"/api/v1/client-portal/{invitation['token']}/brief-decision",
        json={
            "brief_id": current_review["brief_id"],
            "content_sha256": current_review["content_sha256"],
            "action": "request_changes",
            "reason": "Fix it",
        },
    )
    assert invalid.status_code == 422

    changes = api_client.post(
        f"/api/v1/client-portal/{invitation['token']}/brief-decision",
        json={
            "brief_id": current_review["brief_id"],
            "content_sha256": current_review["content_sha256"],
            "action": "request_changes",
            "reason": "Please include the agreed contact form behavior.",
        },
    )
    assert changes.status_code == 201, changes.text
    assert changes.json()["decision"] == "client_changes_requested"
    db.refresh(brief)
    assert brief.status == "draft"


def test_public_answer_is_immutable_evidence_and_updates_clarification(
    api_client: TestClient, db: Session
) -> None:
    auth = _register(api_client)
    project = _project(api_client, auth)
    question = _question(db, project, "pending_client")
    invitation = _create_invitation(api_client, auth, project)
    api_client.cookies.clear()

    text = "Please use the AcmePay provider because it is already approved by finance."
    response = api_client.post(
        f"/api/v1/client-portal/{invitation['token']}/responses",
        json={
            "question_id": str(question.id),
            "text": text,
            "response_state": "answered",
        },
    )
    assert response.status_code == 201, response.text
    assert response.json() == {"received": True}

    db.refresh(question)
    assert question.status == "answered"
    assert question.replied_by_id is None
    stored_response = db.scalar(
        select(ClarificationResponse).where(
            ClarificationResponse.question_id == question.id
        )
    )
    assert stored_response is not None
    assert stored_response.answered_by_id is None
    source = db.get(ClientRequest, stored_response.source_request_id)
    assert source is not None
    assert source.raw_content == text
    assert source.content_sha256 == hashlib.sha256(text.encode()).hexdigest()
    assert source.source_metadata == {
        "channel": "client_portal",
        "invitation_id": invitation["id"],
    }
    replay = api_client.post(
        f"/api/v1/client-portal/{invitation['token']}/responses",
        json={
            "question_id": str(question.id),
            "text": "A second response must not overwrite the accepted client reply.",
            "response_state": "answered",
        },
    )
    assert replay.status_code == 409
    assert db.scalar(
        select(ClarificationResponse).where(
            ClarificationResponse.question_id == question.id
        )
    ) == stored_response


def test_client_can_record_unknown_answer_without_fabricating_text(
    api_client: TestClient, db: Session
) -> None:
    auth = _register(api_client)
    project = _project(api_client, auth)
    question = _question(db, project, "pending_client")
    invitation = _create_invitation(api_client, auth, project)
    api_client.cookies.clear()

    response = api_client.post(
        f"/api/v1/client-portal/{invitation['token']}/responses",
        json={
            "question_id": str(question.id),
            "text": "",
            "response_state": "unknown",
        },
    )
    assert response.status_code == 201, response.text
    db.refresh(question)
    assert question.response_state == "unknown"
    stored = db.scalar(
        select(ClarificationResponse).where(
            ClarificationResponse.question_id == question.id
        )
    )
    assert stored is not None
    source = db.get(ClientRequest, stored.source_request_id)
    assert source is not None
    assert source.raw_content == "The client indicated that they do not know the answer."


def test_public_message_is_saved_as_client_reply_source(
    api_client: TestClient, db: Session
) -> None:
    auth = _register(api_client)
    project = _project(api_client, auth)
    invitation = _create_invitation(api_client, auth, project)
    api_client.cookies.clear()
    message = "We also want the checkout to support our existing loyalty program."

    response = api_client.post(
        f"/api/v1/client-portal/{invitation['token']}/messages",
        json={"text": message},
    )
    assert response.status_code == 201, response.text
    source = db.scalar(
        select(ClientRequest).where(
            ClientRequest.project_id == uuid.UUID(project["id"])
        )
    )
    assert source is not None
    assert source.source == "client_reply"
    assert source.raw_content == message
    assert source.created_by_id is None
    assert source.source_metadata["channel"] == "client_portal"


def test_invitation_is_revocable_and_expiration_is_enforced(
    api_client: TestClient, db: Session
) -> None:
    auth = _register(api_client)
    project = _project(api_client, auth)
    invitation = _create_invitation(api_client, auth, project)

    revoke = api_client.post(
        f"/api/v1/projects/{project['id']}/client-invitations/"
        f"{invitation['id']}/revoke",
        headers={CSRF_HEADER_NAME: auth["csrf_token"]},
    )
    assert revoke.status_code == 200
    api_client.cookies.clear()
    revoked = api_client.get(
        f"/api/v1/client-portal/{invitation['token']}"
    )
    assert revoked.status_code == 404
    assert revoked.headers["cache-control"] == "no-store"
    assert revoked.headers["referrer-policy"] == "no-referrer"

    api_client.cookies.clear()
    auth = _register(api_client, "second-owner@example.com")
    project = _project(api_client, auth)
    invitation = _create_invitation(api_client, auth, project)
    stored = db.get(ClientInvitation, uuid.UUID(invitation["id"]))
    assert stored is not None
    stored.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db.commit()
    api_client.cookies.clear()

    expired = api_client.get(
        f"/api/v1/client-portal/{invitation['token']}"
    )
    assert expired.status_code == 404


def test_public_portal_enforces_persistent_invitation_request_limit(
    api_client: TestClient, db: Session
) -> None:
    auth = _register(api_client)
    project = _project(api_client, auth)
    invitation = _create_invitation(api_client, auth, project)
    stored = db.get(ClientInvitation, uuid.UUID(invitation["id"]))
    assert stored is not None
    stored.request_window_started_at = datetime.now(timezone.utc)
    stored.request_count = 120
    db.commit()
    api_client.cookies.clear()

    limited = api_client.get(f"/api/v1/client-portal/{invitation['token']}")
    assert limited.status_code == 429
    assert int(limited.headers["retry-after"]) > 0
    assert limited.headers["cache-control"] == "no-store"

    db.refresh(stored)
    assert stored.request_count == 120


def test_public_portal_resets_request_limit_after_window(
    api_client: TestClient, db: Session
) -> None:
    auth = _register(api_client)
    project = _project(api_client, auth)
    invitation = _create_invitation(api_client, auth, project)
    stored = db.get(ClientInvitation, uuid.UUID(invitation["id"]))
    assert stored is not None
    stored.request_window_started_at = datetime.now(timezone.utc) - timedelta(hours=2)
    stored.request_count = 120
    db.commit()
    api_client.cookies.clear()

    allowed = api_client.get(f"/api/v1/client-portal/{invitation['token']}")
    assert allowed.status_code == 200
    db.refresh(stored)
    assert stored.request_count == 1


def test_client_cannot_answer_question_from_another_project(
    api_client: TestClient, db: Session
) -> None:
    auth = _register(api_client)
    first_project = _project(api_client, auth)
    question = _question(db, first_project, "pending_client")
    second_project_response = api_client.post(
        f"/api/v1/workspaces/{auth['workspace']['id']}/projects",
        json={"name": "Different project", "project_type": "website"},
        headers={CSRF_HEADER_NAME: auth["csrf_token"]},
    )
    assert second_project_response.status_code == 201
    second_invitation = _create_invitation(
        api_client, auth, second_project_response.json()
    )
    api_client.cookies.clear()

    response = api_client.post(
        f"/api/v1/client-portal/{second_invitation['token']}/responses",
        json={
            "question_id": str(question.id),
            "text": "This answer must not be attached to a different project.",
            "response_state": "answered",
        },
    )
    assert response.status_code == 404
