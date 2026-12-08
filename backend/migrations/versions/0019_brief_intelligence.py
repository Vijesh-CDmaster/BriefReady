"""Milestone C6: intelligent brief sections, validation and completeness.

Revision ID: 0019_brief_intelligence
Revises: 0018_quality_intelligence
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0019_brief_intelligence"
down_revision: str | None = "0018_quality_intelligence"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("briefs", sa.Column("sections", sa.JSON(), nullable=True))
    op.add_column("briefs", sa.Column("validation", sa.JSON(), nullable=True))
    op.add_column(
        "briefs", sa.Column("completeness_score", sa.Integer(), nullable=True)
    )
    op.add_column("briefs", sa.Column("generation_meta", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("briefs", "generation_meta")
    op.drop_column("briefs", "completeness_score")
    op.drop_column("briefs", "validation")
    op.drop_column("briefs", "sections")
