"""Health-check endpoint for service liveness and database connectivity."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends

from app.core.config import Settings, get_settings
from app.db.session import check_database_health
from app.schemas.health import DatabaseHealthResponse, HealthCheckResponse

router = APIRouter(tags=["health"])


@router.get(
    "/health",
    response_model=HealthCheckResponse,
    summary="Service and PostgreSQL health check",
)
def health_check(settings: Settings = Depends(get_settings)) -> HealthCheckResponse:
    """Return service metadata, UTC timestamp, and PostgreSQL connectivity status."""
    db_health = check_database_health()
    overall_status = "degraded" if db_health.status == "unavailable" else "ok"

    return HealthCheckResponse(
        status=overall_status,
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        timestamp=datetime.now(timezone.utc),
        database=DatabaseHealthResponse(
            configured=db_health.configured,
            status=db_health.status,
            latency_ms=db_health.latency_ms,
            detail=db_health.detail,
        ),
    )
