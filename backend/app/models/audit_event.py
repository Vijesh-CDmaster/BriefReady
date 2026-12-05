"""Append-only audit trail (Product Spec §24.18).

Every commit that changes scope-relevant state records an event. Events are
never updated or deleted: the ORM refuses both, and migration ``0002`` installs
a PostgreSQL trigger that refuses them for SQL issued outside the ORM.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    Uuid,
    event,
    func,
    inspect,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.db.base import Base


class AuditEventImmutableError(RuntimeError):
    """Raised when code attempts to rewrite or delete an audit event."""


class AuditEvent(Base):
    """One recorded change, with before/after values and an actor."""

    __tablename__ = "audit_events"
    __table_args__ = (
        Index("ix_audit_events_workspace_id_created_at", "workspace_id", "created_at"),
        Index("ix_audit_events_project_id_created_at", "project_id", "created_at"),
        Index("ix_audit_events_entity_type_entity_id", "entity_type", "entity_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT"), nullable=False
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL"), nullable=True
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    entity_type: Mapped[str] = mapped_column(String(40), nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    action: Mapped[str] = mapped_column(String(40), nullable=False)
    old_value: Mapped[dict[str, Any] | None] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=True
    )
    new_value: Mapped[dict[str, Any] | None] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=True
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


@event.listens_for(AuditEvent, "before_update")
def _reject_audit_rewrite(_mapper: object, _connection: object, target: AuditEvent) -> None:
    """Audit events are append-only."""
    raise AuditEventImmutableError("Audit events are append-only and cannot be modified.")


@event.listens_for(Session, "before_flush")
def _reject_audit_delete(session: Session, _ctx: object, _instances: object) -> None:
    """Block ORM deletes of audit events."""
    for obj in session.deleted:
        if isinstance(obj, AuditEvent):
            raise AuditEventImmutableError("Audit events cannot be deleted.")


@event.listens_for(AuditEvent, "before_delete")
def _reject_audit_delete_orm(
    _mapper: object, _connection: object, _target: AuditEvent
) -> None:
    """Second guard for bulk delete paths that skip before_flush."""
    raise AuditEventImmutableError("Audit events cannot be deleted.")
