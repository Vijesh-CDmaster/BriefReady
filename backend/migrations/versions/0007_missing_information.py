"""Milestone 3: missing information importance and not-applicable status."""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0007_missing_information"
down_revision = "0006_ambiguity_intelligence"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "scope_findings",
        sa.Column("importance", sa.String(length=20), nullable=True),
    )

    op.create_index(
        "ix_scope_findings_importance", "scope_findings", ["project_id", "importance"]
    )

    # Update status CHECK to include not_applicable.
    op.execute("ALTER TABLE scope_findings DROP CONSTRAINT IF EXISTS status")
    op.execute("ALTER TABLE scope_findings DROP CONSTRAINT IF EXISTS ck_scope_findings_status")
    op.create_check_constraint(
        "status",
        "scope_findings",
        "status IN ('open','under_review','resolved','dismissed','not_applicable')",
    )

    op.create_check_constraint(
        "importance",
        "scope_findings",
        "importance IS NULL OR importance IN ('required','recommended','optional','not_applicable')",
    )


def downgrade() -> None:
    op.execute("ALTER TABLE scope_findings DROP CONSTRAINT IF EXISTS ck_scope_findings_importance")
    op.execute("ALTER TABLE scope_findings DROP CONSTRAINT IF EXISTS importance")
    op.execute("ALTER TABLE scope_findings DROP CONSTRAINT IF EXISTS ck_scope_findings_status")
    op.execute("ALTER TABLE scope_findings DROP CONSTRAINT IF EXISTS status")
    op.create_check_constraint(
        "status",
        "scope_findings",
        "status IN ('open','under_review','resolved','dismissed')",
    )
    op.drop_index("ix_scope_findings_importance", table_name="scope_findings")
    op.drop_column("scope_findings", "importance")