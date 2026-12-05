"""Verify the migrated PostgreSQL schema against the expected project shape.

Run from ``backend/`` after ``alembic upgrade head``::

    ./.venv/Scripts/python.exe -m scripts.verify_schema

Every behavioural probe runs inside a transaction that is rolled back, so the
live database keeps its data. Exits non-zero and prints every discrepancy if the
database does not match.
"""

from __future__ import annotations

import sys

from sqlalchemy import text

from app.db.session import get_engine, reset_db_state

EXPECTED_TABLES = {
    "users",
    "auth_sessions",
    "workspaces",
    "workspace_members",
    "projects",
    "client_requests",
    "audit_events",
}

EXPECTED_CONSTRAINTS = {
    # users / auth / workspaces
    "uq_users_email",
    "uq_workspaces_slug",
    "uq_auth_sessions_token_hash",
    "uq_workspace_members_workspace_id_user_id",
    "ck_workspace_members_role",
    "fk_workspace_members_workspace_id_workspaces",
    "fk_workspace_members_user_id_users",
    "fk_auth_sessions_user_id_users",
    # projects
    "ck_projects_status",
    "ck_projects_project_type",
    "ck_projects_project_mode",
    "ck_projects_mode_source",
    "uq_projects_id_workspace_id",
    "fk_projects_workspace_id_workspaces",
    "fk_projects_created_by_id_users",
    # client_requests (the composite tenant key replaced the single-column FK)
    "ck_client_requests_content_sha256_len",
    "ck_client_requests_source",
    "fk_client_requests_project_workspace_projects",
    "fk_client_requests_workspace_id_workspaces",
    "fk_client_requests_created_by_id_users",
    # audit_events
    "fk_audit_events_workspace_id_workspaces",
    "fk_audit_events_project_id_projects",
    "fk_audit_events_actor_user_id_users",
}

REMOVED_CONSTRAINTS = {
    "fk_client_requests_project_id_projects",
}

EXPECTED_INDEXES = {
    "ix_users_created_at",
    "ix_workspaces_created_at_id",
    "ix_auth_sessions_expires_at",
    "ix_auth_sessions_user_id_expires_at",
    "ix_workspace_members_user_id",
    "ix_workspace_members_workspace_id_role",
    "ix_projects_workspace_id_status",
    "ix_projects_workspace_id_created_at_id",
    "ix_projects_workspace_id_updated_at",
    "ix_client_requests_workspace_id_created_at_id",
    "ix_client_requests_project_id_created_at_id",
    "ix_client_requests_deleted_at",
    "ix_audit_events_workspace_id_created_at",
    "ix_audit_events_project_id_created_at",
    "ix_audit_events_entity_type_entity_id",
}

EXPECTED_EVIDENCE_TRIGGER = "trg_client_requests_protect_evidence"
EXPECTED_AUDIT_TRIGGER = "trg_audit_events_append_only"


def _fetch(connection, statement: str) -> set[str]:
    return {row[0] for row in connection.execute(text(statement)).all()}


def _expect_rejection(
    connection, problems: list[str], statement: str, expected: str, params=None
) -> None:
    """Run a statement in a savepoint that must fail with ``expected``."""
    savepoint = connection.begin_nested()
    try:
        connection.execute(text(statement), params or {})
    except Exception as exc:  # noqa: BLE001 - asserting a DB rejection
        if expected not in str(exc):
            problems.append(f"{statement!r} raised unexpected error: {exc}")
    else:
        problems.append(f"database did not reject: {statement}")
    finally:
        savepoint.rollback()


def main() -> int:
    engine = get_engine()
    if engine is None:
        print("DATABASE_URL is not configured.", file=sys.stderr)
        return 1

    problems: list[str] = []
    try:
        with engine.connect() as connection:
            tables = _fetch(
                connection,
                """
                SELECT table_name FROM information_schema.tables
                WHERE table_schema = 'public'
                """,
            )
            constraints = _fetch(
                connection,
                """
                SELECT conname FROM pg_constraint
                WHERE connamespace = 'public'::regnamespace
                """,
            )
            indexes = _fetch(
                connection,
                """
                SELECT indexname FROM pg_indexes
                WHERE schemaname = 'public'
                """,
            )
            revision = connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one_or_none()

            print(f"alembic revision: {revision}")
            print(f"tables ({len(tables)}): {', '.join(sorted(tables))}")

            missing = EXPECTED_TABLES - tables
            if missing:
                problems.append(f"missing tables: {sorted(missing)}")

            missing = EXPECTED_CONSTRAINTS - constraints
            if missing:
                problems.append(f"missing constraints: {sorted(missing)}")

            stale = REMOVED_CONSTRAINTS & constraints
            if stale:
                problems.append(f"obsolete constraints still present: {sorted(stale)}")

            missing = EXPECTED_INDEXES - indexes
            if missing:
                problems.append(f"missing indexes: {sorted(missing)}")

            for table, trigger in (
                ("client_requests", EXPECTED_EVIDENCE_TRIGGER),
                ("audit_events", EXPECTED_AUDIT_TRIGGER),
            ):
                triggers = _fetch(
                    connection,
                    f"""
                    SELECT tgname FROM pg_trigger
                    WHERE NOT tgisinternal
                      AND tgrelid = 'public.{table}'::regclass
                    """,
                )
                if trigger not in triggers:
                    problems.append(f"missing trigger {trigger} on {table}")

            print(f"constraints checked: {len(EXPECTED_CONSTRAINTS)}")
            print(f"indexes checked: {len(EXPECTED_INDEXES)}")

            # --- Behaviour probes, rolled back at the end --------------------
            connection.rollback()  # close the autobegun read transaction
            transaction = connection.begin()
            try:
                connection.execute(
                    text(
                        "INSERT INTO users (id, email, display_name) "
                        "VALUES (gen_random_uuid(), 'schema-check@example.com', 'Check')"
                    )
                )
                user_id = connection.execute(
                    text("SELECT id FROM users WHERE email = 'schema-check@example.com'")
                ).scalar_one()
                for slug, name in (("schema-check-a", "Check A"), ("schema-check-b", "Check B")):
                    connection.execute(
                        text(
                            "INSERT INTO workspaces (id, name, slug, created_by_id) "
                            "VALUES (gen_random_uuid(), :name, :slug, :user)"
                        ),
                        {"name": name, "slug": slug, "user": user_id},
                    )
                workspace_a = connection.execute(
                    text("SELECT id FROM workspaces WHERE slug = 'schema-check-a'")
                ).scalar_one()
                workspace_b = connection.execute(
                    text("SELECT id FROM workspaces WHERE slug = 'schema-check-b'")
                ).scalar_one()

                connection.execute(
                    text(
                        "INSERT INTO projects "
                        "(id, workspace_id, name, project_type, project_mode, mode_source, status) "
                        "VALUES (gen_random_uuid(), :ws, 'Foreign project', "
                        "'website', 'software', 'user_selected', 'draft')"
                    ),
                    {"ws": workspace_b},
                )
                project_b = connection.execute(
                    text("SELECT id FROM projects WHERE workspace_id = :ws"), {"ws": workspace_b}
                ).scalar_one()

                connection.execute(
                    text(
                        "INSERT INTO client_requests "
                        "(id, workspace_id, created_by_id, raw_content, content_sha256) "
                        "VALUES (gen_random_uuid(), :ws, :user, 'original brief', "
                        "repeat('a', 64))"
                    ),
                    {"ws": workspace_a, "user": user_id},
                )

                # 1. A request may not point at a project in another workspace.
                _expect_rejection(
                    connection,
                    problems,
                    "INSERT INTO client_requests "
                    "(id, workspace_id, project_id, created_by_id, raw_content, content_sha256) "
                    "VALUES (gen_random_uuid(), :ws, :project, :user, 'cross tenant', "
                    "repeat('b', 64))",
                    "foreign key",
                    {"ws": workspace_a, "project": project_b, "user": user_id},
                )
                print("composite tenant FK: rejected cross-workspace request")

                # 2. Evidence cannot be moved to another workspace.
                _expect_rejection(
                    connection,
                    problems,
                    "UPDATE client_requests SET workspace_id = :ws2",
                    "another workspace",
                    {"ws2": workspace_b},
                )
                print("evidence trigger: rejected workspace reassignment")

                # 3. Evidence content stays immutable and deletes are blocked.
                _expect_rejection(
                    connection,
                    problems,
                    "UPDATE client_requests SET raw_content = 'tampered'",
                    "immutable",
                )
                _expect_rejection(
                    connection, problems, "DELETE FROM client_requests", "soft delete"
                )
                print("evidence trigger: rejected content UPDATE and DELETE")

                # 4. Audit events are append-only.
                connection.execute(
                    text(
                        "INSERT INTO audit_events "
                        "(id, workspace_id, project_id, actor_user_id, entity_type, "
                        "entity_id, action, new_value) "
                        "VALUES (gen_random_uuid(), :ws, :project, :user, 'project', "
                        ":project, 'created', '{\"name\": \"Foreign project\"}'::jsonb)"
                    ),
                    {"ws": workspace_b, "project": project_b, "user": user_id},
                )
                _expect_rejection(
                    connection,
                    problems,
                    "UPDATE audit_events SET action = 'tampered'",
                    "append-only",
                )
                _expect_rejection(
                    connection, problems, "DELETE FROM audit_events", "append-only"
                )
                print("audit trigger: rejected UPDATE and DELETE")
            finally:
                transaction.rollback()
    finally:
        reset_db_state()

    if problems:
        for problem in problems:
            print(f"FAIL: {problem}", file=sys.stderr)
        return 1
    print("schema verification: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
