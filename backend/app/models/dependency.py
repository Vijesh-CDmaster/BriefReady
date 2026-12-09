"""Requirement dependencies and their deterministic graph.

Milestone 5 introduces first-class, human-controlled relationships between
requirements. Dependencies are never auto-approved; cycle prevention is
enforced at the service layer.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.enums import sql_in_clause

from app.db.base import Base, TimestampMixin


#: Dependency types supported by BriefReady.
DEPENDENCY_TYPES: tuple[str, ...] = (
    "blocks",
    "depends_on",
    "related_to",
    "prerequisite",
)

#: Blocking types: only these can make a requirement "blocked".
BLOCKING_DEPENDENCY_TYPES: frozenset[str] = frozenset(
    {"blocks", "depends_on", "prerequisite"}
)

#: Lifecycle statuses.
DEPENDENCY_STATUSES: tuple[str, ...] = (
    "suggested",
    "active",
    "completed",
    "rejected",
)


class RequirementDependency(TimestampMixin, Base):
    """A directed relationship between two requirements in one project."""

    __tablename__ = "requirement_dependencies"
    __table_args__ = (
        CheckConstraint(
            sql_in_clause("dependency_type", list(DEPENDENCY_TYPES)),
            name="ck_requirement_dependencies_dependency_type",
        ),
        CheckConstraint(
            sql_in_clause("status", list(DEPENDENCY_STATUSES)),
            name="ck_requirement_dependencies_status",
        ),
        CheckConstraint(
            "source_requirement_id <> target_requirement_id",
            name="ck_requirement_dependencies_no_self",
        ),
        UniqueConstraint(
            "source_requirement_id",
            "target_requirement_id",
            "dependency_type",
            name="uq_requirement_dependencies_pair_type",
        ),
        Index("ix_requirement_dependencies_project_id", "project_id"),
        Index("ix_requirement_dependencies_source_requirement_id", "source_requirement_id"),
        Index("ix_requirement_dependencies_target_requirement_id", "target_requirement_id"),
        Index("ix_requirement_dependencies_status", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT"), nullable=False
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    source_requirement_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("requirements.id", ondelete="CASCADE"), nullable=False
    )
    target_requirement_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("requirements.id", ondelete="CASCADE"), nullable=False
    )
    dependency_type: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="suggested", server_default="suggested"
    )
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    is_system_suggested: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    source_request_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("client_requests.id", ondelete="SET NULL"), nullable=True
    )
    fingerprint: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    __all__ = [
        "BLOCKING_DEPENDENCY_TYPES",
        "DEPENDENCY_STATUSES",
        "DEPENDENCY_TYPES",
        "RequirementDependency",
    ]