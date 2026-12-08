"""C8 request bodies for change records and impact decisions."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field


class ChangeCreate(BaseModel):
    """A manually recorded change (for data the product does not edit itself)."""

    change_type: Literal["addition", "modification", "removal", "reversion"]
    entity_type: Literal[
        "requirement", "dependency", "clarification", "project", "brief_section"
    ] = "project"
    entity_id: uuid.UUID | None = None
    requirement_id: uuid.UUID | None = None
    clarification_id: uuid.UUID | None = None
    field_name: str | None = Field(default=None, max_length=60)
    previous_value: dict[str, Any] | None = None
    new_value: dict[str, Any] | None = None
    reason: str | None = Field(default=None, max_length=4000)
    source_request_id: uuid.UUID | None = None


class ChangeDecision(BaseModel):
    action: Literal["accept", "reject", "request_changes"]
    reason: str = Field(min_length=3, max_length=2000)
