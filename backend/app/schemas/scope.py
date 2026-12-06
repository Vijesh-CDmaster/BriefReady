"""Schemas for scope intelligence."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class FindingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    source_id: uuid.UUID | None = Field(
        default=None, validation_alias="source_request_id"
    )
    kind: str
    priority: str
    severity: str | None = None
    ambiguity_category: str | None = None
    conflict_category: str | None = None
    importance: str | None = None
    requirement_id: uuid.UUID | None = None
    related_requirement_id: uuid.UUID | None = None
    reviewed_by_id: uuid.UUID | None = None
    reviewed_at: datetime | None = None
    title: str
    detail: str
    quote: str | None
    char_start: int | None
    char_end: int | None
    status: str
    resolution_reason: str | None
    resolved_at: datetime | None
    detected_at: datetime
    extra: dict | None = None


class FindingList(BaseModel):
    items: list[FindingResponse]
    total: int
    counts: dict[str, int] = Field(default_factory=dict)


class ScopeSummary(BaseModel):
    """Separate indicators; never collapsed into one misleading score."""

    ambiguities: int
    gaps: int
    conflicts: int
    blockers: int
    open: int
    resolved: int


class ImportanceUpdateRequest(BaseModel):
    importance: str = Field(min_length=1, max_length=20)

    @field_validator("importance")
    @classmethod
    def _known_importance(cls, value: str) -> str:
        if value not in {"required", "recommended", "optional", "not_applicable"}:
            raise ValueError(
                "importance must be 'required', 'recommended', 'optional' or 'not_applicable'"
            )
        return value


class ResolveRequest(BaseModel):
    status: str = "resolved"
    reason: str = Field(min_length=3, max_length=2000)

    @field_validator("status")
    @classmethod
    def _known_status(cls, value: str) -> str:
        if value not in {"resolved", "dismissed", "not_applicable"}:
            raise ValueError("status must be 'resolved', 'dismissed' or 'not_applicable'")
        return value
