"""C9: project risk records, their scoring and their lifecycle.

A risk is created only from an observed project fact (a requirement status, a
finding, a dependency edge, a brief validation result, a clarification or a
change). It never edits requirements, evidence or briefs; mitigation and
acceptance are human decisions and are recorded in the audit trail.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy import JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin
from app.models.enums import sql_in_clause

#: Deterministic detection rules (one risk per source key and project).
RISK_SOURCE_KINDS: tuple[str, ...] = (
    "unclear_requirement",
    "conflicting_requirement",
    "unverified_assumption",
    "weak_evidence",
    "unanswered_high_priority_question",
    "missing_acceptance_criteria",
    "circular_dependency",
    "suggested_dependency",
    "low_brief_completeness",
    "approved_work_change",
    "repeated_modifications",
    "high_impact_finding",
    "unresolved_scope_change",
)

#: Reporting categories.
RISK_CATEGORIES: tuple[str, ...] = (
    "requirements",
    "evidence",
    "clarification",
    "scope",
    "dependencies",
    "brief",
    "change",
    "findings",
)

RISK_LIKELIHOODS: tuple[str, ...] = ("high", "medium", "low", "unknown")
RISK_SEVERITIES: tuple[str, ...] = ("critical", "high", "medium", "low", "unknown")
RISK_PRIORITIES: tuple[str, ...] = ("critical", "high", "medium", "low", "unspecified")

RISK_STATUSES: tuple[str, ...] = (
    "detected",
    "assessed",
    "under_review",
    "mitigation_planned",
    "monitoring",
    "resolved",
    "accepted",
    "reopened",
)

#: Allowed lifecycle transitions. Acceptance and resolution always require a
#: human decision with a rationale.
RISK_TRANSITIONS: dict[str, set[str]] = {
    "detected": {"assessed", "under_review"},
    "assessed": {"under_review", "assessed"},
    "under_review": {"mitigation_planned", "accepted", "resolved"},
    "mitigation_planned": {"monitoring", "resolved", "accepted"},
    "monitoring": {"resolved", "accepted", "reopened"},
    "reopened": {"assessed", "under_review"},
    "resolved": {"reopened"},
    "accepted": {"reopened"},
}

SCORING_METHOD = "deterministic_v1"


class RiskRecord(Base, TimestampMixin):
    """One project risk with its score, owner, mitigation and decision."""

    __tablename__ = "risk_records"
    __table_args__ = (
        CheckConstraint(
            sql_in_clause("source_kind", list(RISK_SOURCE_KINDS)), name="source_kind"
        ),
        CheckConstraint(
            sql_in_clause("category", list(RISK_CATEGORIES)), name="category"
        ),
        CheckConstraint(
            sql_in_clause("likelihood", list(RISK_LIKELIHOODS)), name="likelihood"
        ),
        CheckConstraint(
            sql_in_clause("severity", list(RISK_SEVERITIES)), name="severity"
        ),
        CheckConstraint(
            sql_in_clause("priority", list(RISK_PRIORITIES)), name="priority"
        ),
        CheckConstraint(
            sql_in_clause("status", list(RISK_STATUSES)), name="status"
        ),
        UniqueConstraint("project_id", "source_key", name="uq_risk_records_source_key"),
        Index("ix_risk_records_project_id_created_at", "project_id", "created_at"),
        Index("ix_risk_records_project_status", "project_id", "status"),
        Index("ix_risk_records_project_severity", "project_id", "severity"),
        Index("ix_risk_records_requirement_id", "requirement_id"),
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
    #: Stable identity of the detected condition, e.g. \"requirement:<uuid>\".
    source_key: Mapped[str] = mapped_column(String(160), nullable=False)
    source_kind: Mapped[str] = mapped_column(String(40), nullable=False)
    category: Mapped[str] = mapped_column(String(30), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    #: Why the risk exists (root cause) and what it threatens.
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    root_cause: Mapped[str | None] = mapped_column(Text, nullable=True)

    # -- traceable sources --------------------------------------------------
    requirement_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("requirements.id", ondelete="SET NULL"), nullable=True
    )
    finding_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("scope_findings.id", ondelete="SET NULL"), nullable=True
    )
    clarification_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("clarification_questions.id", ondelete="SET NULL"), nullable=True
    )
    change_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("change_records.id", ondelete="SET NULL"), nullable=True
    )
    brief_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("briefs.id", ondelete="SET NULL"), nullable=True
    )
    source_request_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("client_requests.id", ondelete="SET NULL"), nullable=True
    )
    affected_requirement_ids: Mapped[list | None] = mapped_column(JSON, nullable=True)
    affected_deliverables: Mapped[list | None] = mapped_column(JSON, nullable=True)
    evidence_refs: Mapped[list | None] = mapped_column(JSON, nullable=True)

    # -- deterministic assessment ------------------------------------------
    likelihood: Mapped[str] = mapped_column(
        String(10), nullable=False, default="unknown", server_default="unknown"
    )
    impact: Mapped[str] = mapped_column(
        String(10), nullable=False, default="unknown", server_default="unknown"
    )
    severity: Mapped[str] = mapped_column(
        String(10), nullable=False, default="unknown", server_default="unknown"
    )
    priority: Mapped[str] = mapped_column(
        String(12), nullable=False, default="unspecified", server_default="unspecified"
    )
    score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    confidence: Mapped[str] = mapped_column(
        String(10), nullable=False, default="low", server_default="low"
    )
    confidence_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    scoring_method: Mapped[str] = mapped_column(
        String(40), nullable=False, default=SCORING_METHOD, server_default=SCORING_METHOD
    )
    #: Factor-by-factor explanation of the score, including missing data.
    scoring: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    #: Recommended mitigation produced by detection (a suggestion, never applied).
    recommendation: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    # -- lifecycle ----------------------------------------------------------
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="detected", server_default="detected"
    )
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    mitigation_plan: Mapped[str | None] = mapped_column(Text, nullable=True)
    mitigation_links: Mapped[list | None] = mapped_column(JSON, nullable=True)
    mitigation_planned_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    mitigation_planned_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    decision_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    decided_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    detected_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_seen_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


__all__ = [
    "RISK_CATEGORIES",
    "RISK_LIKELIHOODS",
    "RISK_PRIORITIES",
    "RISK_SEVERITIES",
    "RISK_SOURCE_KINDS",
    "RISK_STATUSES",
    "RISK_TRANSITIONS",
    "RiskRecord",
    "SCORING_METHOD",
]
