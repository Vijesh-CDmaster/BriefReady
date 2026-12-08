from __future__ import annotations

from pydantic import BaseModel, Field


class MonitoringEvaluateRequest(BaseModel):
    trigger: str = "manual"


class MonitoringAlertDecision(BaseModel):
    reason: str = Field(min_length=3, max_length=2000)
