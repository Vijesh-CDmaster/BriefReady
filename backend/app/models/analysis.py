"""Analysis runs, requirements and their deterministic evidence.

The LLM proposes requirements; this module and migration ``0004`` make sure a
requirement can only be ``confirmed`` or ``approved`` when it has an evidence
row whose quotation was verified character-for-character against the immutable
source text. Both the ORM and a PostgreSQL trigger enforce it, so neither an
API bug nor direct SQL can turn an unsupported suggestion into a commitment.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    event,
    func,
    select,
)
from sqlalchemy.orm import Mapped, Session, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.models.enums import (
    AnalysisEngine,
    AnalysisStatus,
    EvidenceMatch,
    EvidenceStatus,
    RequirementCategory,
    RequirementProvenance,
    RequirementStatus,
    sql_in_clause,
)

#: Statuses that promise something to a client and therefore require verified
#: evidence. ``to_be_confirmed`` stays deliberately open.
COMMITTING_STATUSES: tuple[str, ...] = (
    RequirementStatus.CONFIRMED.value,
    RequirementStatus.APPROVED.value,
)


class UnverifiedRequirementError(RuntimeError):
    """Raised when code tries to confirm a requirement without evidence."""


class AnalysisRun(Base):
    """One extraction pass over one preserved source request."""

    __tablename__ = "analysis_runs"
    __table_args__ = (
        CheckConstraint(
            sql_in_clause("engine", [engine.value for engine in AnalysisEngine]),
            name="engine",
        ),
        CheckConstraint(
            sql_in_clause("status", [status.value for status in AnalysisStatus]),
            name="status",
        ),
        Index("ix_analysis_runs_project_id_created_at", "project_id", "created_at"),
        Index("ix_analysis_runs_workspace_id_created_at", "workspace_id", "created_at"),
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
    source_request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("client_requests.id", ondelete="RESTRICT"), nullable=False
    )
    engine: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default=AnalysisEngine.RULE.value,
        server_default=AnalysisEngine.RULE.value,
    )
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default=AnalysisStatus.RUNNING.value,
        server_default=AnalysisStatus.RUNNING.value,
    )
    ai_available: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    ai_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    notice: Mapped[str | None] = mapped_column(String(200), nullable=True)
    failure_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    failure_message: Mapped[str | None] = mapped_column(String(300), nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    requirement_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class Requirement(TimestampMixin, Base):
    """A proposed or confirmed commitment extracted from a source."""

    __tablename__ = "requirements"
    __table_args__ = (
        CheckConstraint(
            sql_in_clause("status", [status.value for status in RequirementStatus]),
            name="status",
        ),
        CheckConstraint(
            sql_in_clause(
                "category", [category.value for category in RequirementCategory]
            ),
            name="category",
        ),
        CheckConstraint(
            sql_in_clause(
                "provenance", [value.value for value in RequirementProvenance]
            ),
            name="provenance",
        ),
        Index("ix_requirements_project_id_status", "project_id", "status"),
        Index("ix_requirements_analysis_run_id", "analysis_run_id"),
        Index("uq_requirements_converted_from_id", "converted_from_id", unique=True),
        Index("ix_requirements_archived_at", "archived_at"),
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
    analysis_run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False
    )
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    statement: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=RequirementStatus.UNCLEAR.value,
        server_default=RequirementStatus.UNCLEAR.value,
    )
    is_explicit: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(4, 3), nullable=True)
    provenance: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default=RequirementProvenance.RULE.value,
        server_default=RequirementProvenance.RULE.value,
    )
    reviewed_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    archived_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    archived_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    converted_from_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("requirements.id", ondelete="SET NULL"), nullable=True
    )

    @property
    def deleted_at(self) -> datetime | None:
        """Compatibility alias for soft-archived requirements."""
        return self.archived_at

    @property
    def is_archived(self) -> bool:
        return self.archived_at is not None

    evidence = relationship(
        "RequirementEvidence",
        back_populates="requirement",
        cascade="all, delete-orphan",
        order_by="RequirementEvidence.created_at",
    )


class RequirementEvidence(Base):
    """The exact source span that supports a requirement.

    Offsets are always computed by the backend verifier, never trusted from a
    model. The migration trigger recomputes the quotation from the preserved
    source text before accepting a ``verified`` row, and refuses later edits to
    a verified span.
    """

    __tablename__ = "requirement_evidence"
    __table_args__ = (
        CheckConstraint(
            sql_in_clause(
                "verification_status", [status.value for status in EvidenceStatus]
            ),
            name="verification_status",
        ),
        CheckConstraint(
            sql_in_clause("match_kind", [kind.value for kind in EvidenceMatch]),
            name="match_kind",
        ),
        CheckConstraint("length(source_sha256) = 64", name="source_sha256_len"),
        CheckConstraint(
            "char_end IS NULL OR char_start IS NULL OR char_end > char_start",
            name="span_order",
        ),
        UniqueConstraint(
            "requirement_id", "char_start", "char_end", name="uq_requirement_evidence_span"
        ),
        Index("ix_requirement_evidence_requirement_id", "requirement_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    requirement_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("requirements.id", ondelete="CASCADE"), nullable=False
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT"), nullable=False
    )
    source_request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("client_requests.id", ondelete="RESTRICT"), nullable=False
    )
    quote: Mapped[str] = mapped_column(Text, nullable=False)
    char_start: Mapped[int | None] = mapped_column(Integer, nullable=True)
    char_end: Mapped[int | None] = mapped_column(Integer, nullable=True)
    verification_status: Mapped[str] = mapped_column(String(16), nullable=False)
    match_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    source_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    requirement = relationship("Requirement", back_populates="evidence")


class RequirementSource(Base):
    """Which evidence sources a requirement draws on (original or reply)."""

    __tablename__ = "requirement_sources"
    __table_args__ = (
        CheckConstraint("relation IN ('original', 'reply')", name="relation"),
        UniqueConstraint(
            "requirement_id", "source_request_id", name="uq_requirement_sources_link"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    requirement_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("requirements.id", ondelete="CASCADE"), nullable=False
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT"), nullable=False
    )
    source_request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("client_requests.id", ondelete="RESTRICT"), nullable=False
    )
    relation: Mapped[str] = mapped_column(
        String(16), nullable=False, default="original", server_default="original"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class RequirementDecision(Base):
    """Append-only record of a human review action on one requirement."""

    __tablename__ = "requirement_decisions"
    __table_args__ = (
        Index(
            "ix_requirement_decisions_requirement_id_created_at",
            "requirement_id",
            "created_at",
        ),
        Index("ix_requirement_decisions_project_id", "project_id"),
        CheckConstraint(
            "action IN ("
            "'approve', 'reject', 'mark_unclear', 'mark_conflicting', "
            "'accept_assumption', 'reject_assumption', "
            "'reconsider_assumption', 'converted_to_confirmed', 'mark_missing'"
            ")",
            name="action",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    requirement_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("requirements.id", ondelete="CASCADE"), nullable=False
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT"), nullable=False
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    action: Mapped[str] = mapped_column(String(40), nullable=False)
    previous_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    new_status: Mapped[str] = mapped_column(String(20), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


def _pending_verified_evidence(
    session: Session, requirement: Requirement
) -> bool:
    """True when a pending evidence row in this flush already verifies."""
    for obj in session.new:
        if not isinstance(obj, RequirementEvidence):
            continue
        if obj.verification_status != EvidenceStatus.VERIFIED.value:
            continue
        if obj.requirement is requirement:
            return True
        if requirement.id is not None and obj.requirement_id == requirement.id:
            return True
    return False


def _verified_evidence_in_db(session: Session, requirement_id: uuid.UUID) -> bool:
    """True when the database already holds a verified evidence row."""
    with session.no_autoflush:
        # A Core select executed on the connection keeps the UUID type bound
        # through the dialect, so the same guard works on every backend.
        row = (
            session.connection()
            .execute(
                select(RequirementEvidence.id)
                .where(
                    RequirementEvidence.requirement_id == requirement_id,
                    RequirementEvidence.verification_status
                    == EvidenceStatus.VERIFIED.value,
                )
                .limit(1)
            )
            .first()
        )
    return row is not None


@event.listens_for(Session, "before_flush")
def _reject_unverified_confirmation(
    session: Session, _flush_context: object, _instances: object
) -> None:
    """Never persist Confirmed/Approved without a verified quotation."""
    changed = [
        obj
        for obj in list(session.new) + list(session.dirty)
        if isinstance(obj, Requirement) and obj.status in COMMITTING_STATUSES
    ]
    for requirement in changed:
        if _pending_verified_evidence(session, requirement):
            continue
        if requirement.id is not None and _verified_evidence_in_db(
            session, requirement.id
        ):
            continue
        raise UnverifiedRequirementError(
            "A requirement cannot be Confirmed or Approved without a verified "
            "quotation; record evidence first."
        )


@event.listens_for(RequirementDecision, "before_update")
def _reject_requirement_decision_rewrite(
    _mapper: object, _connection: object, _target: RequirementDecision
) -> None:
    raise RuntimeError("Requirement decisions are append-only and cannot be modified.")


@event.listens_for(Session, "before_flush")
def _reject_requirement_decision_delete(
    session: Session, _ctx: object, _instances: object
) -> None:
    for obj in session.deleted:
        if isinstance(obj, RequirementDecision):
            raise RuntimeError("Requirement decisions cannot be deleted.")


@event.listens_for(RequirementDecision, "before_delete")
def _reject_requirement_decision_delete_orm(
    _mapper: object, _connection: object, _target: RequirementDecision
) -> None:
    raise RuntimeError("Requirement decisions cannot be deleted.")


__all__ = [
    "AnalysisRun",
    "COMMITTING_STATUSES",
    "Requirement",
    "RequirementDecision",
    "RequirementEvidence",
    "RequirementSource",
    "UnverifiedRequirementError",
]
