"""Milestone C4: document source metadata (page/section/offset map).

Revision ID: 0017_document_source_metadata
Revises: 0016_requirement_integrity
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0017_document_source_metadata"
down_revision: str | None = "0016_requirement_integrity"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "client_requests",
        sa.Column("source_metadata", sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("client_requests", "source_metadata")
