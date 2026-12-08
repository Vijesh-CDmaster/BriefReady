"""Milestone C8: project-wide change impact intelligence.

Revision ID: 0021_change_impact
Revises: 0020_clarification_workflow
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0021_change_impact"
down_revision: str | None = "0020_clarification_workflow"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "change_records",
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
        sa.Column("change_type", sa.String(length=20), nullable=False),
        sa.Column("entity_type", sa.String(length=30), nullable=False),
        sa.Column("entity_id", sa.Uuid(), nullable=True),
        sa.Column(
            "requirement_id",
            sa.Uuid(),
            sa.ForeignKey("requirements.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "clarification_id",
            sa.Uuid(),
            sa.ForeignKey("clarification_questions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("field_name", sa.String(length=60), nullable=True),
        sa.Column("previous_value", sa.JSON(), nullable=True),
        sa.Column("new_value", sa.JSON(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column(
            "source_request_id",
            sa.Uuid(),
            sa.ForeignKey("client_requests.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "author_user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("detected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "change_type IN ('addition','modification','removal','reversion')",
            name="ck_change_records_change_type",
        ),
        sa.CheckConstraint(
            "entity_type IN ('requirement','dependency','clarification','project','brief_section')",
            name="ck_change_records_entity_type",
        ),
    )
    op.create_index(
        "ix_change_records_project_id_created_at",
        "change_records",
        ["project_id", "created_at"],
    )
    op.create_index(
        "ix_change_records_requirement_id", "change_records", ["requirement_id"]
    )
    op.create_index(
        "ix_change_records_entity", "change_records", ["entity_type", "entity_id"]
    )

    op.create_table(
        "change_impacts",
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
            "change_id",
            sa.Uuid(),
            sa.ForeignKey("change_records.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="detected"),
        sa.Column("report", sa.JSON(), nullable=True),
        sa.Column(
            "created_by_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "decided_by_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_reason", sa.Text(), nullable=True),
        sa.Column(
            "applied_to_brief_id",
            sa.Uuid(),
            sa.ForeignKey("briefs.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "status IN ('detected','analysed','under_review','accepted','rejected',"
            "'changes_requested','applied')",
            name="ck_change_impacts_status",
        ),
        sa.UniqueConstraint("change_id", name="uq_change_impacts_change_id"),
    )
    op.create_index("ix_change_impacts_project_id", "change_impacts", ["project_id"])
    op.create_index(
        "ix_change_impacts_status", "change_impacts", ["project_id", "status"]
    )


def downgrade() -> None:
    op.drop_index("ix_change_impacts_status", table_name="change_impacts")
    op.drop_index("ix_change_impacts_project_id", table_name="change_impacts")
    op.drop_table("change_impacts")
    op.drop_index("ix_change_records_entity", table_name="change_records")
    op.drop_index("ix_change_records_requirement_id", table_name="change_records")
    op.drop_index(
        "ix_change_records_project_id_created_at", table_name="change_records"
    )
    op.drop_table("change_records")
