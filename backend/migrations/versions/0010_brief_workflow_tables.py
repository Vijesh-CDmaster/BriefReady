"""Milestone 6: brief workflow tables (briefs, clarification_questions, brief_versions, brief_decisions)."""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0010_brief_workflow_tables"
down_revision = "0009_requirement_dependencies"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "briefs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("workspaces.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("analysis_run_id", sa.Uuid(), sa.ForeignKey("analysis_runs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("overview", sa.Text(), nullable=True),
        sa.Column("business_objective", sa.Text(), nullable=True),
        sa.Column("target_users", sa.Text(), nullable=True),
        sa.Column("confirmed_deliverables", sa.JSON(), nullable=True),
        sa.Column("functional_requirements", sa.JSON(), nullable=True),
        sa.Column("non_functional_requirements", sa.JSON(), nullable=True),
        sa.Column("technical_requirements", sa.JSON(), nullable=True),
        sa.Column("design_requirements", sa.JSON(), nullable=True),
        sa.Column("content_requirements", sa.JSON(), nullable=True),
        sa.Column("integrations", sa.JSON(), nullable=True),
        sa.Column("client_responsibilities", sa.JSON(), nullable=True),
        sa.Column("developer_responsibilities", sa.JSON(), nullable=True),
        sa.Column("deadlines", sa.JSON(), nullable=True),
        sa.Column("budget", sa.JSON(), nullable=True),
        sa.Column("constraints", sa.JSON(), nullable=True),
        sa.Column("exclusions", sa.JSON(), nullable=True),
        sa.Column("unclear", sa.JSON(), nullable=True),
        sa.Column("missing", sa.JSON(), nullable=True),
        sa.Column("conflicts", sa.JSON(), nullable=True),
        sa.Column("acceptance_criteria", sa.JSON(), nullable=True),
        sa.Column("definition_of_done", sa.JSON(), nullable=True),
        sa.Column("pending_approvals", sa.JSON(), nullable=True),
        sa.Column("deliverables_checklist", sa.JSON(), nullable=True),
        sa.Column("readiness_score", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="draft"),
        sa.Column("created_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_briefs_project_id", "briefs", ["project_id"])

    op.create_table(
        "clarification_questions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("workspaces.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("analysis_run_id", sa.Uuid(), sa.ForeignKey("analysis_runs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("finding_id", sa.Uuid(), sa.ForeignKey("scope_findings.id", ondelete="SET NULL"), nullable=True),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("priority", sa.String(length=10), nullable=False),
        sa.Column("answer_options", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(length=12), nullable=False, server_default="open"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_clarification_questions_project_id", "clarification_questions", ["project_id"])

    op.create_table(
        "brief_versions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("brief_id", sa.Uuid(), sa.ForeignKey("briefs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=True),
        sa.Column("created_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("reason", sa.Text(), nullable=True),
    )
    op.create_index("ix_brief_versions_brief_id", "brief_versions", ["brief_id"])

    op.create_table(
        "brief_decisions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("brief_id", sa.Uuid(), sa.ForeignKey("briefs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("action", sa.String(length=40), nullable=False),
        sa.Column("entity_type", sa.String(length=40), nullable=True),
        sa.Column("entity_id", sa.Uuid(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_brief_decisions_brief_id", "brief_decisions", ["brief_id"])


def downgrade() -> None:
    op.drop_table("brief_decisions")
    op.drop_table("brief_versions")
    op.drop_table("clarification_questions")
    op.drop_table("briefs")