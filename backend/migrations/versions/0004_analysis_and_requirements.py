"""Analysis runs, requirements, deterministic evidence and their guards.

Revision ID: 0004_analysis_and_requirements
Revises: 0003_password_reset_tokens

Additive and reversible: four new tables plus two PostgreSQL triggers. No
existing table, column or row is touched.

The triggers are the database half of the product rule: the LLM proposes,
deterministic code verifies, a human approves. They refuse a confirming status
without a verified quotation, recompute every verified quotation from the
preserved source text so a fabricated offset cannot pass, and freeze a verified
span against later edits.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_analysis_and_requirements"
down_revision: str | None = "0003_password_reset_tokens"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

REQUIREMENT_STATUSES = (
    "confirmed", "unclear", "missing", "suggested", "assumption",
    "conflicting", "approved", "rejected", "to_be_confirmed",
)
REQUIREMENT_CATEGORIES = (
    "objective", "deliverable", "feature", "functional", "non_functional",
    "tech_constraint", "integration", "role", "workflow", "deadline", "budget",
    "responsibility", "content_asset", "acceptance_criteria", "exclusion",
    "design_preference", "output_format",
)
PROVENANCES = ("ai", "rule", "human")
EVIDENCE_STATUSES = ("verified", "interpretive", "unverified", "rejected")
EVIDENCE_MATCHES = ("exact", "normalized", "none")
ENGINES = ("ai", "rule", "hybrid")
ANALYSIS_STATUSES = ("running", "succeeded", "failed")


def _in(column: str, values: Sequence[str]) -> str:
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


def _timestamps() -> list[sa.Column]:
    return [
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
    ]


def upgrade() -> None:
    """Create the analysis tables and enforce evidence at the database."""
    op.create_table(
        "analysis_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("source_request_id", sa.Uuid(), nullable=False),
        sa.Column(
            "engine", sa.String(length=16), nullable=False, server_default="rule"
        ),
        sa.Column(
            "status", sa.String(length=16), nullable=False, server_default="running"
        ),
        sa.Column(
            "ai_available", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column("ai_model", sa.String(length=120), nullable=True),
        sa.Column("notice", sa.String(length=200), nullable=True),
        sa.Column("failure_code", sa.String(length=40), nullable=True),
        sa.Column("failure_message", sa.String(length=300), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column(
            "requirement_count", sa.Integer(), nullable=False, server_default="0"
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name="fk_analysis_runs_workspace_id_workspaces",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_analysis_runs_project_id_projects",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_request_id"],
            ["client_requests.id"],
            name="fk_analysis_runs_source_request_id_client_requests",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_analysis_runs"),
    )
    op.create_check_constraint("engine", "analysis_runs", _in("engine", ENGINES))
    op.create_check_constraint("status", "analysis_runs", _in("status", ANALYSIS_STATUSES))
    op.create_index(
        "ix_analysis_runs_project_id_created_at",
        "analysis_runs",
        ["project_id", "created_at"],
    )
    op.create_index(
        "ix_analysis_runs_workspace_id_created_at",
        "analysis_runs",
        ["workspace_id", "created_at"],
    )

    op.create_table(
        "requirements",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("analysis_run_id", sa.Uuid(), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("statement", sa.Text(), nullable=False),
        sa.Column(
            "status", sa.String(length=20), nullable=False, server_default="unclear"
        ),
        sa.Column(
            "is_explicit", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column("confidence", sa.Numeric(precision=4, scale=3), nullable=True),
        sa.Column(
            "provenance", sa.String(length=16), nullable=False, server_default="rule"
        ),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name="fk_requirements_workspace_id_workspaces",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_requirements_project_id_projects",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["analysis_run_id"],
            ["analysis_runs.id"],
            name="fk_requirements_analysis_run_id_analysis_runs",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_requirements"),
    )
    op.create_check_constraint(
        "status", "requirements", _in("status", REQUIREMENT_STATUSES)
    )
    op.create_check_constraint(
        "category", "requirements", _in("category", REQUIREMENT_CATEGORIES)
    )
    op.create_check_constraint(
        "provenance", "requirements", _in("provenance", PROVENANCES)
    )
    op.create_index(
        "ix_requirements_project_id_status", "requirements", ["project_id", "status"]
    )
    op.create_index("ix_requirements_analysis_run_id", "requirements", ["analysis_run_id"])

    op.create_table(
        "requirement_evidence",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("requirement_id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("source_request_id", sa.Uuid(), nullable=False),
        sa.Column("quote", sa.Text(), nullable=False),
        sa.Column("char_start", sa.Integer(), nullable=True),
        sa.Column("char_end", sa.Integer(), nullable=True),
        sa.Column("verification_status", sa.String(length=16), nullable=False),
        sa.Column("match_kind", sa.String(length=16), nullable=False),
        sa.Column("source_sha256", sa.String(length=64), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["requirement_id"],
            ["requirements.id"],
            name="fk_requirement_evidence_requirement_id_requirements",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name="fk_requirement_evidence_workspace_id_workspaces",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["source_request_id"],
            ["client_requests.id"],
            name="fk_requirement_evidence_source_request_id_client_requests",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_requirement_evidence"),
        sa.UniqueConstraint(
            "requirement_id", "char_start", "char_end", name="uq_requirement_evidence_span"
        ),
    )
    op.create_check_constraint(
        "verification_status",
        "requirement_evidence",
        _in("verification_status", EVIDENCE_STATUSES),
    )
    op.create_check_constraint(
        "match_kind", "requirement_evidence", _in("match_kind", EVIDENCE_MATCHES)
    )
    op.create_check_constraint(
        "source_sha256_len", "requirement_evidence", "length(source_sha256) = 64"
    )
    op.create_check_constraint(
        "span_order",
        "requirement_evidence",
        "char_end IS NULL OR char_start IS NULL OR char_end > char_start",
    )
    op.create_index(
        "ix_requirement_evidence_requirement_id",
        "requirement_evidence",
        ["requirement_id"],
    )

    op.create_table(
        "requirement_sources",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("requirement_id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("source_request_id", sa.Uuid(), nullable=False),
        sa.Column(
            "relation", sa.String(length=16), nullable=False, server_default="original"
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["requirement_id"],
            ["requirements.id"],
            name="fk_requirement_sources_requirement_id_requirements",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name="fk_requirement_sources_workspace_id_workspaces",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["source_request_id"],
            ["client_requests.id"],
            name="fk_requirement_sources_source_request_id_client_requests",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_requirement_sources"),
        sa.UniqueConstraint(
            "requirement_id", "source_request_id", name="uq_requirement_sources_link"
        ),
    )
    op.create_check_constraint(
        "relation", "requirement_sources", "relation IN ('original', 'reply')"
    )

    # --- The database half of "the LLM proposes, code verifies" --------------
    op.execute(
        sa.text(
            """
            CREATE FUNCTION enforce_confirmed_requires_evidence()
            RETURNS trigger AS $$
            BEGIN
                IF NEW.status IN ('confirmed', 'approved') THEN
                    IF NOT EXISTS (
                        SELECT 1 FROM requirement_evidence e
                        WHERE e.requirement_id = NEW.id
                          AND e.verification_status = 'verified'
                    ) THEN
                        RAISE EXCEPTION
                            'requirements cannot be confirmed/approved without '
                            'a verified quotation';
                    END IF;
                END IF;
                RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;
            """
        )
    )
    op.execute(
        sa.text(
            """
            CREATE TRIGGER trg_requirements_require_evidence
            BEFORE INSERT OR UPDATE ON requirements
            FOR EACH ROW EXECUTE FUNCTION enforce_confirmed_requires_evidence();
            """
        )
    )

    op.execute(
        sa.text(
            """
            CREATE FUNCTION verify_requirement_evidence_quote()
            RETURNS trigger AS $$
            DECLARE
                source_text text;
                source_hash varchar(64);
                quoted text;
            BEGIN
                IF TG_OP = 'UPDATE' AND OLD.verification_status = 'verified' THEN
                    IF NEW.quote IS DISTINCT FROM OLD.quote
                       OR NEW.char_start IS DISTINCT FROM OLD.char_start
                       OR NEW.char_end IS DISTINCT FROM OLD.char_end THEN
                        RAISE EXCEPTION
                            'verified evidence is immutable; add new evidence instead';
                    END IF;
                END IF;

                SELECT raw_content, content_sha256
                INTO source_text, source_hash
                FROM client_requests
                WHERE id = NEW.source_request_id;

                IF source_text IS NULL THEN
                    RAISE EXCEPTION 'evidence source is missing';
                END IF;
                IF NEW.source_sha256 <> source_hash THEN
                    RAISE EXCEPTION 'evidence source hash does not match';
                END IF;
                IF NEW.char_start IS NULL OR NEW.char_end IS NULL THEN
                    IF NEW.verification_status = 'verified' THEN
                        RAISE EXCEPTION
                            'verified evidence needs a character span';
                    END IF;
                    RETURN NEW;
                END IF;
                IF NEW.char_start < 0
                   OR NEW.char_end > length(source_text)
                   OR NEW.char_end <= NEW.char_start THEN
                    RAISE EXCEPTION 'evidence span is outside the source text';
                END IF;
                quoted := substr(
                    source_text, NEW.char_start + 1, NEW.char_end - NEW.char_start
                );
                IF NEW.verification_status = 'verified' AND quoted <> NEW.quote THEN
                    RAISE EXCEPTION
                        'quotation does not match the source text at these offsets';
                END IF;
                RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;
            """
        )
    )
    op.execute(
        sa.text(
            """
            CREATE TRIGGER trg_requirement_evidence_verify_quote
            BEFORE INSERT OR UPDATE ON requirement_evidence
            FOR EACH ROW EXECUTE FUNCTION verify_requirement_evidence_quote();
            """
        )
    )


def downgrade() -> None:
    """Drop the guards first, then the tables they protect."""
    op.execute(
        sa.text(
            "DROP TRIGGER IF EXISTS trg_requirement_evidence_verify_quote "
            "ON requirement_evidence"
        )
    )
    op.execute(sa.text("DROP FUNCTION IF EXISTS verify_requirement_evidence_quote()"))
    op.execute(
        sa.text(
            "DROP TRIGGER IF EXISTS trg_requirements_require_evidence ON requirements"
        )
    )
    op.execute(sa.text("DROP FUNCTION IF EXISTS enforce_confirmed_requires_evidence()"))

    op.drop_table("requirement_sources")
    op.drop_table("requirement_evidence")
    op.drop_table("requirements")
    op.drop_table("analysis_runs")
