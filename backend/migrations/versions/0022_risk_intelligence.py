"""Milestone C9: intelligent project risk prediction and management.

Revision ID: 0022_risk_intelligence
Revises: 0021_change_impact
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0022_risk_intelligence"
down_revision: str | None = "0021_change_impact"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "risk_records",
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
        sa.Column("source_key", sa.String(length=160), nullable=False),
        sa.Column("source_kind", sa.String(length=40), nullable=False),
        sa.Column("category", sa.String(length=30), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("root_cause", sa.Text(), nullable=True),
        sa.Column(
            "requirement_id",
            sa.Uuid(),
            sa.ForeignKey("requirements.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "finding_id",
            sa.Uuid(),
            sa.ForeignKey("scope_findings.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "clarification_id",
            sa.Uuid(),
            sa.ForeignKey("clarification_questions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "change_id",
            sa.Uuid(),
            sa.ForeignKey("change_records.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "brief_id",
            sa.Uuid(),
            sa.ForeignKey("briefs.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "source_request_id",
            sa.Uuid(),
            sa.ForeignKey("client_requests.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("affected_requirement_ids", sa.JSON(), nullable=True),
        sa.Column("affected_deliverables", sa.JSON(), nullable=True),
        sa.Column("evidence_refs", sa.JSON(), nullable=True),
        sa.Column("likelihood", sa.String(length=10), nullable=False, server_default="unknown"),
        sa.Column("impact", sa.String(length=10), nullable=False, server_default="unknown"),
        sa.Column("severity", sa.String(length=10), nullable=False, server_default="unknown"),
        sa.Column("priority", sa.String(length=12), nullable=False, server_default="unspecified"),
        sa.Column("score", sa.Integer(), nullable=True),
        sa.Column("confidence", sa.String(length=10), nullable=False, server_default="low"),
        sa.Column("confidence_reason", sa.Text(), nullable=True),
        sa.Column(
            "scoring_method", sa.String(length=40), nullable=False, server_default="deterministic_v1"
        ),
        sa.Column("scoring", sa.JSON(), nullable=True),
        sa.Column("recommendation", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="detected"),
        sa.Column(
            "owner_user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("mitigation_plan", sa.Text(), nullable=True),
        sa.Column("mitigation_links", sa.JSON(), nullable=True),
        sa.Column(
            "mitigation_planned_by_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("mitigation_planned_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("decision_reason", sa.Text(), nullable=True),
        sa.Column(
            "decided_by_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("detected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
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
            "category IN ('requirements','evidence','clarification','scope',"
            "'dependencies','brief','change','findings')",
            name="ck_risk_records_category",
        ),
        sa.CheckConstraint(
            "likelihood IN ('high','medium','low','unknown')",
            name="ck_risk_records_likelihood",
        ),
        sa.CheckConstraint(
            "severity IN ('critical','high','medium','low','unknown')",
            name="ck_risk_records_severity",
        ),
        sa.CheckConstraint(
            "priority IN ('critical','high','medium','low','unspecified')",
            name="ck_risk_records_priority",
        ),
        sa.CheckConstraint(
            "status IN ('detected','assessed','under_review','mitigation_planned',"
            "'monitoring','resolved','accepted','reopened')",
            name="ck_risk_records_status",
        ),
        sa.UniqueConstraint("project_id", "source_key", name="uq_risk_records_source_key"),
    )
    op.create_index(
        "ix_risk_records_project_id_created_at",
        "risk_records",
        ["project_id", "created_at"],
    )
    op.create_index(
        "ix_risk_records_project_status", "risk_records", ["project_id", "status"]
    )
    op.create_index(
        "ix_risk_records_project_severity", "risk_records", ["project_id", "severity"]
    )
    op.create_index(
        "ix_risk_records_requirement_id", "risk_records", ["requirement_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_risk_records_requirement_id", table_name="risk_records")
    op.drop_index("ix_risk_records_project_severity", table_name="risk_records")
    op.drop_index("ix_risk_records_project_status", table_name="risk_records")
    op.drop_index(
        "ix_risk_records_project_id_created_at", table_name="risk_records"
    )
    op.drop_table("risk_records")
