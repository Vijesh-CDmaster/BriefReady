"""Tenant integrity, project intake fields and the audit trail.

Revision ID: 0002_tenant_integrity_and_intake
Revises: 0001_initial_schema

Additive and reversible. Nothing is dropped except the single-column project
foreign key that the composite key replaces, and the old project-status CHECK.
No existing table is recreated and no data is removed.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_tenant_integrity_and_intake"
down_revision: str | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PROJECT_STATUSES = ("draft", "analyzing", "in_review", "awaiting_client", "approved", "archived")
OLD_PROJECT_STATUSES = ("draft", "active", "on_hold", "completed", "archived")
PROJECT_TYPES = (
    "general", "website", "mobile_app", "saas", "ecommerce",
    "api", "automation", "book", "brand", "ai_ml",
)
PROJECT_MODES = ("general", "software", "book", "brand", "ai_ml", "other")
MODE_SOURCES = ("auto_detected", "user_selected")
SOURCE_TYPES = ("original_request", "client_reply", "uploaded_document", "manual_note")


def _in(column: str, values: Sequence[str]) -> str:
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


def upgrade() -> None:
    """Apply the Milestone 2 schema corrections."""
    bind = op.get_bind()

    # --- Pre-flight: never silently relabel existing evidence -----------------
    conflicts = bind.execute(
        sa.text(
            """
            SELECT cr.id
            FROM client_requests cr
            JOIN projects p ON p.id = cr.project_id
            WHERE cr.workspace_id <> p.workspace_id
            LIMIT 10
            """
        )
    ).fetchall()
    if conflicts:
        ids = ", ".join(str(row[0]) for row in conflicts)
        raise RuntimeError(
            "Migration aborted: client_requests reference projects in another "
            f"workspace ({ids}). Resolve these rows before migrating."
        )

    # --- projects: intake fields and spec vocabularies ------------------------
    op.add_column("projects", sa.Column("client_label", sa.String(length=160), nullable=True))
    op.add_column(
        "projects",
        sa.Column(
            "project_type",
            sa.String(length=32),
            nullable=False,
            server_default="general",
        ),
    )
    op.add_column(
        "projects",
        sa.Column(
            "project_mode",
            sa.String(length=16),
            nullable=False,
            server_default="general",
        ),
    )
    op.add_column(
        "projects",
        sa.Column(
            "mode_source",
            sa.String(length=16),
            nullable=False,
            server_default="user_selected",
        ),
    )

    # Raw DDL: the ``ck_%(table_name)s_%(constraint_name)s`` convention would
    # otherwise expand an already-qualified name a second time.
    op.execute(sa.text("ALTER TABLE projects DROP CONSTRAINT ck_projects_status"))
    op.create_check_constraint("status", "projects", _in("status", PROJECT_STATUSES))
    op.create_check_constraint(
        "project_type", "projects", _in("project_type", PROJECT_TYPES)
    )
    op.create_check_constraint(
        "project_mode", "projects", _in("project_mode", PROJECT_MODES)
    )
    op.create_check_constraint(
        "mode_source", "projects", _in("mode_source", MODE_SOURCES)
    )

    op.create_unique_constraint(
        "uq_projects_id_workspace_id", "projects", ["id", "workspace_id"]
    )
    op.create_index(
        "ix_projects_workspace_id_updated_at", "projects", ["workspace_id", "updated_at"]
    )

    # --- client_requests: source metadata, composite tenancy FK --------------
    op.add_column("client_requests", sa.Column("label", sa.String(length=200), nullable=True))
    op.add_column(
        "client_requests",
        sa.Column(
            "pii_redacted", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
    )
    op.alter_column(
        "client_requests", "source", server_default="original_request", existing_type=sa.String(30)
    )
    op.create_check_constraint(
        "source", "client_requests", _in("source", SOURCE_TYPES)
    )

    op.drop_constraint(
        "fk_client_requests_project_id_projects", "client_requests", type_="foreignkey"
    )
    op.create_foreign_key(
        "fk_client_requests_project_workspace_projects",
        "client_requests",
        "projects",
        ["project_id", "workspace_id"],
        ["id", "workspace_id"],
        ondelete="RESTRICT",
    )

    # --- evidence trigger: also protect the workspace boundary ---------------
    op.execute(
        sa.text(
            """
            CREATE OR REPLACE FUNCTION prevent_client_request_evidence_mutation()
            RETURNS trigger AS $$
            BEGIN
                IF TG_OP = 'DELETE' THEN
                    RAISE EXCEPTION
                        'client_requests evidence cannot be deleted; use soft delete';
                END IF;
                IF NEW.workspace_id IS DISTINCT FROM OLD.workspace_id THEN
                    RAISE EXCEPTION
                        'client_requests cannot be moved to another workspace';
                END IF;
                IF NEW.raw_content IS DISTINCT FROM OLD.raw_content
                   OR NEW.content_sha256 IS DISTINCT FROM OLD.content_sha256
                   OR NEW.received_at IS DISTINCT FROM OLD.received_at THEN
                    RAISE EXCEPTION
                        'client_requests evidence fields are immutable';
                END IF;
                RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;
            """
        )
    )

    # --- audit_events (spec §24.18), append-only -----------------------------
    op.create_table(
        "audit_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=True),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("entity_type", sa.String(length=40), nullable=False),
        sa.Column("entity_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(length=40), nullable=False),
        sa.Column("old_value", postgresql.JSONB(), nullable=True),
        sa.Column("new_value", postgresql.JSONB(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name="fk_audit_events_workspace_id_workspaces",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_audit_events_project_id_projects",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name="fk_audit_events_actor_user_id_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_audit_events"),
    )
    op.create_index(
        "ix_audit_events_workspace_id_created_at", "audit_events", ["workspace_id", "created_at"]
    )
    op.create_index(
        "ix_audit_events_project_id_created_at", "audit_events", ["project_id", "created_at"]
    )
    op.create_index(
        "ix_audit_events_entity_type_entity_id", "audit_events", ["entity_type", "entity_id"]
    )

    op.execute(
        sa.text(
            """
            CREATE FUNCTION prevent_audit_event_mutation()
            RETURNS trigger AS $$
            BEGIN
                RAISE EXCEPTION 'audit_events are append-only';
            END;
            $$ LANGUAGE plpgsql;
            """
        )
    )
    op.execute(
        sa.text(
            """
            CREATE TRIGGER trg_audit_events_append_only
            BEFORE UPDATE OR DELETE ON audit_events
            FOR EACH ROW EXECUTE FUNCTION prevent_audit_event_mutation();
            """
        )
    )


def downgrade() -> None:
    """Reverse exactly the operations above."""
    op.execute(sa.text("DROP TRIGGER IF EXISTS trg_audit_events_append_only ON audit_events"))
    op.execute(sa.text("DROP FUNCTION IF EXISTS prevent_audit_event_mutation()"))
    op.drop_table("audit_events")

    op.execute(
        sa.text(
            """
            CREATE OR REPLACE FUNCTION prevent_client_request_evidence_mutation()
            RETURNS trigger AS $$
            BEGIN
                IF TG_OP = 'DELETE' THEN
                    RAISE EXCEPTION
                        'client_requests evidence cannot be deleted; use soft delete';
                END IF;
                IF NEW.raw_content IS DISTINCT FROM OLD.raw_content
                   OR NEW.content_sha256 IS DISTINCT FROM OLD.content_sha256
                   OR NEW.received_at IS DISTINCT FROM OLD.received_at THEN
                    RAISE EXCEPTION
                        'client_requests evidence fields are immutable';
                END IF;
                RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;
            """
        )
    )

    op.drop_constraint(
        "fk_client_requests_project_workspace_projects",
        "client_requests",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_client_requests_project_id_projects",
        "client_requests",
        "projects",
        ["project_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.execute(
        sa.text("ALTER TABLE client_requests DROP CONSTRAINT ck_client_requests_source")
    )
    op.alter_column(
        "client_requests", "source", server_default="manual", existing_type=sa.String(30)
    )
    op.drop_column("client_requests", "pii_redacted")
    op.drop_column("client_requests", "label")

    op.drop_index("ix_projects_workspace_id_updated_at", table_name="projects")
    op.drop_constraint("uq_projects_id_workspace_id", "projects", type_="unique")
    for constraint in (
        "ck_projects_mode_source",
        "ck_projects_project_mode",
        "ck_projects_project_type",
        "ck_projects_status",
    ):
        op.execute(sa.text(f"ALTER TABLE projects DROP CONSTRAINT {constraint}"))
    op.create_check_constraint("status", "projects", _in("status", OLD_PROJECT_STATUSES))
    op.drop_column("projects", "mode_source")
    op.drop_column("projects", "project_mode")
    op.drop_column("projects", "project_type")
    op.drop_column("projects", "client_label")
