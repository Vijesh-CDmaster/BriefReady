"""C8: project-wide change records and their impact assessments.

A change record is an append-only description of a meaningful change to the
project's agreed information. Its assessment is a separate row so the impact
report, the human decision and the applied result each keep their own history.
Nothing here changes a requirement, a brief or evidence by itself.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy import JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin
from app.models.enums import sql_in_clause

#: What kind of change happened.
CHANGE_TYPES: tuple[str, ...] = ("addition", "modification", "removal", "reversion")

#: Which part of the project changed.
CHANGE_ENTITY_TYPES: tuple[str, ...] = (
    "requirement",
    "dependency",
    "clarification",
    "project",
    "brief_section",
)

#: Impact-report lifecycle. A report is never applied from ``detected``.
IMPACT_STATUSES: tuple[str, ...] = (
    "detected",
    "analysed",
    "under_review",
    "accepted",
    "rejected",
    "changes_requested",
    "applied",
)

IMPACT_TRANSITIONS: dict[str, set[str]] = {
    "detected": {"analysed", "under_review"},
    "analysed": {"under_review", "accepted", "rejected", "changes_requested"},
    "under_review": {"accepted", "rejected", "changes_requested"},
    "accepted": {"applied"},
    "rejected": set(),
    "changes_requested": {"analysed", "under_review"},
    "applied": set(),
}


class ChangeRecord(Base, TimestampMixin):
    """One meaningful, attributed change to a project's agreed information."""

    __tablename__ = "change_records"
    __table_args__ = (
        CheckConstraint(sql_in_clause("change_type", list(CHANGE_TYPES)), name="change_type"),
        CheckConstraint(
            sql_in_clause("entity_type", list(CHANGE_ENTITY_TYPES)), name="entity_type"
        ),
        Index("ix_change_records_project_id_created_at", "project_id", "created_at"),
        Index("ix_change_records_requirement_id", "requirement_id"),
        Index("ix_change_records_entity", "entity_type", "entity_id"),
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
    change_type: Mapped[str] = mapped_column(String(20), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(30), nullable=False)
    entity_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    #: The requirement the change is about (kept as a first-class link so the
    #: impact analysis never has to parse free text to find it).
    requirement_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("requirements.id", ondelete="SET NULL"), nullable=True
    )
    clarification_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("clarification_questions.id", ondelete="SET NULL"), nullable=True
    )
    #: Which field changed, when the change is a single-field edit.
    field_name: Mapped[str | None] = mapped_column(String(60), nullable=True)
    previous_value: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    new_value: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: The preserved source or clarification answer that motivated the change.
    source_request_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("client_requests.id", ondelete="SET NULL"), nullable=True
    )
    author_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    detected_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class ChangeImpact(Base, TimestampMixin):
    """The impact assessment of one change, with its human decision."""

    __tablename__ = "change_impacts"
    __table_args__ = (
        CheckConstraint(sql_in_clause("status", list(IMPACT_STATUSES)), name="status"),
        UniqueConstraint("change_id", name="uq_change_impacts_change_id"),
        Index("ix_change_impacts_project_id", "project_id"),
        Index("ix_change_impacts_status", "project_id", "status"),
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
    change_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("change_records.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="detected", server_default="detected"
    )
    #: The structured impact report (see ``changes.service.build_report``).
    report: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    decided_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    decided_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    decision_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: The brief draft the accepted proposed updates were applied to.
    applied_to_brief_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("briefs.id", ondelete="SET NULL"), nullable=True
    )
    applied_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


__all__ = [
    "CHANGE_ENTITY_TYPES",
    "CHANGE_TYPES",
    "ChangeImpact",
    "ChangeRecord",
    "IMPACT_STATUSES",
    "IMPACT_TRANSITIONS",
]
