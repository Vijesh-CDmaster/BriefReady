"""Client request (source) request/response contracts."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import SourceType


class SourceCreate(BaseModel):
    """Add a new evidence source to a project."""

    # Length is validated in the endpoint so short requests return the stable
    # SOURCE_EMPTY error code instead of a generic validation failure.
    raw_text: str = Field(max_length=200_000)
    source_type: SourceType = SourceType.ORIGINAL_REQUEST
    label: str | None = Field(default=None, max_length=200)


class SourceResponse(BaseModel):
    """An immutable evidence source."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    project_id: uuid.UUID | None
    source: str
    label: str | None
    raw_content: str
    content_sha256: str
    source_metadata: dict | None = None
    pii_redacted: bool
    received_at: datetime
    created_at: datetime
    deleted_at: datetime | None
    file_name: str | None = None
    file_size: int | None = None
    file_content_type: str | None = None
    file_sha256: str | None = None


class SourceListResponse(BaseModel):
    """Sources for one project, newest first."""

    items: list[SourceResponse]
    total: int
