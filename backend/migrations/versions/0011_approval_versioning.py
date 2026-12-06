"""Milestone 2: brief approval and version control (parent links, decision/version refs)."""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0011_approval_versioning"
down_revision = "0010_brief_workflow_tables"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "briefs",
        sa.Column(
            "parent_brief_id",
            sa.Uuid(),
            sa.ForeignKey("briefs.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index("ix_briefs_parent_brief_id", "briefs", ["parent_brief_id"])

    op.add_column(
        "brief_versions",
        sa.Column("status", sa.String(length=20), nullable=False, server_default="draft"),
    )
    op.add_column(
        "brief_versions",
        sa.Column("label", sa.Text(), nullable=True),
    )
    op.add_column(
        "brief_versions",
        sa.Column(
            "parent_version_id",
            sa.Uuid(),
            sa.ForeignKey("brief_versions.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index("ix_brief_versions_parent_version_id", "brief_versions", ["parent_version_id"])

    op.add_column(
        "brief_decisions",
        sa.Column(
            "version_id",
            sa.Uuid(),
            sa.ForeignKey("brief_versions.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "brief_decisions",
        sa.Column("version_number", sa.Integer(), nullable=True),
    )
    op.add_column(
        "brief_decisions",
        sa.Column("from_status", sa.String(length=20), nullable=True),
    )
    op.add_column(
        "brief_decisions",
        sa.Column("to_status", sa.String(length=20), nullable=True),
    )
    op.create_index("ix_brief_decisions_version_id", "brief_decisions", ["version_id"])


def downgrade() -> None:
    op.drop_index("ix_brief_decisions_version_id", table_name="brief_decisions")
    op.drop_column("brief_decisions", "to_status")
    op.drop_column("brief_decisions", "from_status")
    op.drop_column("brief_decisions", "version_number")
    op.drop_column("brief_decisions", "version_id")

    op.drop_index("ix_brief_versions_parent_version_id", table_name="brief_versions")
    op.drop_column("brief_versions", "parent_version_id")
    op.drop_column("brief_versions", "label")
    op.drop_column("brief_versions", "status")

    op.drop_index("ix_briefs_parent_brief_id", table_name="briefs")
    op.drop_column("briefs", "parent_brief_id")