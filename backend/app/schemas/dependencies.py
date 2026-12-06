"""Schemas for requirement dependency management."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


DEPENDENCY_TYPES = {"blocks", "depends_on", "related_to", "prerequisite"}
DEPENDENCY_STATUSES = {"suggested", "active", "completed", "rejected"}


class DependencyCreate(BaseModel):
    source_requirement_id: uuid.UUID
    target_requirement_id: uuid.UUID
    dependency_type: str
    explanation: str = Field(min_length=3, max_length=2000)
    source_request_id: uuid.UUID | None = None

    @field_validator("dependency_type")
    @classmethod
    def _known_type(cls, value: str) -> str:
        if value not in DEPENDENCY_TYPES:
            raise ValueError("dependency_type must be blocks, depends_on, related_to or prerequisite")
        return value


class DependencyUpdate(BaseModel):
    dependency_type: str | None = None
    explanation: str | None = Field(default=None, min_length=3, max_length=2000)
    status: str | None = None

    @field_validator("dependency_type")
    @classmethod
    def _known_type(cls, value: str | None) -> str | None:
        if value is not None and value not in DEPENDENCY_TYPES:
            raise ValueError("dependency_type must be blocks, depends_on, related_to or prerequisite")
        return value

    @field_validator("status")
    @classmethod
    def _known_status(cls, value: str | None) -> str | None:
        if value is not None and value not in DEPENDENCY_STATUSES:
            raise ValueError("status must be suggested, active, completed or rejected")
        return value


class DependencyActionRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=2000)


class DependencyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    source_requirement_id: uuid.UUID
    target_requirement_id: uuid.UUID
    dependency_type: str
    status: str
    explanation: str
    is_system_suggested: bool
    source_request_id: uuid.UUID | None = None
    created_by_id: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime


class DependencyList(BaseModel):
    items: list[DependencyResponse]
    total: int
    counts: dict[str, int] = Field(default_factory=dict)


class DependencyGraph(BaseModel):
    nodes: list[uuid.UUID]
    edges: list[dict]
    total: int
    active: int
    suggested: int
    completed: int
    rejected: int
    blocked_requirements: list[uuid.UUID]
    circular_dependency_count: int
    incomplete_prerequisites: int