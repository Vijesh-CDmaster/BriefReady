"""Readiness history snapshots.

Revision ID: 0027_readiness_history
Revises: 0026_scope_changes
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0027_readiness_history"
down_revision: str | None = "0026_scope_changes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "readiness_history",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("workspaces.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("brief_id", sa.Uuid(), sa.ForeignKey("briefs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("scope_change_id", sa.Uuid(), sa.ForeignKey("scope_changes.id", ondelete="SET NULL"), nullable=True),
        sa.Column("previous_score", sa.Integer(), nullable=True),
        sa.Column("new_score", sa.Integer(), nullable=False),
        sa.Column("previous_breakdown", sa.JSON(), nullable=True),
        sa.Column("new_breakdown", sa.JSON(), nullable=True),
        sa.Column("trigger", sa.String(), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("system_generated", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("explanation", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint(
            "brief_id",
            "trigger",
            name="uq_readiness_history_brief_trigger",
        ),
        sa.UniqueConstraint(
            "scope_change_id",
            "trigger",
            name="uq_readiness_history_scope_change_trigger",
        ),
    )
    op.create_index("ix_readiness_history_project_id", "readiness_history", ["project_id"])


def downgrade() -> None:
    op.drop_index("ix_readiness_history_project_id", table_name="readiness_history")
    op.drop_table("readiness_history")
