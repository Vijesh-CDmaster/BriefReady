"""Server-side workspace permission enforcement."""

from __future__ import annotations

import uuid

import pytest
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import MembershipRole
from app.modules.workspaces.permissions import (
    ROLE_PERMISSIONS,
    Permission,
    ensure_workspace_permission,
    has_permission,
)
from tests.factories import add_member, make_user, make_workspace


def test_role_matrix() -> None:
    assert has_permission(MembershipRole.OWNER, Permission.WORKSPACE_DELETE)
    assert has_permission(MembershipRole.ADMIN, Permission.MEMBER_MANAGE)
    assert not has_permission(MembershipRole.ADMIN, Permission.WORKSPACE_DELETE)
    assert has_permission(MembershipRole.MEMBER, Permission.PROJECT_CREATE)
    assert not has_permission(MembershipRole.MEMBER, Permission.MEMBER_MANAGE)
    assert has_permission(MembershipRole.VIEWER, Permission.PROJECT_READ)
    assert not has_permission(MembershipRole.VIEWER, Permission.CLIENT_REQUEST_CREATE)
    assert ROLE_PERMISSIONS[MembershipRole.OWNER] == frozenset(Permission)


def test_member_is_authorised_and_returns_membership(db: Session) -> None:
    owner = make_user(db)
    workspace = make_workspace(db, owner)
    member = add_member(db, workspace, owner, MembershipRole.MEMBER)

    result = ensure_workspace_permission(
        db, workspace.id, owner.id, Permission.PROJECT_CREATE
    )
    assert result.id == member.id


def test_viewer_cannot_mutate(db: Session) -> None:
    owner = make_user(db)
    workspace = make_workspace(db, owner)
    add_member(db, workspace, owner, MembershipRole.VIEWER)

    with pytest.raises(HTTPException) as exc:
        ensure_workspace_permission(db, workspace.id, owner.id, Permission.PROJECT_CREATE)
    assert exc.value.status_code == 403


def test_non_member_gets_403_not_a_leak(db: Session) -> None:
    owner = make_user(db)
    workspace = make_workspace(db, owner)
    outsider = make_user(db, email="outsider@example.com")

    with pytest.raises(HTTPException) as exc:
        ensure_workspace_permission(
            db, workspace.id, outsider.id, Permission.WORKSPACE_READ
        )
    assert exc.value.status_code == 403
    assert "permission" in exc.value.detail.lower()


def test_unknown_workspace_is_also_403(db: Session) -> None:
    owner = make_user(db)
    with pytest.raises(HTTPException) as exc:
        ensure_workspace_permission(
            db, uuid.uuid4(), owner.id, Permission.WORKSPACE_READ
        )
    assert exc.value.status_code == 403
