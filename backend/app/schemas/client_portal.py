"""Request contracts for project-scoped client invitations and replies."""

from __future__ import annotations

import re
import uuid
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class ClientInvitationCreate(BaseModel):
    recipient_email: str | None = Field(default=None, max_length=254)
    expires_in_days: int = Field(default=14, ge=1, le=30)

    @field_validator("recipient_email")
    @classmethod
    def normalize_email(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        normalized = value.strip().lower()
        if not _EMAIL.fullmatch(normalized):
            raise ValueError("Enter a valid email address.")
        return normalized


class ClientPortalQuestionResponse(BaseModel):
    question_id: uuid.UUID
    text: str = Field(default="", max_length=10000)
    response_state: Literal["answered", "unknown"] = "answered"

    @model_validator(mode="after")
    def require_answer_text(self) -> "ClientPortalQuestionResponse":
        if self.response_state == "answered" and len(self.text.strip()) < 20:
            raise ValueError("An answer must be at least 20 characters.")
        return self


class ClientPortalMessage(BaseModel):
    text: str = Field(min_length=20, max_length=10000)


class ClientPortalBriefDecision(BaseModel):
    brief_id: uuid.UUID
    content_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    action: Literal["approve", "request_changes"]
    reason: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def require_change_request_reason(self) -> "ClientPortalBriefDecision":
        if self.action == "request_changes" and len(self.reason.strip()) < 10:
            raise ValueError("A change request must include at least 10 characters.")
        return self
