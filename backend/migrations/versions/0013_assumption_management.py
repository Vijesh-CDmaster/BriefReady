"""Milestone 1B: assumption management linkage.

Revision ID: 0013_assumption_management
Revises: 0012_requirement_review

Additive and reversible: link clarification questions to requirements and
link converted confirmed requirements back to their source assumption.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "0013_assumption_management"
down_revision: str | None = "0012_requirement_review"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "requirements",
        sa.Column("converted_from_id", sa.Uuid(), nullable=True),
    )
    op.create_foreign_key(
        "fk_requirements_converted_from_id_requirements",
        "requirements",
        "requirements",
        ["converted_from_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_requirements_converted_from_id", "requirements", ["converted_from_id"]
    )

    op.add_column(
        "clarification_questions",
        sa.Column("requirement_id", sa.Uuid(), nullable=True),
    )
    op.create_foreign_key(
        "fk_clarification_questions_requirement_id_requirements",
        "clarification_questions",
        "requirements",
        ["requirement_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_clarification_questions_requirement_id",
        "clarification_questions",
        ["requirement_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_clarification_questions_requirement_id", table_name="clarification_questions")
    op.drop_constraint("fk_clarification_questions_requirement_id_requirements", "clarification_questions", type_="foreignkey")
    op.drop_column("clarification_questions", "requirement_id")

    op.drop_index("ix_requirements_converted_from_id", table_name="requirements")
    op.drop_constraint("fk_requirements_converted_from_id_requirements", "requirements", type_="foreignkey")
    op.drop_column("requirements", "converted_from_id")