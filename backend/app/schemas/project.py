"""Project request/response contracts."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import ProjectType


class ProjectCreate(BaseModel):
    """Create a project inside a workspace."""

    name: str = Field(min_length=1, max_length=200)
    client_label: str | None = Field(default=None, max_length=160)
    description: str | None = Field(default=None, max_length=4000)
    project_type: ProjectType = ProjectType.GENERAL


class ProjectUpdate(BaseModel):
    """Editable project metadata."""

    name: str | None = Field(default=None, min_length=1, max_length=200)
    client_label: str | None = Field(default=None, max_length=160)
    description: str | None = Field(default=None, max_length=4000)
    project_type: ProjectType | None = None


class ProjectResponse(BaseModel):
    """A project with its derived mode and request statistics."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    client_label: str | None
    description: str | None
    project_type: str
    project_mode: str
    mode_source: str
    status: str
    created_at: datetime
    updated_at: datetime

    source_count: int = 0


class ProjectListResponse(BaseModel):
    """Paginated project list."""

    items: list[ProjectResponse]
    total: int
    has_more: bool


class DetectTypeRequest(BaseModel):
    """Text to classify."""

    text: str = Field(min_length=1, max_length=200_000)


class DetectTypeResponse(BaseModel):
    """Explainable detection result."""

    project_type: str
    project_mode: str
    confidence: float
    matched_signals: list[str]
    runner_up: str | None
    runner_up_score: float
