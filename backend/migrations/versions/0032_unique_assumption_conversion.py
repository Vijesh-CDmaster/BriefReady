"""Enforce one confirmed requirement per converted assumption.

Revision ID: 0032_unique_conversion
Revises: 0031_client_portal_rate_limit
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0032_unique_conversion"
down_revision: str | None = "0031_client_portal_rate_limit"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    connection = op.get_bind()
    indexes = {
        index["name"]: index
        for index in sa.inspect(connection).get_indexes("requirements")
    }
    unique_index = indexes.get("uq_requirements_converted_from_id")
    if unique_index is None or not unique_index.get("unique"):
        duplicate = connection.execute(
            sa.text(
                "SELECT converted_from_id "
                "FROM requirements "
                "WHERE converted_from_id IS NOT NULL "
                "GROUP BY converted_from_id "
                "HAVING COUNT(*) > 1 "
                "LIMIT 1"
            )
        ).first()
        if duplicate is not None:
            raise RuntimeError(
                "Cannot enforce one conversion per assumption: duplicate conversions exist."
            )
        if unique_index is not None:
            op.drop_index(
                "uq_requirements_converted_from_id", table_name="requirements"
            )
        op.create_index(
            "uq_requirements_converted_from_id",
            "requirements",
            ["converted_from_id"],
            unique=True,
        )

    if "ix_requirements_converted_from_id" in indexes:
        op.drop_index("ix_requirements_converted_from_id", table_name="requirements")


def downgrade() -> None:
    op.drop_index("uq_requirements_converted_from_id", table_name="requirements")
    op.create_index(
        "ix_requirements_converted_from_id",
        "requirements",
        ["converted_from_id"],
    )