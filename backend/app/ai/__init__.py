"""Phase 0 AI package.

Model activation is deliberately impossible while no trained classifier exists:
there is no model loader, no configuration flag to flip, and no artefact to load.
The only classification entry point is
:func:`app.ai.classifier.classify_with_rules`, which is rules-only.

Scope note: these flags describe the *project-type classifier* only. BriefReady
also ships AI-powered requirement extraction (``app.modules.ai.client``), which
is configured independently, so this module never claims that "AI" as a whole is
unavailable.
"""

from __future__ import annotations

#: True only if a trained classification model could be loaded and used.
ML_CLASSIFIER_AVAILABLE = False

#: Human-readable reason surfaced to API clients when the classifier is absent.
CLASSIFIER_UNAVAILABLE_REASON = "No trained classification model is configured"

__all__ = ["CLASSIFIER_UNAVAILABLE_REASON", "ML_CLASSIFIER_AVAILABLE"]
