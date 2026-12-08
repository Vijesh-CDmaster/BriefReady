"""Scope-change decision idempotency and PostgreSQL locking behavior."""

from __future__ import annotations

import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.csrf import CSRF_HEADER_NAME
from app.core.errors import AppError
from app.models.analysis import Requirement
from app.models.audit_event import AuditEvent
from app.models.brief import Brief
from app.models.client_request import ClientRequest
from app.models.project import Project
from app.models.readiness_history import ReadinessHistory
from app.models.scope_change import ScopeChange
from app.models.user import User
from app.models.workspace import Workspace
from tests.factories import (
    add_member,
    make_client_request,
    make_project,
    make_user,
    make_workspace,
)


def _create_change_data(api_client: TestClient, db: Session) -> tuple[dict, Project, ClientRequest, Brief, ScopeChange]:
    registered = api_client.post(
        "/api/v1/auth/register",
        json={
            "email": "scope-change-owner@example.test",
            "password": "correct horse battery",
            "display_name": "Scope Owner",
        },
    )
    assert registered.status_code == 201
    auth = registered.json()
    project_response = api_client.post(
        f"/api/v1/workspaces/{auth['workspace']['id']}/projects",
        json={"name": "Scope project", "project_type": "website"},
        headers={CSRF_HEADER_NAME: auth["csrf_token"]},
    )
    assert project_response.status_code == 201
    project_id = uuid.UUID(project_response.json()["id"])
    project = db.get(Project, project_id)
    assert project is not None
    workspace = db.get(Workspace, project.workspace_id)
    owner = db.get(User, uuid.UUID(auth["user"]["id"]))
    assert workspace is not None
    assert owner is not None
    source = make_client_request(
        db,
        workspace,
        owner,
        project,
        content="Build a project page with secure account login and a private report.",
    )
    brief = Brief(
        workspace_id=project.workspace_id,
        project_id=project.id,
        title="Approved brief",
        functional_requirements=["Existing requirement"],
        status="approved",
        readiness_score=50,
        readiness_breakdown={"dimensions": {"requirement_coverage": 0.5}},
        created_by_id=uuid.UUID(auth["user"]["id"]),
    )
    db.add(brief)
    db.flush()
    change = ScopeChange(
        workspace_id=project.workspace_id,
        project_id=project.id,
        previous_brief_id=brief.id,
        new_source_id=source.id,
        change_category="added",
        new_value="The project must include a private report export.",
        evidence="The client requested a private report export.",
        fingerprint=f"scope-change-{uuid.uuid4().hex}",
    )
    db.add(change)
    db.commit()
    return auth, project, source, brief, change


def _assert_decision_outcome(
    factory: sessionmaker[Session],
    project_id: uuid.UUID,
    change_id: uuid.UUID,
    expected_requirement: str,
) -> None:
    with factory() as db:
        matching = list(
            db.scalars(
                select(Requirement).where(
                    Requirement.project_id == project_id,
                    Requirement.statement == expected_requirement,
                )
            ).all()
        )
        briefs = list(
            db.scalars(select(Brief).where(Brief.project_id == project_id)).all()
        )
        history = list(
            db.scalars(
                select(ReadinessHistory).where(
                    ReadinessHistory.scope_change_id == change_id,
                    ReadinessHistory.trigger == "scope_change_accepted",
                )
            ).all()
        )
        audits = list(
            db.scalars(
                select(AuditEvent).where(
                    AuditEvent.project_id == project_id,
                    AuditEvent.action == "scope_change_accepted",
                    AuditEvent.entity_id == change_id,
                )
            ).all()
        )
        assert len(matching) == 1
        assert len(briefs) == 2
        assert sum(brief.status == "approved" for brief in briefs) == 1
        assert sum(brief.status == "draft" for brief in briefs) == 1
        assert len(history) == 1
        assert len(audits) == 1


def test_scope_change_acceptance_is_not_applied_twice(
    api_client: TestClient, db: Session
) -> None:
    auth, project, _source, brief, change = _create_change_data(api_client, db)
    first = api_client.post(
        f"/api/v1/scope-changes/{change.id}/decide",
        json={"action": "accept"},
        headers={CSRF_HEADER_NAME: auth["csrf_token"]},
    )
    assert first.status_code == 200
    assert first.json()["review_status"] == "accepted"

    stale = api_client.post(
        f"/api/v1/scope-changes/{change.id}/decide",
        json={"action": "accept"},
        headers={CSRF_HEADER_NAME: auth["csrf_token"]},
    )
    assert stale.status_code == 409
    assert "already been accepted" in stale.json()["detail"]

    assert brief.status == "approved"
    assert brief.functional_requirements == ["Existing requirement"]
    _assert_decision_outcome(
        sessionmaker(bind=db.get_bind(), expire_on_commit=False),
        project.id,
        change.id,
        "The project must include a private report export.",
    )


def test_user_cannot_accept_another_users_scope_change(
    api_client: TestClient, db: Session
) -> None:
    from app.api.v1.endpoints.scope_diff import decide_scope_change

    _auth, _project, _source, _brief, change = _create_change_data(api_client, db)
    outsider = make_user(
        db, email=f"outsider-{uuid.uuid4().hex}@example.test", name="Outsider"
    )

    with pytest.raises(AppError) as error:
        decide_scope_change(change.id, {"action": "accept"}, db, outsider)

    assert error.value.status_code == 404
    assert change.review_status != "accepted"


def test_scope_change_filter_treats_sql_syntax_as_data(
    api_client: TestClient, db: Session
) -> None:
    _auth, project, _source, _brief, _change = _create_change_data(api_client, db)

    response = api_client.get(
        f"/api/v1/projects/{project.id}/scope-diff",
        params={"status": "pending' OR '1'='1"},
    )

    assert response.status_code == 200
    assert response.json()["items"] == []


@pytest.mark.skipif(
    not os.getenv("POSTGRES_TEST_DATABASE_URL"),
    reason="POSTGRES_TEST_DATABASE_URL is required for row-lock concurrency coverage.",
)
def test_concurrent_postgres_acceptance_creates_one_change_result() -> None:
    from sqlalchemy import create_engine
    from sqlalchemy.engine import make_url

    engine = create_engine(
        make_url(os.environ["POSTGRES_TEST_DATABASE_URL"]),
        connect_args={"connect_timeout": 5},
    )
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    project_id = uuid.uuid4()
    change_id = uuid.uuid4()
    user_id = uuid.uuid4()
    try:
        with factory() as db:
            owner = make_user(db, email=f"{user_id.hex}@example.test")
            workspace = make_workspace(
                db, owner, name="Concurrent workspace", slug=f"concurrent-{user_id.hex}"
            )
            add_member(db, workspace, owner)
            project = make_project(db, workspace, owner, name="Concurrent project")
            source = make_client_request(
                db,
                workspace,
                owner,
                project,
                content="Build a private project report with account access.",
            )
            brief = Brief(
                workspace_id=workspace.id,
                project_id=project.id,
                title="Approved brief",
                functional_requirements=["Existing"],
                status="approved",
                readiness_score=60,
                readiness_breakdown={"dimensions": {"requirement_coverage": 0.6}},
                created_by_id=owner.id,
            )
            db.add(brief)
            db.flush()
            change = ScopeChange(
                workspace_id=workspace.id,
                project_id=project.id,
                previous_brief_id=brief.id,
                new_source_id=source.id,
                change_category="added",
                new_value="Add a private report export.",
                evidence="The client requests a private report export.",
                fingerprint=f"scope-change-{uuid.uuid4().hex}",
            )
            db.add(change)
            db.commit()
            project_id = project.id
            change_id = change.id
            user_id = owner.id

        barrier = Barrier(2)

        def decide() -> int:
            from app.api.v1.endpoints.scope_diff import decide_scope_change

            with factory() as db:
                user = db.get(User, user_id)
                assert user is not None
                barrier.wait(timeout=10)
                try:
                    decide_scope_change(
                        change_id,
                        {"action": "accept"},
                        db,
                        user,
                    )
                    return 200
                except HTTPException as exc:
                    db.rollback()
                    return exc.status_code
                finally:
                    db.close()

        with ThreadPoolExecutor(max_workers=2) as executor:
            statuses = sorted(executor.map(lambda _index: decide(), range(2)))

        assert statuses == [200, 409]
        _assert_decision_outcome(
            factory,
            project_id,
            change_id,
            "Add a private report export.",
        )
    finally:
        engine.dispose()
