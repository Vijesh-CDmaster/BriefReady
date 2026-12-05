"""Verify the migrated PostgreSQL schema against the expected Milestone 1 shape.

Run from ``backend/`` after ``alembic upgrade head``::

    ./.venv/Scripts/python.exe -m scripts.verify_schema

Exits non-zero and prints every discrepancy if the live database does not match.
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
}

EXPECTED_CONSTRAINTS = {
    "ck_projects_status",
    "ck_workspace_members_role",
    "ck_client_requests_content_sha256_len",
    "uq_users_email",
    "uq_workspaces_slug",
    "uq_auth_sessions_token_hash",
    "uq_workspace_members_workspace_id_user_id",
    "fk_workspace_members_workspace_id_workspaces",
    "fk_workspace_members_user_id_users",
    "fk_projects_workspace_id_workspaces",
    "fk_projects_created_by_id_users",
    "fk_client_requests_workspace_id_workspaces",
    "fk_client_requests_project_id_projects",
    "fk_client_requests_created_by_id_users",
    "fk_auth_sessions_user_id_users",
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
    "ix_client_requests_workspace_id_created_at_id",
    "ix_client_requests_project_id_created_at_id",
    "ix_client_requests_deleted_at",
}

EXPECTED_EVIDENCE_TRIGGER = "trg_client_requests_protect_evidence"


def _fetch(connection, statement: str) -> set[str]:
    return {row[0] for row in connection.execute(text(statement)).all()}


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
            triggers = _fetch(
                connection,
                """
                SELECT tgname FROM pg_trigger
                WHERE NOT tgisinternal
                  AND tgrelid = 'public.client_requests'::regclass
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

            missing = EXPECTED_INDEXES - indexes
            if missing:
                problems.append(f"missing indexes: {sorted(missing)}")

            if EXPECTED_EVIDENCE_TRIGGER not in triggers:
                problems.append(f"missing trigger: {EXPECTED_EVIDENCE_TRIGGER}")

            print(f"constraints checked: {len(EXPECTED_CONSTRAINTS)}")
            print(f"indexes checked: {len(EXPECTED_INDEXES)}")

            # Exercise the trigger with real rows, then roll everything back.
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
                connection.execute(
                    text(
                        "INSERT INTO workspaces (id, name, slug, created_by_id) "
                        "VALUES (gen_random_uuid(), 'Check', 'schema-check', :user)"
                    ),
                    {"user": user_id},
                )
                workspace_id = connection.execute(
                    text("SELECT id FROM workspaces WHERE slug = 'schema-check'")
                ).scalar_one()
                connection.execute(
                    text(
                        "INSERT INTO client_requests "
                        "(id, workspace_id, created_by_id, raw_content, content_sha256) "
                        "VALUES (gen_random_uuid(), :ws, :user, 'original brief', "
                        "repeat('a', 64))"
                    ),
                    {"ws": workspace_id, "user": user_id},
                )

                for statement, expected in (
                    (
                        "UPDATE client_requests SET raw_content = 'tampered'",
                        "immutable",
                    ),
                    ("DELETE FROM client_requests", "soft delete"),
                ):
                    savepoint = connection.begin_nested()
                    try:
                        connection.execute(text(statement))
                    except Exception as exc:  # noqa: BLE001 - asserting DB rejection
                        if expected not in str(exc):
                            problems.append(
                                f"evidence trigger raised unexpected error: {exc}"
                            )
                    else:
                        problems.append(f"evidence trigger did not block: {statement}")
                    finally:
                        savepoint.rollback()
                print("evidence trigger: rejected UPDATE and DELETE")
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
