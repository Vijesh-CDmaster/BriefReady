"""Tests for the /api/v1/health endpoint and PostgreSQL health probing."""

from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.core.config import Settings, get_settings
from app.db.session import DatabaseHealth, build_engine, check_database_health, reset_db_state
from app.main import create_app


def _make_client() -> TestClient:
    get_settings.cache_clear()
    reset_db_state()
    app = create_app()
    return TestClient(app)


def test_health_unconfigured_database(monkeypatch) -> None:
    """Service reports ok and unconfigured database when DATABASE_URL is absent."""
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("APP_ENV", "test")

    with _make_client() as client:
        response = client.get("/api/v1/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["environment"] == "test"
    assert payload["database"]["configured"] is False
    assert payload["database"]["status"] == "unconfigured"
    assert "timestamp" in payload


def test_health_connected_database(monkeypatch) -> None:
    """Service reports ok and connected database when SELECT 1 succeeds."""
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql+psycopg://test_user:test_pass@localhost:5432/test_db",
    )
    get_settings.cache_clear()
    reset_db_state()

    mock_conn = MagicMock()
    mock_engine = MagicMock()
    mock_engine.connect.return_value.__enter__.return_value = mock_conn

    with patch("app.db.session.get_engine", return_value=mock_engine):
        with TestClient(create_app()) as client:
            response = client.get("/api/v1/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["database"]["configured"] is True
    assert payload["database"]["status"] == "connected"
    assert payload["database"]["latency_ms"] is not None
    mock_conn.execute.assert_called_once()


def test_health_unavailable_database_does_not_leak_credentials(monkeypatch) -> None:
    """When DB fails, status is degraded and credentials are never exposed."""
    secret_url = "postgresql+psycopg://supersecretuser:supersecretpass@localhost:5432/db"
    monkeypatch.setenv("DATABASE_URL", secret_url)

    unavailable = DatabaseHealth(
        configured=True,
        status="unavailable",
        detail="Database connection could not be established.",
    )
    with patch("app.api.v1.endpoints.health.check_database_health", return_value=unavailable):
        with _make_client() as client:
            response = client.get("/api/v1/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "degraded"
    assert payload["database"]["status"] == "unavailable"
    assert "supersecret" not in response.text


def test_build_engine_configures_postgresql_psycopg() -> None:
    """build_engine creates a SQLAlchemy Engine with the psycopg PostgreSQL driver."""
    settings = Settings(
        database_url="postgresql+psycopg://user:pass@localhost:5432/briefready_studio",
        db_connect_timeout_seconds=3,
    )
    engine = build_engine(settings)
    assert engine is not None
    try:
        assert engine.dialect.name == "postgresql"
        assert engine.dialect.driver == "psycopg"
    finally:
        engine.dispose()


def test_check_database_health_handles_sqlalchemy_error(monkeypatch) -> None:
    """check_database_health catches SQLAlchemyError and returns unavailable."""
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql+psycopg://user:secretpass@localhost:5432/briefready_studio",
    )
    get_settings.cache_clear()
    reset_db_state()

    mock_engine = MagicMock()
    mock_engine.connect.side_effect = OperationalError(
        "SELECT 1", {}, Exception("connection refused: secretpass")
    )

    with patch("app.db.session.get_engine", return_value=mock_engine):
        result = check_database_health()

    assert result.configured is True
    assert result.status == "unavailable"
    assert result.detail == "Database connection could not be established."
    assert "secretpass" not in (result.detail or "")
