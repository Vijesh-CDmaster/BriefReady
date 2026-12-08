"""Immutable original client request evidence (the ``sources`` of the spec).

The raw request text is the audit evidence behind every later scope decision.
It is append-only: the ORM refuses updates to the evidence fields and refuses
hard deletes, and the initial migration installs a PostgreSQL trigger that
rejects the same operations even if they bypass the ORM. Removal is expressed
only as a soft delete (``deleted_at``).

Migration 0002 adds two tenancy guarantees: a composite foreign key that ties
``(project_id, workspace_id)`` to ``projects(id, workspace_id)``, and the
``workspace_id`` immutability rule enforced by both the ORM and the trigger.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    JSON,
    String,
    Text,
    Uuid,
    event,
    func,
    inspect,
)
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.db.base import Base
from app.models.enums import SourceType, sql_in_clause


class EvidenceImmutableError(RuntimeError):
    """Raised when code attempts to rewrite or hard-delete request evidence."""


#: Evidence content that must never change after insertion.
IMMUTABLE_EVIDENCE_FIELDS: tuple[str, ...] = (
    "raw_content",
    "content_sha256",
    "received_at",
    "source_metadata",
    "file_name",
    "file_size",
    "file_content_type",
    "file_sha256",
    "file_storage_path",
)

#: Tenancy fields that must never change after insertion.
IMMUTABLE_TENANT_FIELDS: tuple[str, ...] = ("workspace_id",)

IMMUTABLE_FIELDS: tuple[str, ...] = IMMUTABLE_EVIDENCE_FIELDS + IMMUTABLE_TENANT_FIELDS


class ClientRequest(Base):
    """The verbatim request a client submitted, with integrity metadata."""

    __tablename__ = "client_requests"
    __table_args__ = (
        CheckConstraint("length(content_sha256) = 64", name="content_sha256_len"),
        CheckConstraint(
            sql_in_clause("source", [value.value for value in SourceType]),
            name="source",
        ),
        # A request may only reference a project in its own workspace.
        ForeignKeyConstraint(
            ["project_id", "workspace_id"],
            ["projects.id", "projects.workspace_id"],
            name="fk_client_requests_project_workspace_projects",
            ondelete="RESTRICT",
        ),
        # Newest-first listing scoped to a workspace or a project.
        Index("ix_client_requests_workspace_id_created_at_id", "workspace_id", "created_at", "id"),
        Index("ix_client_requests_project_id_created_at_id", "project_id", "created_at", "id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT"), nullable=False
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # Original evidence: immutable once written.
    raw_content: Mapped[str] = mapped_column(Text, nullable=False)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    source: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default=SourceType.ORIGINAL_REQUEST.value,
        server_default=SourceType.ORIGINAL_REQUEST.value,
    )
    label: Mapped[str | None] = mapped_column(String(200), nullable=True)
    source_metadata: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    pii_redacted: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    # Uploaded-document metadata (immutable evidence).
    file_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    file_size: Mapped[int | None] = mapped_column(nullable=True)
    file_content_type: Mapped[str | None] = mapped_column(String(120), nullable=True)
    file_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    file_storage_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )


@event.listens_for(ClientRequest, "before_update")
def _reject_evidence_rewrite(
    _mapper: object, _connection: object, target: ClientRequest
) -> None:
    """Block ORM updates that alter preserved evidence or its workspace."""
    state = inspect(target)
    changed = [
        field for field in IMMUTABLE_FIELDS if state.attrs[field].history.has_changes()
    ]
    if not changed:
        return
    tenant_only = set(changed) <= set(IMMUTABLE_TENANT_FIELDS)
    if tenant_only:
        raise EvidenceImmutableError(
            "Client request evidence cannot be moved to another workspace."
        )
    raise EvidenceImmutableError(
        "Client request evidence is append-only; cannot modify: "
        + ", ".join(sorted(changed))
    )


@event.listens_for(Session, "before_flush")
def _reject_evidence_delete(session: Session, _ctx: object, _instances: object) -> None:
    """Block ORM deletes of evidence rows; use ``deleted_at`` instead."""
    for obj in session.deleted:
        if isinstance(obj, ClientRequest):
            raise EvidenceImmutableError(
                "Client request evidence cannot be hard-deleted; set deleted_at instead."
            )


@event.listens_for(ClientRequest, "before_delete")
def _reject_evidence_delete_orm(
    _mapper: object, _connection: object, _target: ClientRequest
) -> None:
    """Second guard for bulk/deferred delete paths that skip before_flush."""
    raise EvidenceImmutableError(
        "Client request evidence cannot be hard-deleted; set deleted_at instead."
    )
