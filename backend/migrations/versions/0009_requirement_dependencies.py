"""Milestone 5: requirement dependencies."""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0009_requirement_dependencies"
down_revision = "0008_conflict_intelligence"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "requirement_dependencies",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("workspaces.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_requirement_id", sa.Uuid(), sa.ForeignKey("requirements.id", ondelete="CASCADE"), nullable=False),
        sa.Column("target_requirement_id", sa.Uuid(), sa.ForeignKey("requirements.id", ondelete="CASCADE"), nullable=False),
        sa.Column("dependency_type", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="suggested"),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("is_system_suggested", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("source_request_id", sa.Uuid(), sa.ForeignKey("client_requests.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("fingerprint", sa.String(length=40), nullable=True),
        sa.CheckConstraint(
            "dependency_type IN ('blocks','depends_on','related_to','prerequisite')",
            name="ck_requirement_dependencies_dependency_type",
        ),
        sa.CheckConstraint(
            "status IN ('suggested','active','completed','rejected')",
            name="ck_requirement_dependencies_status",
        ),
        sa.CheckConstraint(
            "source_requirement_id <> target_requirement_id",
            name="ck_requirement_dependencies_no_self",
        ),
        sa.UniqueConstraint(
            "source_requirement_id",
            "target_requirement_id",
            "dependency_type",
            name="uq_requirement_dependencies_pair_type",
        ),
    )
    op.create_index("ix_requirement_dependencies_project_id", "requirement_dependencies", ["project_id"])
    op.create_index("ix_requirement_dependencies_source_requirement_id", "requirement_dependencies", ["source_requirement_id"])
    op.create_index("ix_requirement_dependencies_target_requirement_id", "requirement_dependencies", ["target_requirement_id"])
    op.create_index("ix_requirement_dependencies_status", "requirement_dependencies", ["status"])


def downgrade() -> None:
    op.drop_table("requirement_dependencies")