"""Milestone 1D: requirement integrity, concurrency and client reply evidence.

Revision ID: 0016_requirement_integrity
Revises: 0015_requirement_lifecycle
Create Date: 2026-12-06
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016_requirement_integrity"
down_revision: str | None = "0015_requirement_lifecycle"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Optimistic concurrency: version column on requirements.
    op.add_column(
        "requirements",
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
    )

    # Client reply linkage on clarification questions.
    op.add_column(
        "clarification_questions",
        sa.Column("reply_source_id", sa.Uuid(), nullable=True),
    )
    op.add_column(
        "clarification_questions",
        sa.Column("replied_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "clarification_questions",
        sa.Column("replied_by_id", sa.Uuid(), nullable=True),
    )
    op.create_foreign_key(
        "fk_clarification_questions_reply_source_id_client_requests",
        "clarification_questions",
        "client_requests",
        ["reply_source_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_clarification_questions_replied_by_id_users",
        "clarification_questions",
        "users",
        ["replied_by_id"],
        ["id"],
        ondelete="SET NULL",
    )

    # Database-level protection for requirement_decisions (append-only).
    op.execute(
        sa.text(
            """
            CREATE FUNCTION prevent_requirement_decision_mutation()
            RETURNS trigger AS $$
            BEGIN
                IF TG_OP = 'DELETE' THEN
                    RAISE EXCEPTION 'requirement_decisions cannot be deleted';
                END IF;
                RAISE EXCEPTION 'requirement_decisions cannot be updated';
            END;
            $$ LANGUAGE plpgsql;
            """
        )
    )
    op.execute(
        sa.text(
            """
            CREATE TRIGGER trg_requirement_decisions_protect
            BEFORE UPDATE OR DELETE ON requirement_decisions
            FOR EACH ROW EXECUTE FUNCTION prevent_requirement_decision_mutation();
            """
        )
    )


def downgrade() -> None:
    op.execute(
        sa.text("DROP TRIGGER IF EXISTS trg_requirement_decisions_protect ON requirement_decisions")
    )
    op.execute(sa.text("DROP FUNCTION IF EXISTS prevent_requirement_decision_mutation()"))

    op.drop_constraint(
        "fk_clarification_questions_replied_by_id_users",
        "clarification_questions",
        type_="foreignkey",
    )
    op.drop_constraint(
        "fk_clarification_questions_reply_source_id_client_requests",
        "clarification_questions",
        type_="foreignkey",
    )
    op.drop_column("clarification_questions", "replied_by_id")
    op.drop_column("clarification_questions", "replied_at")
    op.drop_column("clarification_questions", "reply_source_id")
    op.drop_column("requirements", "version")
PYEOF
echo done