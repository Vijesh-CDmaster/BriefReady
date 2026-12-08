"""Persist a fixed-window request limit for public client invitations.

Revision ID: 0031_client_portal_rate_limit
Revises: 0030_client_invitations
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0031_client_portal_rate_limit"
down_revision: str | None = "0030_client_invitations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "client_invitations",
        sa.Column("request_window_started_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "client_invitations",
        sa.Column(
            "request_count",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("client_invitations", "request_count")
    op.drop_column("client_invitations", "request_window_started_at")
