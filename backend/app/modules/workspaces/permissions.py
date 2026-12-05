"""Server-side workspace authorisation.

Every workspace-scoped mutation must call :func:`ensure_workspace_permission`
with the authenticated user id from the session, never with a user or role
supplied by the client. The role comes from the database membership row, which
is protected by a CHECK constraint.
"""

from __future__ import annotations

import uuid
from enum import StrEnum

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enums import MembershipRole
from app.models.membership import WorkspaceMember


class Permission(StrEnum):
    """Capabilities checked per workspace operation."""

    WORKSPACE_READ = "workspace:read"
    WORKSPACE_UPDATE = "workspace:update"
    WORKSPACE_DELETE = "workspace:delete"
    MEMBER_READ = "member:read"
    MEMBER_MANAGE = "member:manage"
    PROJECT_READ = "project:read"
    PROJECT_CREATE = "project:create"
    PROJECT_UPDATE = "project:update"
    PROJECT_DELETE = "project:delete"
    CLIENT_REQUEST_READ = "client_request:read"
    CLIENT_REQUEST_CREATE = "client_request:create"


_READ_ONLY = frozenset(
    {
        Permission.WORKSPACE_READ,
        Permission.MEMBER_READ,
        Permission.PROJECT_READ,
        Permission.CLIENT_REQUEST_READ,
    }
)

ROLE_PERMISSIONS: dict[MembershipRole, frozenset[Permission]] = {
    MembershipRole.OWNER: frozenset(Permission),
    MembershipRole.ADMIN: frozenset(
        set(_READ_ONLY)
        | {
            Permission.WORKSPACE_UPDATE,
            Permission.MEMBER_MANAGE,
            Permission.PROJECT_CREATE,
            Permission.PROJECT_UPDATE,
            Permission.PROJECT_DELETE,
            Permission.CLIENT_REQUEST_CREATE,
        }
    ),
    MembershipRole.MEMBER: frozenset(
        {
            Permission.WORKSPACE_READ,
            Permission.MEMBER_READ,
            Permission.PROJECT_READ,
            Permission.PROJECT_CREATE,
            Permission.PROJECT_UPDATE,
            Permission.CLIENT_REQUEST_READ,
            Permission.CLIENT_REQUEST_CREATE,
        }
    ),
    MembershipRole.VIEWER: frozenset(_READ_ONLY),
}


def has_permission(role: MembershipRole | str, permission: Permission) -> bool:
    """Return whether a role grants a capability."""
    return permission in ROLE_PERMISSIONS[MembershipRole(role)]


def get_membership(
    db: Session, workspace_id: uuid.UUID, user_id: uuid.UUID
) -> WorkspaceMember | None:
    """Fetch a user's membership row for a workspace."""
    return db.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user_id,
        )
    )


def ensure_workspace_permission(
    db: Session,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    permission: Permission,
) -> WorkspaceMember:
    """Authorise a workspace operation or raise 403.

    Non-members receive the same 403 as under-privileged members so responses
    do not disclose whether a workspace exists.
    """
    membership = get_membership(db, workspace_id, user_id)
    if membership is None or not has_permission(membership.role, permission):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to perform this action.",
        )
    return membership
