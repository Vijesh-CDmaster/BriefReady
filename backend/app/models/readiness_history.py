"""Readiness score history snapshots."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Text, UniqueConstraint, Uuid, event, func
from sqlalchemy import JSON
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.db.base import Base, TimestampMixin


class ReadinessHistory(Base, TimestampMixin):
    __tablename__ = "readiness_history"
    __table_args__ = (
        Index("ix_readiness_history_project_id", "project_id"),
        UniqueConstraint(
            "brief_id", "trigger", name="uq_readiness_history_brief_trigger"
        ),
        UniqueConstraint(
            "scope_change_id", "trigger", name="uq_readiness_history_scope_change_trigger"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="RESTRICT"), nullable=False)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    brief_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("briefs.id", ondelete="SET NULL"), nullable=True)
    scope_change_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("scope_changes.id", ondelete="SET NULL"), nullable=True)
    previous_score: Mapped[int | None] = mapped_column(nullable=True)
    new_score: Mapped[int] = mapped_column(nullable=False)
    previous_breakdown: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    new_breakdown: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    trigger: Mapped[str] = mapped_column(nullable=False)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    system_generated: Mapped[bool] = mapped_column(nullable=False, default=False, server_default="false")
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    explanation: Mapped[str | None] = mapped_column(Text, nullable=True)


class ReadinessHistoryImmutableError(RuntimeError):
    """Raised when a readiness snapshot is rewritten or deleted."""


@event.listens_for(ReadinessHistory, "before_update")
def _reject_readiness_history_update(
    _mapper: object, _connection: object, _target: ReadinessHistory
) -> None:
    raise ReadinessHistoryImmutableError("Readiness history snapshots are immutable.")


@event.listens_for(Session, "before_flush")
def _reject_readiness_history_delete(
    session: Session, _ctx: object, _instances: object
) -> None:
    if any(isinstance(obj, ReadinessHistory) for obj in session.deleted):
        raise ReadinessHistoryImmutableError("Readiness history snapshots cannot be deleted.")


@event.listens_for(ReadinessHistory, "before_delete")
def _reject_readiness_history_delete_orm(
    _mapper: object, _connection: object, _target: ReadinessHistory
) -> None:
    raise ReadinessHistoryImmutableError("Readiness history snapshots cannot be deleted.")
