"""Scope intelligence: ambiguities, missing decisions, conflicts and risks."""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0005_scope_findings"
down_revision = "0004_analysis_and_requirements"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "scope_findings",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "project_id",
            sa.Uuid(),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "source_request_id",
            sa.Uuid(),
            sa.ForeignKey("client_requests.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("priority", sa.String(length=10), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False),
        sa.Column("quote", sa.Text(), nullable=True),
        sa.Column("char_start", sa.Integer(), nullable=True),
        sa.Column("char_end", sa.Integer(), nullable=True),
        sa.Column("fingerprint", sa.String(length=80), nullable=False),
        sa.Column("extra", sa.dialects.postgresql.JSONB(), nullable=True),
        sa.Column("status", sa.String(length=12), nullable=False, server_default="open"),
        sa.Column("resolution_reason", sa.Text(), nullable=True),
        sa.Column(
            "resolved_by_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "detected_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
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
            "kind IN ('ambiguity','gap','conflict','risk')", name="kind"
        ),
        sa.CheckConstraint(
            "status IN ('open','resolved','dismissed')", name="status"
        ),
        sa.CheckConstraint(
            "priority IN ('blocker','high','medium','low')", name="priority"
        ),
        sa.CheckConstraint(
            "char_end IS NULL OR char_start IS NULL OR char_end > char_start",
            name="span_order",
        ),
        sa.UniqueConstraint(
            "project_id", "fingerprint", name="uq_scope_findings_fingerprint"
        ),
    )
    op.create_index("ix_scope_findings_project_id", "scope_findings", ["project_id"])
    op.create_index(
        "ix_scope_findings_kind", "scope_findings", ["project_id", "kind"]
    )

    # A resolved finding must carry a reason: decisions stay auditable.
    op.execute(
        """
        CREATE OR REPLACE FUNCTION scope_findings_require_reason()
        RETURNS trigger AS $$
        BEGIN
            IF NEW.status IN ('resolved','dismissed')
               AND (NEW.resolution_reason IS NULL OR length(btrim(NEW.resolution_reason)) < 3) THEN
                RAISE EXCEPTION 'A resolved or dismissed finding requires a reason.';
            END IF;
            IF NEW.status = 'open' THEN
                NEW.resolved_at := NULL;
                NEW.resolved_by_id := NULL;
                NEW.resolution_reason := NULL;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_scope_findings_require_reason
        BEFORE INSERT OR UPDATE ON scope_findings
        FOR EACH ROW EXECUTE FUNCTION scope_findings_require_reason();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_scope_findings_require_reason ON scope_findings")
    op.execute("DROP FUNCTION IF EXISTS scope_findings_require_reason()")
    op.drop_index("ix_scope_findings_kind", table_name="scope_findings")
    op.drop_index("ix_scope_findings_project_id", table_name="scope_findings")
    op.drop_table("scope_findings")
