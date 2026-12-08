"""Milestone C5: requirement quality intelligence findings.

Revision ID: 0018_quality_intelligence
Revises: 0017_document_source_metadata
Create Date: 2026-12-07
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0018_quality_intelligence"
down_revision: str | None = "0017_document_source_metadata"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OLD_KINDS = "('ambiguity','gap','conflict','risk')"
_NEW_KINDS = "('ambiguity','gap','conflict','risk','quality')"


def upgrade() -> None:
    op.drop_constraint("kind", "scope_findings", type_="check")
    op.create_check_constraint("kind", "scope_findings", f"kind IN {_NEW_KINDS}")


def downgrade() -> None:
    op.drop_constraint("kind", "scope_findings", type_="check")
    op.create_check_constraint("kind", "scope_findings", f"kind IN {_OLD_KINDS}")
