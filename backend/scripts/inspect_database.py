"""Read-only inspection of the configured PostgreSQL database.

Used before running Alembic migrations to record the current state of
``briefready_studio``: server version, existing tables, row counts, indexes,
constraints, triggers and the Alembic revision marker.

Run from ``backend/``::

    ./.venv/Scripts/python.exe -m scripts.inspect_database

The script never prints the database password or the full connection URL.
"""

from __future__ import annotations

import sys

from sqlalchemy import text
from sqlalchemy.engine import make_url

from app.core.config import get_settings
from app.db.session import get_engine, reset_db_state


def _url_summary(url: str) -> str:
    parsed = make_url(url)
    return f"{parsed.drivername}://{parsed.username}@{parsed.host}:{parsed.port}/{parsed.database}"


def main() -> int:
    settings = get_settings()
    if not settings.database_url:
        print("DATABASE_URL is not configured.", file=sys.stderr)
        return 1

    print(f"target: {_url_summary(settings.database_url)}")
    engine = get_engine()
    if engine is None:
        print("engine could not be created.", file=sys.stderr)
        return 1

    try:
        with engine.connect() as connection:
            server = connection.execute(
                text("SELECT version(), current_database(), current_user")
            ).one()
            print(f"server_version: {server[0]}")
            print(f"database: {server[1]}")
            print(f"user: {server[2]}")

            rows = connection.execute(
                text(
                    """
                    SELECT table_schema, table_name
                    FROM information_schema.tables
                    WHERE table_schema NOT IN ('pg_catalog', 'information_schema')
                    ORDER BY table_schema, table_name
                    """
                )
            ).all()
            print(f"tables: {len(rows)}")
            for schema, name in rows:
                count = connection.execute(
                    text(f'SELECT count(*) FROM "{schema}"."{name}"')
                ).scalar_one()
                print(f"  - {schema}.{name} rows={count}")

            extensions = connection.execute(
                text("SELECT extname FROM pg_extension ORDER BY extname")
            ).scalars().all()
            print(f"extensions: {', '.join(extensions) or '(none)'}")

            version_table = connection.execute(
                text("SELECT to_regclass('public.alembic_version')")
            ).scalar_one()
            print(f"alembic_version table: {version_table or '(absent)'}")
            if version_table:
                revision = connection.execute(
                    text("SELECT version_num FROM alembic_version")
                ).scalars().all()
                print(f"alembic revisions: {revision or '(empty)'}")
    finally:
        reset_db_state()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
