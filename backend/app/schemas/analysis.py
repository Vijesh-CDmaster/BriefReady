"""Analysis, requirement and evidence contracts."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import RequirementCategory, RequirementStatus


class AnalysisRequest(BaseModel):
    """Run an analysis over one preserved source request."""

    source_id: uuid.UUID
    use_ai: bool = True
    redactions: list[dict] | None = None


class EvidenceResponse(BaseModel):
    """The verified (or unverified) quotation behind a requirement."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    requirement_id: uuid.UUID
    # Exposed as ``source_id``: the original request the quotation comes from.
    source_id: uuid.UUID = Field(validation_alias="source_request_id")
    quote: str
    char_start: int | None
    char_end: int | None
    verification_status: str
    match_kind: str
    source_sha256: str
    verified_at: datetime | None
    created_at: datetime


class RequirementResponse(BaseModel):
    """One requirement with every piece of evidence attached to it."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    analysis_run_id: uuid.UUID
    statement: str
    category: str
    status: str
    is_explicit: bool
    confidence: float | None
    provenance: str
    created_at: datetime
    updated_at: datetime
    reviewed_by_id: uuid.UUID | None = None
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    review_note: str | None = None
    archived_by_id: uuid.UUID | None = None
    archived_at: datetime | None = None
    deleted_at: datetime | None = None
    is_archived: bool = False
    version: int = 1
    converted_from_id: uuid.UUID | None = None
    evidence: list[EvidenceResponse] = Field(default_factory=list)


class AnalysisResponse(BaseModel):
    """One analysis run with its requirements."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    project_id: uuid.UUID
    source_request_id: uuid.UUID
    engine: str
    status: str
    ai_available: bool
    ai_model: str | None
    notice: str | None
    failure_code: str | None
    latency_ms: int | None
    requirement_count: int
    created_at: datetime
    completed_at: datetime | None
    requirements: list[RequirementResponse] = Field(default_factory=list)


class AnalysisRunSummary(BaseModel):
    """A compact row for the project's analysis history."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    source_request_id: uuid.UUID
    engine: str
    status: str
    ai_available: bool
    notice: str | None
    requirement_count: int
    created_at: datetime
    completed_at: datetime | None


class AnalysisListResponse(BaseModel):
    """Analysis history for one project, newest first."""

    items: list[AnalysisRunSummary]
    total: int


class RequirementUpdateRequest(BaseModel):
    """A human correction to one requirement."""

    statement: str | None = Field(default=None, min_length=1, max_length=4000)
    category: RequirementCategory | None = None
    status: RequirementStatus | None = None
    note: str | None = Field(default=None, max_length=2000)
    version: int


class RequirementCreateRequest(BaseModel):
    """A manually added requirement."""

    source_id: uuid.UUID
    analysis_run_id: uuid.UUID | None = None
    statement: str = Field(min_length=1, max_length=4000)
    category: RequirementCategory
    status: RequirementStatus = RequirementStatus.UNCLEAR
    quote: str | None = None


class RequirementReviewRequest(BaseModel):
    """One human review action on a requirement."""

    action: str
    note: str | None = Field(default=None, max_length=2000)
    version: int


class RequirementConversionRequest(BaseModel):
    """Convert an assumption into an evidence-backed confirmed requirement."""

    source_id: uuid.UUID | None = None
    quote: str | None = Field(default=None, max_length=4000)
    statement: str | None = Field(default=None, min_length=1, max_length=4000)
    note: str | None = Field(default=None, max_length=2000)
    version: int


class ClarificationRequest(BaseModel):
    """Request clarification for an assumption/requirement."""

    question: str | None = Field(default=None, max_length=2000)
    priority: str = "medium"
    note: str | None = Field(default=None, max_length=2000)


class RequirementDecisionResponse(BaseModel):
    """One append-only review decision."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    requirement_id: uuid.UUID
    project_id: uuid.UUID | None = None
    actor_user_id: uuid.UUID | None = None
    actor: str | None = None
    action: str
    previous_status: str | None = None
    new_status: str
    note: str | None = None
    created_at: datetime


class ClarificationReplyRequest(BaseModel):
    """Record a client reply against a clarification question."""

    text: str = Field(min_length=20, max_length=10000)


class ClarificationReplyResponse(BaseModel):
    """A recorded client reply with provenance."""

    question_id: uuid.UUID
    source_id: uuid.UUID
    reply_text: str
    replied_at: datetime | None = None
    replied_by: str | None = None


class AttachReplyEvidenceRequest(BaseModel):
    """Attach a verified quotation from a client reply to a requirement."""

    quote: str = Field(min_length=1, max_length=4000)
    source_id: uuid.UUID | None = None
    note: str | None = Field(default=None, max_length=2000)
