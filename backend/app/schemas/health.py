"""Health-check response schemas."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class DatabaseHealthResponse(BaseModel):
    """Database connectivity status included in health checks."""

    configured: bool
    status: Literal["connected", "unavailable", "unconfigured"]
    latency_ms: float | None = Field(default=None, ge=0)
    detail: str | None = None


class HealthCheckResponse(BaseModel):
    """Standardized /api/v1/health response payload."""

    status: Literal["ok", "degraded"]
    service: str
    version: str
    environment: str
    timestamp: datetime
    database: DatabaseHealthResponse
