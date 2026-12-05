"""Shared FastAPI dependencies: database session and authenticated user."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.csrf import SESSION_COOKIE_NAME
from app.core.errors import AppError, ErrorCode
from app.db.session import get_db
from app.models.enums import MembershipRole
from app.models.membership import WorkspaceMember
from app.models.project import Project
from app.models.user import User
from app.modules.auth.service import resolve_session
from app.modules.workspaces.permissions import (
    Permission,
    ensure_workspace_permission,
    get_membership,
)

DbSession = Annotated[Session, Depends(get_db)]


def get_app_settings(request: Request) -> Settings:
    """Return the settings the application was created with.

    Reading them from ``app.state`` keeps tests, local development and the
    running server consistent instead of re-reading the environment per request.
    """
    return request.app.state.settings


AppSettings = Annotated[Settings, Depends(get_app_settings)]


def get_current_user(request: Request, db: DbSession) -> User:
    """Return the session user or raise ``AUTH_REQUIRED``."""
    resolved = resolve_session(db, request.cookies.get(SESSION_COOKIE_NAME))
    if resolved is None:
        raise AppError(ErrorCode.AUTH_REQUIRED, "Sign in to continue.", 401)
    _session, user = resolved
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_workspace_permission(
    db: Session, workspace_id: uuid.UUID, user: User, permission: Permission
) -> WorkspaceMember:
    """Authorise a workspace operation, hiding existence from non-members."""
    membership = get_membership(db, workspace_id, user.id)
    if membership is None:
        raise AppError(
            ErrorCode.WORKSPACE_NOT_FOUND,
            "Workspace not found.",
            404,
        )
    return ensure_workspace_permission(db, workspace_id, user.id, permission)


def require_project_permission(
    db: Session, project_id: uuid.UUID, user: User, permission: Permission
) -> Project:
    """Load a project the user may access, or raise ``PROJECT_NOT_FOUND``.

    A project in someone else's workspace and a missing project return the same
    404, so tenant ids cannot be probed.
    """
    project = db.get(Project, project_id)
    if project is None:
        raise AppError(ErrorCode.PROJECT_NOT_FOUND, "Project not found.", 404)
    membership = get_membership(db, project.workspace_id, user.id)
    if membership is None:
        raise AppError(ErrorCode.PROJECT_NOT_FOUND, "Project not found.", 404)
    ensure_workspace_permission(db, project.workspace_id, user.id, permission)
    return project


def user_workspaces(db: Session, user: User) -> list[WorkspaceMember]:
    """Return the user's membership rows."""
    return list(
        db.scalars(
            select(WorkspaceMember).where(WorkspaceMember.user_id == user.id)
        ).all()
    )


__all__ = [
    "AppSettings",
    "CurrentUser",
    "DbSession",
    "MembershipRole",
    "Permission",
    "get_current_user",
    "require_project_permission",
    "require_workspace_permission",
    "user_workspaces",
]
