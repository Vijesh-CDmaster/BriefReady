"""Verify the schema, database constraints and evidence-immutability guards."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    AuditEventImmutableError,
    ClientRequest,
    EvidenceImmutableError,
    MembershipRole,
    ProjectStatus,
)
from app.modules.audit.service import record_event
from tests.factories import (
    add_member,
    make_client_request,
    make_project,
    make_user,
    make_workspace,
)

EXPECTED_TABLES = {
    "alembic_version",
    "auth_sessions",
    "client_requests",
    "projects",
    "users",
    "workspace_members",
    "workspaces",
}


def test_all_tables_and_naming_conventions(db: Session) -> None:
    tables = set(inspect(db.get_bind()).get_table_names())
    assert EXPECTED_TABLES - {"alembic_version"} <= tables

    inspector = inspect(db.get_bind())
    for table in (
        "users",
        "workspaces",
        "workspace_members",
        "projects",
        "client_requests",
        "auth_sessions",
    ):
        assert inspector.get_pk_constraint(table)["name"].startswith("pk_")


def test_project_status_check_constraint(db: Session) -> None:
    owner = make_user(db)
    workspace = make_workspace(db, owner)
    db.commit()

    with pytest.raises(IntegrityError):
        make_project(db, workspace, owner, status="not_a_status")  # type: ignore[arg-type]
    db.rollback()

    project = make_project(db, workspace, owner, status=ProjectStatus.ANALYZING)
    assert project.status == "analyzing"


def test_membership_role_check_constraint(db: Session) -> None:
    owner = make_user(db)
    workspace = make_workspace(db, owner)
    db.commit()

    with pytest.raises(IntegrityError):
        add_member(db, workspace, owner, role="superuser")  # type: ignore[arg-type]
    db.rollback()

    member = add_member(db, workspace, owner, role=MembershipRole.OWNER)
    assert member.role == "owner"


def test_one_membership_per_user_and_workspace(db: Session) -> None:
    owner = make_user(db)
    workspace = make_workspace(db, owner)
    add_member(db, workspace, owner, MembershipRole.OWNER)

    with pytest.raises(IntegrityError):
        add_member(db, workspace, owner, MembershipRole.MEMBER)
    db.rollback()


def test_duplicate_email_is_rejected(db: Session) -> None:
    make_user(db, email="dup@example.com")
    with pytest.raises(IntegrityError):
        make_user(db, email="dup@example.com")
    db.rollback()


def test_client_request_sha256_length_constraint(db: Session) -> None:
    owner = make_user(db)
    workspace = make_workspace(db, owner)

    with pytest.raises(IntegrityError):
        db.add(
            ClientRequest(
                workspace_id=workspace.id,
                created_by_id=owner.id,
                raw_content="evidence",
                content_sha256="too-short",
            )
        )
        db.flush()
    db.rollback()


def test_evidence_fields_cannot_be_updated(db: Session) -> None:
    owner = make_user(db)
    workspace = make_workspace(db, owner)
    request = make_client_request(db, workspace, owner)
    db.commit()

    request.raw_content = "tampered"
    with pytest.raises(EvidenceImmutableError):
        db.flush()
    db.rollback()


def test_evidence_cannot_be_hard_deleted(db: Session) -> None:
    owner = make_user(db)
    workspace = make_workspace(db, owner)
    request = make_client_request(db, workspace, owner)
    db.commit()

    db.delete(request)
    with pytest.raises(EvidenceImmutableError):
        db.flush()
    db.rollback()


def test_evidence_soft_delete_and_metadata_update_allowed(db: Session) -> None:
    owner = make_user(db)
    workspace = make_workspace(db, owner)
    project = make_project(db, workspace, owner)
    request = make_client_request(db, workspace, owner, project)
    db.commit()

    request.project_id = None
    request.deleted_at = request.created_at
    db.commit()

    stored = db.get(ClientRequest, request.id)
    assert stored is not None
    assert stored.raw_content.startswith("We need")
    assert stored.deleted_at is not None


def test_evidence_cannot_be_moved_to_another_workspace(db: Session) -> None:
    owner = make_user(db)
    workspace = make_workspace(db, owner)
    other = make_workspace(db, owner, name="Other", slug="other")
    request = make_client_request(db, workspace, owner)
    db.commit()

    request.workspace_id = other.id
    with pytest.raises(EvidenceImmutableError):
        db.flush()
    db.rollback()


def test_request_cannot_reference_a_project_in_another_workspace(db: Session) -> None:
    owner = make_user(db)
    workspace = make_workspace(db, owner)
    other = make_workspace(db, owner, name="Other", slug="other")
    foreign_project = make_project(db, other, owner, name="Foreign")
    db.commit()

    with pytest.raises(IntegrityError):
        db.add(
            ClientRequest(
                workspace_id=workspace.id,
                project_id=foreign_project.id,
                created_by_id=owner.id,
                raw_content="cross workspace link attempt",
                content_sha256="a" * 64,
            )
        )
        db.flush()
    db.rollback()


def test_audit_events_are_append_only(db: Session) -> None:
    owner = make_user(db)
    workspace = make_workspace(db, owner)
    project = make_project(db, workspace, owner)
    event = record_event(
        db,
        workspace_id=workspace.id,
        project_id=project.id,
        action="created",
        entity_type="project",
        entity_id=project.id,
        actor_user_id=owner.id,
    )
    db.commit()

    event.action = "edited"
    with pytest.raises(AuditEventImmutableError):
        db.flush()
    db.rollback()

    stored = db.get(type(event), event.id)
    assert stored is not None
    db.delete(stored)
    with pytest.raises(AuditEventImmutableError):
        db.flush()
    db.rollback()


def test_foreign_keys_enforced_for_membership(db: Session) -> None:
    owner = make_user(db)
    workspace = make_workspace(db, owner)

    with pytest.raises(IntegrityError):
        add_member(db, workspace, owner, MembershipRole.VIEWER)
        db.add(
            type(workspace)(
                name="Orphan",
                slug=f"orphan-{uuid.uuid4().hex[:8]}",
                created_by_id=uuid.uuid4(),
            )
        )
        db.flush()
    db.rollback()


def test_pagination_indexes_exist(db: Session) -> None:
    inspector = inspect(db.get_bind())
    project_indexes = {index["name"] for index in inspector.get_indexes("projects")}
    request_indexes = {
        index["name"] for index in inspector.get_indexes("client_requests")
    }

    assert "ix_projects_workspace_id_created_at_id" in project_indexes
    assert "ix_projects_workspace_id_status" in project_indexes
    assert "ix_client_requests_workspace_id_created_at_id" in request_indexes
    assert "ix_client_requests_project_id_created_at_id" in request_indexes


def test_sqlite_session_is_usable_for_queries(db: Session) -> None:
    assert db.execute(text("SELECT 1")).scalar_one() == 1
