"""C10: project monitoring health snapshots and alerts.

Monitoring never changes requirements, evidence, briefs or risks. It records
deterministic health assessments and alert lifecycle events so project owners
can see what is progressing, blocked or needs attention.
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

HEALTH_STATUSES: tuple[str, ...] = ("healthy", "attention_required", "critical")

ALERT_STATUSES: tuple[str, ...] = ("open", "acknowledged", "resolved", "reopened")

ALERT_SEVERITIES: tuple[str, ...] = ("critical", "high", "medium", "low")

MONITORING_TRIGGERS: tuple[str, ...] = ("manual", "event", "scheduled")


class ProjectHealthSnapshot(Base, TimestampMixin):
    """One deterministic project health evaluation."""

    __tablename__ = "project_health_snapshots"
    __table_args__ = (
        CheckConstraint(
            sql_in_clause("overall_status", list(HEALTH_STATUSES)),
            name="overall_status",
        ),
        CheckConstraint(
            sql_in_clause("trigger", list(MONITORING_TRIGGERS)),
            name="trigger",
        ),
        Index("ix_project_health_snapshots_project_created", "project_id", "created_at"),
        Index("ix_project_health_snapshots_project_evaluated", "project_id", "evaluated_at"),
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
    overall_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="attention_required", server_default="attention_required"
    )
    score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    #: Per-dimension results: key, label, score, status, weight, reasons, data_available.
    dimensions: Mapped[list | None] = mapped_column(JSON, nullable=True)
    #: Top-level reasons affecting the result.
    reasons: Mapped[list | None] = mapped_column(JSON, nullable=True)
    alert_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    evaluated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    evaluated_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    trigger: Mapped[str] = mapped_column(
        String(16), nullable=False, default="manual", server_default="manual"
    )
    data_freshness: Mapped[str] = mapped_column(
        String(16), nullable=False, default="fresh", server_default="fresh"
    )
    #: Hash of the source data used for this evaluation.
    fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    #: Counts used to compute the health result.
    source_summary: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    #: Recommended next actions derived from the assessment.
    recommended_actions: Mapped[list | None] = mapped_column(JSON, nullable=True)


class MonitoringAlert(Base, TimestampMixin):
    """One monitoring alert with acknowledgement/resolution lifecycle."""

    __tablename__ = "monitoring_alerts"
    __table_args__ = (
        CheckConstraint(
            sql_in_clause("severity", list(ALERT_SEVERITIES)), name="severity"
        ),
        CheckConstraint(
            sql_in_clause("status", list(ALERT_STATUSES)), name="status"
        ),
        UniqueConstraint(
            "project_id", "alert_key", name="uq_monitoring_alerts_project_key"
        ),
        Index("ix_monitoring_alerts_project_status", "project_id", "status"),
        Index("ix_monitoring_alerts_project_created", "project_id", "created_at"),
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
    alert_key: Mapped[str] = mapped_column(String(160), nullable=False)
    alert_type: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(String(10), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="open", server_default="open"
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    recommended_action: Mapped[str] = mapped_column(Text, nullable=False)
    related_refs: Mapped[list | None] = mapped_column(JSON, nullable=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    acknowledged_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    acknowledged_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    resolved_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    resolution_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    reopened_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


__all__ = [
    "ALERT_SEVERITIES",
    "ALERT_STATUSES",
    "HEALTH_STATUSES",
    "MONITORING_TRIGGERS",
    "MonitoringAlert",
    "ProjectHealthSnapshot",
]
