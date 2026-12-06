"""Milestone 2: ambiguity intelligence fields and lifecycle."""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0006_ambiguity_intelligence"
down_revision = "0005_scope_findings"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # New columns for ambiguity intelligence.
    op.add_column(
        "scope_findings",
        sa.Column("severity", sa.String(length=10), nullable=True),
    )
    op.add_column(
        "scope_findings",
        sa.Column("ambiguity_category", sa.String(length=40), nullable=True),
    )
    op.add_column(
        "scope_findings",
        sa.Column(
            "requirement_id",
            sa.Uuid(),
            sa.ForeignKey("requirements.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "scope_findings",
        sa.Column(
            "reviewed_by_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "scope_findings",
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_index(
        "ix_scope_findings_requirement_id", "scope_findings", ["requirement_id"]
    )
    op.create_index(
        "ix_scope_findings_severity", "scope_findings", ["project_id", "severity"]
    )

    # Update status CHECK to include under_review.
    op.execute("ALTER TABLE scope_findings DROP CONSTRAINT IF EXISTS status")
    op.execute("ALTER TABLE scope_findings DROP CONSTRAINT IF EXISTS ck_scope_findings_status")
    op.create_check_constraint(
        "status",
        "scope_findings",
        "status IN ('open','under_review','resolved','dismissed')",
    )

    # Severity / category CHECK constraints.
    op.create_check_constraint(
        "severity",
        "scope_findings",
        "severity IS NULL OR severity IN ('critical','high','medium','low')",
    )
    op.create_check_constraint(
        "ambiguity_category",
        "scope_findings",
        "ambiguity_category IS NULL OR ambiguity_category IN "
        "('unclear_functionality','vague_language','missing_acceptance_criteria',"
        "'unclear_scope_boundary','unspecified_behavior','unclear_roles_permissions',"
        "'unclear_deliverables','unclear_technical_expectations','unclear_constraints')",
    )

    # Backfill severity from priority for existing rows.
    op.execute(
        "UPDATE scope_findings SET severity = CASE priority "
        "WHEN 'blocker' THEN 'critical' WHEN 'high' THEN 'high' "
        "WHEN 'medium' THEN 'medium' ELSE 'low' END "
        "WHERE severity IS NULL"
    )


def downgrade() -> None:
    op.drop_constraint("ambiguity_category", "scope_findings", type_="check")
    op.drop_constraint("severity", "scope_findings", type_="check")
    op.drop_constraint("status", "scope_findings", type_="check")
    op.create_check_constraint(
        "status",
        "scope_findings",
        "status IN ('open','resolved','dismissed')",
    )
    op.drop_index("ix_scope_findings_severity", table_name="scope_findings")
    op.drop_index("ix_scope_findings_requirement_id", table_name="scope_findings")
    op.drop_column("scope_findings", "reviewed_at")
    op.drop_column("scope_findings", "reviewed_by_id")
    op.drop_column("scope_findings", "requirement_id")
    op.drop_column("scope_findings", "ambiguity_category")
    op.drop_column("scope_findings", "severity")
