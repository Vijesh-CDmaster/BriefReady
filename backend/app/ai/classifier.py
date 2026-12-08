"""Phase 0: rules-only classification.

This module is the only classification entry point while ML is unavailable.
It delegates to the existing deterministic detector and never loads, downloads
or activates a model. ``ML_AVAILABLE`` is therefore always False, which the API
reports explicitly so callers are not misled into thinking analysis failed when
it succeeded by rules.

The result contract lives in :mod:`app.schemas.analysis` so schemas stay
loadable without any AI code; this module is the thin rules adapter that fills
it.
"""

from __future__ import annotations

from app.ai import ML_CLASSIFIER_AVAILABLE  # noqa: F401 re-exported for callers
from app.modules.projects.detection import DetectionResult, detect_project_type
from app.schemas.classification import AnalysisResult

__all__ = ["ML_CLASSIFIER_AVAILABLE", "AnalysisResult", "classify_with_rules"]


def classify_with_rules(text: str) -> AnalysisResult:
    """Classify ``text`` with the deterministic rules-only detector."""
    result: DetectionResult = detect_project_type(text)
    return AnalysisResult(
        project_type=result.project_type,
        project_mode=result.project_mode,
        confidence=result.confidence,
        matched_signals=result.matched_signals,
        runner_up=result.runner_up,
        runner_up_score=result.runner_up_score,
    )