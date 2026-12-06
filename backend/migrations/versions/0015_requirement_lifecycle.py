"""Milestone 1C: requirement retrieval, review and lifecycle completion.

Revision ID: 0015_requirement_lifecycle
Revises: 0014_conversion_integrity

Additive and reversible: soft-archival columns on requirements and one
additional review action (mark_missing). No existing records are modified.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "0015_requirement_lifecycle"
down_revision: str | None = "0014_conversion_integrity"
branch_labels = None
depends_on = None

_ALL_ACTIONS = (
    "approve",
    "reject",
    "mark_unclear",
    "mark_conflicting",
    "mark_missing",
    "accept_assumption",
    "reject_assumption",
    "reconsider_assumption",
    "converted_to_confirmed",
)

_PREVIOUS_ACTIONS = (
    "approve",
    "reject",
    "mark_unclear",
    "mark_conflicting",
    "accept_assumption",
    "reject_assumption",
    "reconsider_assumption",
    "converted_to_confirmed",
)


def _in(column: str, values) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def upgrade() -> None:
    op.add_column(
        "requirements",
        sa.Column("archived_by_id", sa.Uuid(), nullable=True),
    )
    op.create_foreign_key(
        "fk_requirements_archived_by_id_users",
        "requirements",
        "users",
        ["archived_by_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.add_column(
        "requirements",
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_requirements_archived_at", "requirements", ["archived_at"]
    )

    op.drop_constraint("action", "requirement_decisions", type_="check")
    op.create_check_constraint(
        "action",
        "requirement_decisions",
        _in("action", _ALL_ACTIONS),
    )


def downgrade() -> None:
    op.drop_constraint("action", "requirement_decisions", type_="check")
    op.create_check_constraint(
        "action",
        "requirement_decisions",
        _in("action", _PREVIOUS_ACTIONS),
    )

    op.drop_index("ix_requirements_archived_at", table_name="requirements")
    op.drop_constraint(
        "fk_requirements_archived_by_id_users", "requirements", type_="foreignkey"
    )
    op.drop_column("requirements", "archived_at")
    op.drop_column("requirements", "archived_by_id")