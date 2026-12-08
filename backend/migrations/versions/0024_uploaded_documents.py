"""Milestone: uploaded document sources.

Revision ID: 0024_uploaded_documents
Revises: 0023_project_monitoring
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0024_uploaded_documents"
down_revision: str | None = "0023_project_monitoring"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("client_requests", sa.Column("file_name", sa.String(length=255), nullable=True))
    op.add_column("client_requests", sa.Column("file_size", sa.Integer(), nullable=True))
    op.add_column("client_requests", sa.Column("file_content_type", sa.String(length=120), nullable=True))
    op.add_column("client_requests", sa.Column("file_sha256", sa.String(length=64), nullable=True))
    op.add_column("client_requests", sa.Column("file_storage_path", sa.String(length=500), nullable=True))


def downgrade() -> None:
    op.drop_column("client_requests", "file_storage_path")
    op.drop_column("client_requests", "file_sha256")
    op.drop_column("client_requests", "file_content_type")
    op.drop_column("client_requests", "file_size")
    op.drop_column("client_requests", "file_name")
