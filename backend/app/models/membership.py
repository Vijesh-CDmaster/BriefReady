"""Workspace membership and role assignment."""

from __future__ import annotations

import uuid

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin
from app.models.enums import MembershipRole, sql_in_clause


class WorkspaceMember(TimestampMixin, Base):
    """A user's role inside one workspace.

    The database enforces the role vocabulary and one membership per
    (workspace, user) pair. Application services additionally authorise every
    mutating operation against this row on the server.
    """

    __tablename__ = "workspace_members"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "user_id",
            name="uq_workspace_members_workspace_id_user_id",
        ),
        CheckConstraint(
            sql_in_clause("role", [role.value for role in MembershipRole]),
            name="role",
        ),
        Index("ix_workspace_members_user_id", "user_id"),
        Index("ix_workspace_members_workspace_id_role", "workspace_id", "role"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(
        String(20), nullable=False, default=MembershipRole.VIEWER.value
    )
