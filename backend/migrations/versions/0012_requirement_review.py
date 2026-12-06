"""Milestone 1A: requirement review decisions and audit history.

Revision ID: 0012_requirement_review
Revises: 0011_approval_versioning

Additive and reversible: three new nullable columns on ``requirements`` plus a
new append-only ``requirement_decisions`` table. No existing table, column or
row is dropped or rewritten.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "0012_requirement_review"
down_revision: str | None = "0011_approval_versioning"
branch_labels = None
depends_on = None

REVIEW_ACTIONS = (
    "approve",
    "reject",
    "mark_unclear",
    "mark_conflicting",
    "accept_assumption",
    "reject_assumption",
)
REQUIREMENT_STATUSES = (
    "confirmed", "unclear", "missing", "suggested", "assumption",
    "conflicting", "approved", "rejected", "to_be_confirmed",
)


def _in(column: str, values) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def upgrade() -> None:
    op.add_column(
        "requirements",
        sa.Column("reviewed_by_id", sa.Uuid(), nullable=True),
    )
    op.create_foreign_key(
        "fk_requirements_reviewed_by_id_users",
        "requirements",
        "users",
        ["reviewed_by_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.add_column(
        "requirements",
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "requirements",
        sa.Column("review_note", sa.Text(), nullable=True),
    )

    op.create_table(
        "requirement_decisions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("requirement_id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("action", sa.String(length=40), nullable=False),
        sa.Column("previous_status", sa.String(length=20), nullable=True),
        sa.Column("new_status", sa.String(length=20), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["requirement_id"],
            ["requirements.id"],
            name="fk_requirement_decisions_requirement_id_requirements",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name="fk_requirement_decisions_workspace_id_workspaces",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_requirement_decisions_project_id_projects",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name="fk_requirement_decisions_actor_user_id_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_requirement_decisions"),
    )
    op.create_check_constraint(
        "action",
        "requirement_decisions",
        _in("action", REVIEW_ACTIONS),
    )
    op.create_check_constraint(
        "previous_status",
        "requirement_decisions",
        "previous_status IS NULL OR " + _in("previous_status", REQUIREMENT_STATUSES),
    )
    op.create_check_constraint(
        "new_status",
        "requirement_decisions",
        _in("new_status", REQUIREMENT_STATUSES),
    )
    op.create_index(
        "ix_requirement_decisions_requirement_id_created_at",
        "requirement_decisions",
        ["requirement_id", "created_at"],
    )
    op.create_index(
        "ix_requirement_decisions_project_id",
        "requirement_decisions",
        ["project_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_requirement_decisions_project_id", table_name="requirement_decisions")
    op.drop_index("ix_requirement_decisions_requirement_id_created_at", table_name="requirement_decisions")
    op.drop_table("requirement_decisions")

    op.drop_column("requirements", "review_note")
    op.drop_column("requirements", "reviewed_at")
    op.drop_constraint("fk_requirements_reviewed_by_id_users", "requirements", type_="foreignkey")
    op.drop_column("requirements", "reviewed_by_id")