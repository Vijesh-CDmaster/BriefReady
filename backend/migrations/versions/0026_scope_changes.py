"""Scope change records for client-reply comparison.

Revision ID: 0026_scope_changes
Revises: 0025_readiness_breakdown
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0026_scope_changes"
down_revision: str | None = "0025_readiness_breakdown"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "scope_changes",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("workspaces.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("previous_brief_id", sa.Uuid(), sa.ForeignKey("briefs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("new_source_id", sa.Uuid(), sa.ForeignKey("client_requests.id", ondelete="SET NULL"), nullable=True),
        sa.Column("requirement_id", sa.Uuid(), sa.ForeignKey("requirements.id", ondelete="SET NULL"), nullable=True),
        sa.Column("change_category", sa.String(40), nullable=False),
        sa.Column("previous_value", sa.Text(), nullable=True),
        sa.Column("new_value", sa.Text(), nullable=True),
        sa.Column("evidence", sa.Text(), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("review_status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("decided_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_reason", sa.Text(), nullable=True),
        sa.Column("fingerprint", sa.String(80), nullable=False),
        sa.Column("detected_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("extra", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_scope_changes_project_id", "scope_changes", ["project_id"])
    op.create_index("ix_scope_changes_status", "scope_changes", ["project_id", "review_status"])


def downgrade() -> None:
    op.drop_index("ix_scope_changes_status", table_name="scope_changes")
    op.drop_index("ix_scope_changes_project_id", table_name="scope_changes")
    op.drop_table("scope_changes")
