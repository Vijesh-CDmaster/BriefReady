"""PostgreSQL integration tests for Milestone 1D (trigger, concurrency).

Skipped automatically when PostgreSQL is unavailable.
"""

from __future__ import annotations

import os
import threading
import uuid

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

# Load DATABASE_URL from backend/.env without relying on env vars (conftest unsets them).
def _pg_url() -> str | None:
    try:
        from dotenv import dotenv_values
        vals = dotenv_values(os.path.join(os.path.dirname(__file__), "..", ".env"))
        url = vals.get("DATABASE_URL")
    except Exception:
        url = None
    if not url:
        url = os.environ.get("DATABASE_URL")
    if url and "postgresql" in url:
        return url
    return None


PG_URL = _pg_url()
# Write-heavy concurrency tests must never touch the configured application
# database; they run only against a dedicated disposable database.
DISPOSABLE_URL = os.environ.get("PG_TEST_DATABASE_URL")


def _can_connect() -> bool:
    if not PG_URL:
        return False
    try:
        eng = create_engine(PG_URL)
        with eng.connect() as c:
            c.execute(text("SELECT 1"))
        eng.dispose()
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(not _can_connect(), reason="PostgreSQL unavailable")


@pytest.fixture
def pg_engine():
    eng = create_engine(PG_URL)
    yield eng
    eng.dispose()


def test_decision_insert_allowed(pg_engine):
    """INSERT into requirement_decisions is allowed."""
    # Use a transaction that rolls back.
    conn = pg_engine.connect()
    trans = conn.begin()
    try:
        # create user/workspace/project/requirement minimally via raw SQL is complex;
        # instead just verify trigger exists and insert path not blocked by checking
        # the trigger function rejects only UPDATE/DELETE by attempting on a row
        # if one exists.
        row = conn.execute(text("SELECT id FROM requirement_decisions LIMIT 1")).first()
        if row is None:
            pytest.skip("no requirement_decisions rows to test against")
        # insert a new decision row using existing FKs from that row
        src = conn.execute(
            text("SELECT requirement_id, workspace_id, project_id FROM requirement_decisions LIMIT 1")
        ).first()
        new_id = uuid.uuid4()
        conn.execute(
            text(
                "INSERT INTO requirement_decisions (id, requirement_id, workspace_id, project_id, action, previous_status, new_status) "
                "VALUES (:id, :rid, :ws, :pid, 'mark_unclear', 'unclear', 'unclear')"
            ),
            {"id": new_id, "rid": src[0], "ws": src[1], "pid": src[2]},
        )
        # DELETE is blocked by the trigger, so discarding the whole
        # transaction in the finally block is the only clean way to avoid
        # leaving this row behind.
    finally:
        try:
            trans.rollback()
        except Exception:
            pass
        conn.close()


def test_decision_update_rejected(pg_engine):
    row = pg_engine.connect().execute(text("SELECT id FROM requirement_decisions LIMIT 1")).first()
    if row is None:
        pytest.skip("no rows")
    did = row[0]
    conn = pg_engine.connect()
    try:
        with pytest.raises(Exception) as exc:
            conn.execute(text("UPDATE requirement_decisions SET note='x' WHERE id=:id"), {"id": did})
            conn.commit()
        assert "cannot be updated" in str(exc.value).lower() or "raiseexception" in str(exc.value).lower()
    finally:
        conn.close()


def test_decision_delete_rejected(pg_engine):
    row = pg_engine.connect().execute(text("SELECT id FROM requirement_decisions LIMIT 1")).first()
    if row is None:
        pytest.skip("no rows")
    did = row[0]
    conn = pg_engine.connect()
    try:
        with pytest.raises(Exception) as exc:
            conn.execute(text("DELETE FROM requirement_decisions WHERE id=:id"), {"id": did})
            conn.commit()
        assert "cannot be deleted" in str(exc.value).lower() or "raiseexception" in str(exc.value).lower()
    finally:
        conn.close()


@pytest.mark.skipif(
    not DISPOSABLE_URL,
    reason="Set PG_TEST_DATABASE_URL to a disposable database for concurrency tests.",
)
def test_concurrent_update_same_version():
    """Two concurrent updates with same expected version: only one succeeds."""
    # Find an existing requirement to test against; create one if none.
    # We'll create a requirement via raw insert using an existing project.
    engine = create_engine(DISPOSABLE_URL)
    conn = engine.connect()
    proj = conn.execute(text("SELECT id, workspace_id FROM projects LIMIT 1")).first()
    if proj is None:
        pytest.skip("no projects in DB")
    pid, ws = proj[0], proj[1]
    src = conn.execute(text("SELECT id FROM client_requests WHERE project_id=:p LIMIT 1"), {"p": pid}).first()
    if src is None:
        pytest.skip("no source")
    sid = src[0]
    # create an analysis run
    run_id = uuid.uuid4()
    conn.execute(
        text(
            "INSERT INTO analysis_runs (id, workspace_id, project_id, source_request_id, engine, status, ai_available, requirement_count) "
            "VALUES (:id, :ws, :pid, :sid, 'rule', 'succeeded', false, 0)"
        ),
        {"id": run_id, "ws": ws, "pid": pid, "sid": sid},
    )
    rid = uuid.uuid4()
    conn.execute(
        text(
            "INSERT INTO requirements (id, workspace_id, project_id, analysis_run_id, statement, category, status, is_explicit, provenance, version) "
            "VALUES (:id, :ws, :pid, :run, 'conc test', 'functional', 'unclear', true, 'human', 1)"
        ),
        {"id": rid, "ws": ws, "pid": pid, "run": run_id},
    )
    conn.commit()
    conn.close()
    engine.dispose()

    results = []

    def worker():
        # Each thread needs its own connection to a disposable database.
        e = create_engine(DISPOSABLE_URL)
        SessionLocal = sessionmaker(bind=e)
        s = SessionLocal()
        try:
            # lock row
            # attempt update with the ORIGINAL expected version (1), not the freshly-read one
            res = s.execute(
                text("UPDATE requirements SET statement='updated', version=version+1 WHERE id=:id AND version=:v"),
                {"id": rid, "v": 1},
            )
            s.commit()
            results.append(res.rowcount)
        except Exception as ex:
            s.rollback()
            results.append(f"err:{ex}")
        finally:
            s.close()
            e.dispose()

    t1 = threading.Thread(target=worker)
    t2 = threading.Thread(target=worker)
    t1.start(); t2.start()
    t1.join(); t2.join()

    # Exactly one should have updated 1 row.
    assert sorted(results) == [0, 1] or results.count(1) == 1
