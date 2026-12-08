"""Add readiness breakdown JSON column to briefs.

Revision ID: 0025_readiness_breakdown
Revises: 0024_uploaded_documents
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0025_readiness_breakdown"
down_revision: str | None = "0024_uploaded_documents"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("briefs", sa.Column("readiness_breakdown", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("briefs", "readiness_breakdown")
