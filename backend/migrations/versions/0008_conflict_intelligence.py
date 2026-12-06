"""Milestone 4: conflict intelligence fields."""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0008_conflict_intelligence"
down_revision = "0007_missing_information"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "scope_findings",
        sa.Column("conflict_category", sa.String(length=40), nullable=True),
    )
    op.add_column(
        "scope_findings",
        sa.Column(
            "related_requirement_id",
            sa.Uuid(),
            sa.ForeignKey("requirements.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )

    op.create_index(
        "ix_scope_findings_related_requirement_id",
        "scope_findings",
        ["related_requirement_id"],
    )

    op.execute("ALTER TABLE scope_findings DROP CONSTRAINT IF EXISTS conflict_category")
    op.execute("ALTER TABLE scope_findings DROP CONSTRAINT IF EXISTS ck_scope_findings_conflict_category")
    op.create_check_constraint(
        "conflict_category",
        "scope_findings",
        "conflict_category IS NULL OR conflict_category IN "
        "('conflicting_deadlines','conflicting_budget',"
        "'conflicting_functional_requirements','conflicting_scope_boundaries',"
        "'conflicting_technical_constraints','conflicting_performance_expectations',"
        "'conflicting_deliverables','conflicting_permissions',"
        "'contradictory_requirements')",
    )


def downgrade() -> None:
    op.execute("ALTER TABLE scope_findings DROP CONSTRAINT IF EXISTS ck_scope_findings_conflict_category")
    op.execute("ALTER TABLE scope_findings DROP CONSTRAINT IF EXISTS conflict_category")
    op.drop_index("ix_scope_findings_related_requirement_id", table_name="scope_findings")
    op.drop_column("scope_findings", "related_requirement_id")
    op.drop_column("scope_findings", "conflict_category")