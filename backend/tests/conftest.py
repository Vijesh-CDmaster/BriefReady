"""Shared test fixtures with strict isolation.

Tests must never read ``backend/.env``: developer credentials would make
settings depend on the machine and leak between tests through the lru_cache and
the module-level engine/session factory.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from pydantic import SecretStr

from app.core.config import Settings, get_settings
from app.db.base import Base
from app.db.session import get_db, reset_db_state
import app.models  # noqa: F401  (registers all tables on Base.metadata)


@pytest.fixture(autouse=True)
def isolate_settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Detach tests from the real .env and reset cached settings/engine state."""
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("SECURITY_SECRET_KEY", raising=False)
    get_settings.cache_clear()
    reset_db_state()
    yield
    get_settings.cache_clear()
    reset_db_state()


@pytest.fixture
def engine() -> Iterator[Engine]:
    """In-memory SQLite engine with the full schema and FK enforcement."""
    test_engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(test_engine, "connect")
    def _enable_foreign_keys(dbapi_connection, _record) -> None:  # noqa: ANN001
        dbapi_connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(test_engine)
    yield test_engine
    Base.metadata.drop_all(test_engine)
    test_engine.dispose()


TEST_SECRET = "test-secret-key-with-enough-entropy"


@pytest.fixture
def test_settings() -> Settings:
    """Settings for an in-process API test (no .env, deterministic secret)."""
    return Settings(
        app_env="test",
        database_url=None,
        security_secret_key=SecretStr(TEST_SECRET),
        cors_origins="http://localhost:3000",
    )


@pytest.fixture
def api_client(db: Session, test_settings: Settings):
    """FastAPI test client bound to the isolated in-memory session."""
    from fastapi.testclient import TestClient

    from app.main import create_app

    app = create_app(test_settings)

    def _override_db() -> Iterator[Session]:
        yield db

    app.dependency_overrides[get_db] = _override_db
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


@pytest.fixture
def db(engine: Engine) -> Iterator[Session]:
    """Session bound to the isolated in-memory schema."""
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    session = factory()
    try:
        yield session
    finally:
        session.rollback()
        session.close()
