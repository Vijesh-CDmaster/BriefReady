"""Project model with a database-enforced status vocabulary."""

from __future__ import annotations

import uuid

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin
from app.models.enums import ProjectStatus, sql_in_clause


class Project(TimestampMixin, Base):
    """A scoped engagement inside a workspace."""

    __tablename__ = "projects"
    __table_args__ = (
        CheckConstraint(
            sql_in_clause("status", [status.value for status in ProjectStatus]),
            name="status",
        ),
        Index("ix_projects_workspace_id_status", "workspace_id", "status"),
        # Keyset/seek pagination: newest first, id as the stable tiebreaker.
        Index("ix_projects_workspace_id_created_at_id", "workspace_id", "created_at", "id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=ProjectStatus.DRAFT.value
    )
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
