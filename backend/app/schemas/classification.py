"""Project-type classification contracts (Phase 0: rules only).

Classification is a distinct capability from requirement analysis: it never
creates an analysis run, never writes evidence and never calls a provider. These
models therefore live in their own module, separate from
``app.schemas.analysis`` (analysis runs, requirements and evidence).

The rules classifier always answers, so ``status`` only ever reports
``rules_only``. Classifier availability is carried by the separate
``ml_available`` field, so a successful rules answer is never confused with a
missing model.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.ai import CLASSIFIER_UNAVAILABLE_REASON, ML_CLASSIFIER_AVAILABLE
from app.models.enums import ProjectType


class AnalysisResult(BaseModel):
    """A classification proposal returned by the Phase 0 rules detector."""

    model_config = ConfigDict(frozen=True)

    project_type: ProjectType
    project_mode: str
    confidence: float
    matched_signals: tuple[str, ...]
    runner_up: ProjectType | None
    runner_up_score: float
    requires_approval: bool = True


class AnalyzeRequest(BaseModel):
    """Text to classify. Must be non-empty, non-whitespace and within the source limit."""

    text: str = Field(min_length=1, max_length=200_000)

    @field_validator("text")
    @classmethod
    def _text_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("text must not be empty or whitespace-only")
        return value


class ClassificationResponse(BaseModel):
    """A rules-only classification proposal for a project.

    ``status`` is always ``rules_only``. ``ml_available`` mirrors
    :data:`app.ai.ML_CLASSIFIER_AVAILABLE` and stays separate from ``status`` so
    classifier availability is never confused with whether classification
    succeeded.
    """

    model_config = ConfigDict(frozen=True)

    status: Literal["rules_only"] = "rules_only"
    ml_available: bool = ML_CLASSIFIER_AVAILABLE
    classifier_unavailable_reason: str | None = CLASSIFIER_UNAVAILABLE_REASON
    result: AnalysisResult
    requires_approval: bool = True


__all__ = ["AnalysisResult", "AnalyzeRequest", "ClassificationResponse"]
