"""Persisted scope-intelligence findings with human resolution."""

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
    func,
)
from sqlalchemy import JSON
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin
from app.models.enums import sql_in_clause

FINDING_KINDS = ("ambiguity", "gap", "conflict", "risk", "quality")
FINDING_STATUSES = ("open", "under_review", "resolved", "dismissed", "not_applicable")
FINDING_PRIORITIES = ("blocker", "high", "medium", "low")
#: Severity levels for ambiguity intelligence (Milestone 2).
FINDING_SEVERITIES = ("critical", "high", "medium", "low")
#: Information-importance levels for missing-information intelligence (Milestone 3).
FINDING_IMPORTANCES = ("required", "recommended", "optional", "not_applicable")
#: Extensible ambiguity categories (Milestone 2).
AMBIGUITY_CATEGORIES = (
    "unclear_functionality",
    "vague_language",
    "missing_acceptance_criteria",
    "unclear_scope_boundary",
    "unspecified_behavior",
    "unclear_roles_permissions",
    "unclear_deliverables",
    "unclear_technical_expectations",
    "unclear_constraints",
)
#: Extensible conflict categories (Milestone 4).
CONFLICT_CATEGORIES = (
    "conflicting_deadlines",
    "conflicting_budget",
    "conflicting_functional_requirements",
    "conflicting_scope_boundaries",
    "conflicting_technical_constraints",
    "conflicting_performance_expectations",
    "conflicting_deliverables",
    "conflicting_permissions",
    "contradictory_requirements",
)


class ScopeFinding(Base, TimestampMixin):
    """One ambiguity, missing decision, contradiction or risk.

    Findings are advisory: resolving one never changes a requirement's status and
    never becomes evidence for a commitment.
    """

    __tablename__ = "scope_findings"
    __table_args__ = (
        CheckConstraint(sql_in_clause("kind", FINDING_KINDS), name="kind"),
        CheckConstraint(sql_in_clause("status", FINDING_STATUSES), name="status"),
        CheckConstraint(
            sql_in_clause("priority", FINDING_PRIORITIES), name="priority"
        ),
        CheckConstraint(
            "severity IS NULL OR severity IN ('critical','high','medium','low')",
            name="severity",
        ),
        CheckConstraint(
            "ambiguity_category IS NULL OR ambiguity_category IN "
            "('unclear_functionality','vague_language','missing_acceptance_criteria',"
            "'unclear_scope_boundary','unspecified_behavior','unclear_roles_permissions',"
            "'unclear_deliverables','unclear_technical_expectations','unclear_constraints')",
            name="ambiguity_category",
        ),
        CheckConstraint(
            "importance IS NULL OR importance IN ('required','recommended','optional','not_applicable')",
            name="importance",
        ),
        CheckConstraint(
            "conflict_category IS NULL OR conflict_category IN "
            "('conflicting_deadlines','conflicting_budget',"
            "'conflicting_functional_requirements','conflicting_scope_boundaries',"
            "'conflicting_technical_constraints','conflicting_performance_expectations',"
            "'conflicting_deliverables','conflicting_permissions',"
            "'contradictory_requirements')",
            name="conflict_category",
        ),
        UniqueConstraint(
            "project_id", "fingerprint", name="uq_scope_findings_fingerprint"
        ),
        Index("ix_scope_findings_project_id", "project_id"),
        Index("ix_scope_findings_kind", "project_id", "kind"),
        Index("ix_scope_findings_requirement_id", "requirement_id"),
        Index("ix_scope_findings_severity", "project_id", "severity"),
        Index("ix_scope_findings_importance", "project_id", "importance"),
        Index("ix_scope_findings_related_requirement_id", "related_requirement_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_request_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("client_requests.id", ondelete="CASCADE"),
        nullable=True,
    )
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    priority: Mapped[str] = mapped_column(String(10), nullable=False, default="medium")
    #: Severity for ambiguity intelligence (critical/high/medium/low).
    severity: Mapped[str | None] = mapped_column(String(10), nullable=True)
    #: Ambiguity category (only set for kind='ambiguity').
    ambiguity_category: Mapped[str | None] = mapped_column(String(40), nullable=True)
    #: Information importance for missing-information findings (Milestone 3).
    #: required | recommended | optional | not_applicable.
    importance: Mapped[str | None] = mapped_column(String(20), nullable=True)
    #: Conflict category (only set for kind='conflict'). Milestone 4.
    conflict_category: Mapped[str | None] = mapped_column(String(40), nullable=True)
    #: Second related requirement for conflicts (first is requirement_id).
    related_requirement_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("requirements.id", ondelete="SET NULL"),
        nullable=True,
    )
    #: Related requirement, when a reliable link exists.
    requirement_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("requirements.id", ondelete="SET NULL"),
        nullable=True,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    detail: Mapped[str] = mapped_column(Text, nullable=False)
    #: The verbatim quotation the finding is derived from, when there is one.
    quote: Mapped[str | None] = mapped_column(Text, nullable=True)
    char_start: Mapped[int | None] = mapped_column(nullable=True)
    char_end: Mapped[int | None] = mapped_column(nullable=True)
    #: Stable identity so re-running detection does not duplicate findings.
    fingerprint: Mapped[str] = mapped_column(String(80), nullable=False)
    extra: Mapped[dict | None] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="open", server_default="open")
    resolution_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    #: Who started the review and when (under_review).
    reviewed_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
