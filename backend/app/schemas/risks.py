"""C9 API request bodies for risk lifecycle actions."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field


class RiskDecision(BaseModel):
    reason: str = Field(min_length=3, max_length=2000)


class RiskReview(BaseModel):
    note: str | None = Field(default=None, max_length=2000)


class RiskMitigation(BaseModel):
    plan: str = Field(min_length=10, max_length=4000)
    links: list[dict[str, Any]] | None = None


class RiskOwner(BaseModel):
    owner_user_id: uuid.UUID | None = None


class RiskReopen(RiskDecision):
    pass


class RiskAction(BaseModel):
    action: Literal["review", "assess", "monitor", "resolve", "accept", "reopen"]
    reason: str | None = Field(default=None, max_length=2000)
    mitigation_plan: str | None = Field(default=None, max_length=4000)
    mitigation_links: list[dict[str, Any]] | None = None
    owner_user_id: uuid.UUID | None = None
