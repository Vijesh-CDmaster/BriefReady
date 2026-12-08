"""Milestone C7: client clarification review workflow.

Revision ID: 0020_clarification_workflow
Revises: 0019_brief_intelligence
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0020_clarification_workflow"
down_revision: str | None = "0019_brief_intelligence"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # The lifecycle gains longer statuses than the original varchar(12).
    op.alter_column(
        "clarification_questions",
        "status",
        existing_type=sa.String(length=12),
        type_=sa.String(length=30),
        existing_nullable=False,
        existing_server_default="open",
        server_default="draft",
    )
    op.add_column(
        "clarification_questions", sa.Column("why_clarification", sa.Text(), nullable=True)
    )
    op.add_column(
        "clarification_questions",
        sa.Column("impact_if_unanswered", sa.Text(), nullable=True),
    )
    op.add_column(
        "clarification_questions",
        sa.Column("suggested_format", sa.String(length=200), nullable=True),
    )
    op.add_column(
        "clarification_questions",
        sa.Column(
            "source_request_id",
            sa.Uuid(),
            sa.ForeignKey("client_requests.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "clarification_questions", sa.Column("source_key", sa.String(length=160), nullable=True)
    )
    op.add_column(
        "clarification_questions",
        sa.Column(
            "created_by_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "clarification_questions",
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "clarification_questions",
        sa.Column(
            "submitted_by_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "clarification_questions", sa.Column("response_state", sa.String(length=20), nullable=True)
    )
    op.add_column(
        "clarification_questions",
        sa.Column(
            "decided_by_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "clarification_questions",
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "clarification_questions", sa.Column("decision_reason", sa.Text(), nullable=True)
    )
    op.add_column("clarification_questions", sa.Column("impact", sa.JSON(), nullable=True))
    op.create_index(
        "ix_clarification_questions_project_status",
        "clarification_questions",
        ["project_id", "status"],
    )

    op.create_table(
        "clarification_responses",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "workspace_id",
            sa.Uuid(),
            sa.ForeignKey("workspaces.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "project_id",
            sa.Uuid(),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "question_id",
            sa.Uuid(),
            sa.ForeignKey("clarification_questions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "source_request_id",
            sa.Uuid(),
            sa.ForeignKey("client_requests.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "answered_by_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "response_state", sa.String(length=20), nullable=False, server_default="answered"
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("source_request_id", name="uq_clarification_responses_source"),
    )
    op.create_index(
        "ix_clarification_responses_question_id",
        "clarification_responses",
        ["question_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_clarification_responses_question_id", table_name="clarification_responses"
    )
    op.drop_table("clarification_responses")
    op.drop_index(
        "ix_clarification_questions_project_status", table_name="clarification_questions"
    )
    for column in (
        "impact",
        "decision_reason",
        "decided_at",
        "decided_by_id",
        "response_state",
        "submitted_by_id",
        "submitted_at",
        "created_by_id",
        "source_key",
        "source_request_id",
        "suggested_format",
        "impact_if_unanswered",
        "why_clarification",
    ):
        op.drop_column("clarification_questions", column)
    op.alter_column(
        "clarification_questions",
        "status",
        existing_type=sa.String(length=30),
        type_=sa.String(length=12),
        existing_nullable=False,
        existing_server_default="draft",
        server_default="open",
    )
