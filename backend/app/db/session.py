"""PostgreSQL SQLAlchemy engine, session factory, and connectivity check."""

import logging
import time
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DatabaseHealth:
    """Result of probing the configured database connection."""

    configured: bool
    status: Literal["connected", "unavailable", "unconfigured"]
    latency_ms: float | None = None
    detail: str | None = None


def build_engine(settings: Settings) -> Engine | None:
    """Create a SQLAlchemy engine from settings when DATABASE_URL is configured."""
    if not settings.database_url:
        return None

    connect_args: dict[str, int] = {}
    if settings.database_url.startswith("postgresql"):
        connect_args["connect_timeout"] = settings.db_connect_timeout_seconds

    return create_engine(
        settings.database_url,
        echo=settings.db_echo,
        pool_pre_ping=settings.db_pool_pre_ping,
        connect_args=connect_args,
    )


_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def get_engine() -> Engine | None:
    """Lazily initialize and return the singleton SQLAlchemy engine."""
    global _engine
    if _engine is None:
        _engine = build_engine(get_settings())
    return _engine


def get_session_factory() -> sessionmaker[Session] | None:
    """Lazily initialize and return the SQLAlchemy session factory."""
    global _session_factory
    engine = get_engine()
    if engine is None:
        return None
    if _session_factory is None:
        _session_factory = sessionmaker(
            bind=engine,
            autocommit=False,
            autoflush=False,
            expire_on_commit=False,
        )
    return _session_factory


def reset_db_state() -> None:
    """Dispose cached engine/session factory (useful for test isolation)."""
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _session_factory = None


@contextmanager
def transaction_scope(session: Session) -> Iterator[Session]:
    """Run related operations atomically: commit once, roll back on error.

    The caller keeps ownership of the session lifetime; this only delimits the
    unit of work.
    """
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise


def get_db() -> Generator[Session, None, None]:
    """Yield a session for FastAPI dependencies, one transaction per request.

    Commits when the handler succeeds; rolls back and re-raises on any error so
    related writes never persist partially.
    """
    session_factory = get_session_factory()
    if session_factory is None:
        raise RuntimeError("DATABASE_URL is not configured.")
    db = session_factory()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def check_database_health() -> DatabaseHealth:
    """Execute a lightweight SELECT 1 check without exposing connection secrets."""
    engine = get_engine()
    if engine is None:
        return DatabaseHealth(
            configured=False,
            status="unconfigured",
            detail="DATABASE_URL is not configured.",
        )

    start = time.perf_counter()
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
        return DatabaseHealth(
            configured=True,
            status="connected",
            latency_ms=elapsed_ms,
        )
    except SQLAlchemyError as exc:
        logger.warning("Database health check failed: %s", type(exc).__name__)
        return DatabaseHealth(
            configured=True,
            status="unavailable",
            detail="Database connection could not be established.",
        )
