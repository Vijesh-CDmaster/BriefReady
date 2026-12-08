"""Milestone C10: intelligent project monitoring and health management.

Revision ID: 0023_project_monitoring
Revises: 0022_risk_intelligence
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0023_project_monitoring"
down_revision: str | None = "0022_risk_intelligence"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "project_health_snapshots",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "workspace_id",
            sa.Uuid(),
            sa.ForeignKey("workspaces.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "project_id",
            sa.Uuid(),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("overall_status", sa.String(length=24), nullable=False, server_default="attention_required"),
        sa.Column("score", sa.Integer(), nullable=True),
        sa.Column("dimensions", sa.JSON(), nullable=True),
        sa.Column("reasons", sa.JSON(), nullable=True),
        sa.Column("alert_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "evaluated_by_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("trigger", sa.String(length=16), nullable=False, server_default="manual"),
        sa.Column("data_freshness", sa.String(length=16), nullable=False, server_default="fresh"),
        sa.Column("fingerprint", sa.String(length=64), nullable=True),
        sa.Column("source_summary", sa.JSON(), nullable=True),
        sa.Column("recommended_actions", sa.JSON(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "overall_status IN ('healthy','attention_required','critical')",
            name="ck_project_health_snapshots_overall_status",
        ),
        sa.CheckConstraint(
            "trigger IN ('manual','event','scheduled')",
            name="ck_project_health_snapshots_trigger",
        ),
    )
    op.create_index(
        "ix_project_health_snapshots_project_created",
        "project_health_snapshots",
        ["project_id", "created_at"],
    )
    op.create_index(
        "ix_project_health_snapshots_project_evaluated",
        "project_health_snapshots",
        ["project_id", "evaluated_at"],
    )

    op.create_table(
        "monitoring_alerts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "workspace_id",
            sa.Uuid(),
            sa.ForeignKey("workspaces.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "project_id",
            sa.Uuid(),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("alert_key", sa.String(length=160), nullable=False),
        sa.Column("alert_type", sa.String(length=40), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("severity", sa.String(length=10), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="open"),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("recommended_action", sa.Text(), nullable=False),
        sa.Column("related_refs", sa.JSON(), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "acknowledged_by_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "resolved_by_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolution_reason", sa.Text(), nullable=True),
        sa.Column("reopened_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "severity IN ('critical','high','medium','low')",
            name="ck_monitoring_alerts_severity",
        ),
        sa.CheckConstraint(
            "status IN ('open','acknowledged','resolved','reopened')",
            name="ck_monitoring_alerts_status",
        ),
        sa.UniqueConstraint("project_id", "alert_key", name="uq_monitoring_alerts_project_key"),
    )
    op.create_index(
        "ix_monitoring_alerts_project_status",
        "monitoring_alerts",
        ["project_id", "status"],
    )
    op.create_index(
        "ix_monitoring_alerts_project_created",
        "monitoring_alerts",
        ["project_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_monitoring_alerts_project_created", table_name="monitoring_alerts")
    op.drop_index("ix_monitoring_alerts_project_status", table_name="monitoring_alerts")
    op.drop_table("monitoring_alerts")
    op.drop_index(
        "ix_project_health_snapshots_project_evaluated", table_name="project_health_snapshots"
    )
    op.drop_index(
        "ix_project_health_snapshots_project_created", table_name="project_health_snapshots"
    )
    op.drop_table("project_health_snapshots")
