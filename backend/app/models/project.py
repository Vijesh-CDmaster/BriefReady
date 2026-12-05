"""Project model with database-enforced vocabularies and tenancy keys."""

from __future__ import annotations

import uuid

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin
from app.models.enums import (
    ModeSource,
    ProjectMode,
    ProjectStatus,
    ProjectType,
    sql_in_clause,
)


class Project(TimestampMixin, Base):
    """A scoped engagement inside a workspace."""

    __tablename__ = "projects"
    __table_args__ = (
        CheckConstraint(
            sql_in_clause("status", [status.value for status in ProjectStatus]),
            name="status",
        ),
        CheckConstraint(
            sql_in_clause("project_type", [value.value for value in ProjectType]),
            name="project_type",
        ),
        CheckConstraint(
            sql_in_clause("project_mode", [value.value for value in ProjectMode]),
            name="project_mode",
        ),
        CheckConstraint(
            sql_in_clause("mode_source", [value.value for value in ModeSource]),
            name="mode_source",
        ),
        # Composite foreign-key target: a request may only point at a project
        # that lives in the same workspace.
        UniqueConstraint("id", "workspace_id", name="uq_projects_id_workspace_id"),
        Index("ix_projects_workspace_id_status", "workspace_id", "status"),
        # Keyset/seek pagination: newest first, id as the stable tiebreaker.
        Index("ix_projects_workspace_id_created_at_id", "workspace_id", "created_at", "id"),
        Index("ix_projects_workspace_id_updated_at", "workspace_id", "updated_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    client_label: Mapped[str | None] = mapped_column(String(160), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    project_type: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=ProjectType.GENERAL.value,
        server_default=ProjectType.GENERAL.value,
    )
    project_mode: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default=ProjectMode.GENERAL.value,
        server_default=ProjectMode.GENERAL.value,
    )
    mode_source: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default=ModeSource.USER_SELECTED.value,
        server_default=ModeSource.USER_SELECTED.value,
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=ProjectStatus.DRAFT.value
    )
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
