"""Milestone 1B.2: assumption conversion and transition integrity fixes.

Revision ID: 0014_assumption_conversion_integrity
Revises: 0013_assumption_management

Additive and reversible: extend the requirement-decision action check
constraint to include the conversion and reconsideration actions, and add a
unique index on requirements.converted_from_id so an assumption cannot be
converted more than once. No existing records are modified.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "0014_conversion_integrity"
down_revision: str | None = "0013_assumption_management"
branch_labels = None
depends_on = None

_ALL_ACTIONS = (
    "approve",
    "reject",
    "mark_unclear",
    "mark_conflicting",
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
)


def _in(column: str, values) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def upgrade() -> None:
    op.drop_constraint(
        "action", "requirement_decisions", type_="check"
    )
    op.create_check_constraint(
        "action",
        "requirement_decisions",
        _in("action", _ALL_ACTIONS),
    )

    op.create_index(
        "uq_requirements_converted_from_id",
        "requirements",
        ["converted_from_id"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("uq_requirements_converted_from_id", table_name="requirements")

    op.drop_constraint(
        "action", "requirement_decisions", type_="check"
    )
    op.create_check_constraint(
        "action",
        "requirement_decisions",
        _in("action", _PREVIOUS_ACTIONS),
    )