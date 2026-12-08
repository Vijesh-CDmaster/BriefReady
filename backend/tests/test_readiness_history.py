"""Readiness history persistence, idempotency, authorization, and immutability."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.csrf import CSRF_HEADER_NAME
from app.models.brief import Brief, BriefVersion
from app.models.readiness_history import (
    ReadinessHistory,
    ReadinessHistoryImmutableError,
)
from app.models.project import Project
from app.modules.briefs.service import generate_brief, record_readiness_history
from tests.factories import (
    make_client_request,
    make_project,
    make_user,
    make_workspace,
)


def _create_project(api_client: TestClient, email: str = "history@example.com") -> tuple[dict, dict]:
    registered = api_client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "correct horse battery",
            "display_name": "History Owner",
        },
    )
    assert registered.status_code == 201, registered.text
    auth = registered.json()
    project = api_client.post(
        f"/api/v1/workspaces/{auth['workspace']['id']}/projects",
        json={"name": "History project", "project_type": "website"},
        headers={CSRF_HEADER_NAME: auth["csrf_token"]},
    )
    assert project.status_code == 201, project.text
    return auth, project.json()


def test_brief_generation_persists_initial_readiness_history(api_client: TestClient) -> None:
    auth, project = _create_project(api_client)
    headers = {CSRF_HEADER_NAME: auth["csrf_token"]}
    source = api_client.post(
        f"/api/v1/projects/{project['id']}/sources",
        json={
            "raw_text": "Build a bakery storefront with online checkout and delivery details.",
            "label": "Initial request",
        },
        headers=headers,
    )
    assert source.status_code == 201, source.text

    generated = api_client.post(
        f"/api/v1/projects/{project['id']}/briefs",
        headers=headers,
    )
    assert generated.status_code == 201, generated.text

    history = api_client.get(
        f"/api/v1/projects/{project['id']}/readiness-history"
    )
    assert history.status_code == 200
    item = history.json()["items"][0]
    assert item["brief_id"] == generated.json()["id"]
    assert item["trigger"] == "brief_generated"
    assert item["previous_score"] is None
    assert isinstance(item["new_score"], int)
    assert item["actor_user_id"] == auth["user"]["id"]
    assert item["actor_display_name"] == "History Owner"
    assert item["explanation"]


def test_readiness_history_is_idempotent_for_the_same_brief_and_trigger(
    db: Session,
) -> None:
    owner = make_user(db)
    workspace = make_workspace(db, owner)
    project = make_project(db, workspace, owner)
    brief = Brief(
        workspace_id=workspace.id,
        project_id=project.id,
        title="Project brief",
        status="draft",
        readiness_score=40,
    )
    db.add(brief)
    db.flush()

    first = record_readiness_history(
        db,
        project=project,
        brief=brief,
        previous_score=None,
        previous_breakdown=None,
        new_score=40,
        new_breakdown={"dimensions": {"requirement_coverage": 0.4}},
        trigger="brief_generated",
        actor_user_id=owner.id,
    )
    repeated = record_readiness_history(
        db,
        project=project,
        brief=brief,
        previous_score=10,
        previous_breakdown={"dimensions": {"requirement_coverage": 0.1}},
        new_score=10,
        new_breakdown={"dimensions": {"requirement_coverage": 0.1}},
        trigger="brief_generated",
        actor_user_id=owner.id,
    )

    assert repeated.id == first.id
    assert repeated.new_score == 40
    assert db.scalar(select(func.count()).select_from(ReadinessHistory)) == 1


def test_readiness_history_snapshot_cannot_be_mutated(db: Session) -> None:
    owner = make_user(db)
    workspace = make_workspace(db, owner)
    project = make_project(db, workspace, owner)
    history = record_readiness_history(
        db,
        project=project,
        brief=None,
        previous_score=None,
        previous_breakdown=None,
        new_score=55,
        new_breakdown={"dimensions": {"requirement_coverage": 0.55}},
        trigger="test_snapshot",
        actor_user_id=owner.id,
    )
    history_id = history.id
    db.commit()
    history = db.get(ReadinessHistory, history_id)
    assert history is not None

    history.new_score = 20
    with pytest.raises(ReadinessHistoryImmutableError):
        db.flush()
    db.rollback()

    persisted = db.get(ReadinessHistory, history_id)
    assert persisted is not None
    assert persisted.new_score == 55


def test_history_write_failure_rolls_back_brief_generation(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = make_user(db)
    workspace = make_workspace(db, owner)
    project = make_project(db, workspace, owner)
    source = make_client_request(db, workspace, owner, project)

    def fail_history_write(*_args, **_kwargs):
        raise RuntimeError("history persistence failed")

    monkeypatch.setattr(
        "app.modules.briefs.service.record_readiness_history", fail_history_write
    )
    with pytest.raises(RuntimeError, match="history persistence failed"):
        generate_brief(
            db,
            project=project,
            analysis_run_id=None,
            source=source,
            user_id=owner.id,
        )

    db.rollback()
    assert db.scalar(select(func.count()).select_from(Brief)) == 0


def test_history_api_is_project_authorized_and_ordered(
    api_client: TestClient, db: Session
) -> None:
    auth, project_data = _create_project(api_client, "history-owner@example.com")
    owner_id = auth["user"]["id"]
    project_id = project_data["id"]
    project = db.get(Project, uuid.UUID(project_id))
    assert project is not None
    first_brief = Brief(
        workspace_id=project.workspace_id,
        project_id=project.id,
        title="Historical brief",
        status="draft",
    )
    db.add(first_brief)
    db.flush()
    db.add(
        BriefVersion(
            brief_id=first_brief.id,
            version_number=3,
            status="draft",
        )
    )
    old = ReadinessHistory(
        workspace_id=project.workspace_id,
        project_id=project.id,
        brief_id=first_brief.id,
        previous_score=None,
        new_score=20,
        previous_breakdown=None,
        new_breakdown={"dimensions": {"requirement_coverage": 0.2}},
        trigger="brief_generated",
        actor_user_id=uuid.UUID(owner_id),
        recorded_at=datetime.now(timezone.utc) - timedelta(days=1),
    )
    new = ReadinessHistory(
        workspace_id=project.workspace_id,
        project_id=project.id,
        previous_score=20,
        new_score=45,
        previous_breakdown={"dimensions": {"requirement_coverage": 0.2}},
        new_breakdown={"dimensions": {"requirement_coverage": 0.45}},
        trigger="scope_change_accepted",
        actor_user_id=uuid.UUID(owner_id),
        recorded_at=datetime.now(timezone.utc),
    )
    db.add_all([old, new])
    db.commit()

    response = api_client.get(
        f"/api/v1/projects/{project_id}/readiness-history"
    )
    assert response.status_code == 200
    items = response.json()["items"]
    assert [item["trigger"] for item in items] == [
        "scope_change_accepted",
        "brief_generated",
    ]
    assert items[1]["brief_version_number"] == 3
    assert items[1]["actor_display_name"] == "History Owner"

    api_client.cookies.clear()
    other = api_client.post(
        "/api/v1/auth/register",
        json={
            "email": "other-history@example.com",
            "password": "correct horse battery",
            "display_name": "Other User",
        },
    )
    assert other.status_code == 201
    forbidden = api_client.get(
        f"/api/v1/projects/{project_id}/readiness-history"
    )
    assert forbidden.status_code == 404
