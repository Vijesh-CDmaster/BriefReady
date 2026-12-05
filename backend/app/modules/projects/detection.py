"""Deterministic project-type detection (Spec §4.2).

Rules only: no AI call, no network, stable output for identical input. The
score is the number of matched signals per type, normalised against the best
possible match for that type, so the result is explainable in the UI.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.models.enums import ProjectType, mode_for_type

#: Weighted signals per project type. Keywords are matched case-insensitively
#: on word boundaries, so "api" does not match inside "capital".
_SIGNALS: dict[ProjectType, tuple[str, ...]] = {
    ProjectType.WEBSITE: (
        "website", "web site", "landing page", "homepage", "webpage", "wordpress",
        "web design", "brochure site", "portfolio site",
    ),
    ProjectType.MOBILE_APP: (
        "mobile app", "android", "ios", "iphone", "app store", "play store",
        "react native", "flutter", "mobile application",
    ),
    ProjectType.SAAS: (
        "saas", "subscription", "multi-tenant", "multi tenant", "billing",
        "free trial", "per seat", "dashboard for customers", "user accounts",
    ),
    ProjectType.ECOMMERCE: (
        "ecommerce", "e-commerce", "online store", "shop", "cart", "checkout",
        "product catalogue", "product catalog", "payment gateway", "stripe",
        "shipping", "inventory",
    ),
    ProjectType.API: (
        "api", "rest", "graphql", "endpoint", "webhook", "integration",
        "openapi", "swagger", "sdk",
    ),
    ProjectType.AUTOMATION: (
        "automation", "automate", "workflow", "zapier", "n8n", "cron",
        "scraper", "scraping", "bot", "rpa", "scheduled job",
    ),
    ProjectType.BOOK: (
        "book", "manuscript", "novel", "chapter", "chapters", "ebook", "e-book",
        "memoir", "publishing", "isbn", "proofread", "typeset", "kindle",
    ),
    ProjectType.BRAND: (
        "logo", "brand", "branding", "identity", "visual identity", "palette",
        "typography", "style guide", "packaging", "rebrand", "moodboard",
    ),
    ProjectType.AI_ML: (
        "machine learning", "ml model", "ai model", "chatbot", "llm", "classifier",
        "classification", "training data", "dataset", "fine-tune", "fine tune",
        "prediction", "neural", "computer vision", "nlp", "rag", "embedding",
        "accuracy target", "model evaluation",
    ),
}

#: Additional signals for a general/other project, used only as a tie-breaker.
_GENERAL_SIGNALS = ("consulting", "general", "advice", "audit", "review")

MAX_EXCERPT = 6


@dataclass(frozen=True)
class DetectionResult:
    """Explainable result of the rule-based detector."""

    project_type: ProjectType
    project_mode: str
    confidence: float
    matched_signals: tuple[str, ...]
    runner_up: ProjectType | None
    runner_up_score: float


def _matches(text: str, phrase: str) -> bool:
    pattern = r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])"
    return re.search(pattern, text) is not None


def detect_project_type(text: str) -> DetectionResult:
    """Classify ``text`` into a project type using keyword rules only."""
    normalized = " ".join(text.lower().split())
    scores: dict[ProjectType, list[str]] = {}
    for project_type, phrases in _SIGNALS.items():
        hits = [phrase for phrase in phrases if _matches(normalized, phrase)]
        if hits:
            scores[project_type] = hits

    if not scores:
        general_hits = [phrase for phrase in _GENERAL_SIGNALS if _matches(normalized, phrase)]
        return DetectionResult(
            project_type=ProjectType.GENERAL,
            project_mode=mode_for_type(ProjectType.GENERAL).value,
            confidence=0.0,
            matched_signals=tuple(general_hits[:MAX_EXCERPT]),
            runner_up=None,
            runner_up_score=0.0,
        )

    ranked = sorted(
        scores.items(),
        key=lambda item: (-len(item[1]), item[0].value),
    )
    best_type, best_hits = ranked[0]
    best_score = len(best_hits)
    runner_type, runner_hits = ranked[1] if len(ranked) > 1 else (None, [])
    runner_score = len(runner_hits)

    # Confidence blends absolute evidence with the margin over the runner-up.
    total = sum(len(hits) for hits in scores.values())
    margin = 1.0 if runner_score == 0 else (best_score - runner_score) / best_score
    confidence = round(min(0.95, 0.45 + 0.35 * (best_score / total) + 0.2 * margin), 3)

    return DetectionResult(
        project_type=best_type,
        project_mode=mode_for_type(best_type).value,
        confidence=confidence,
        matched_signals=tuple(best_hits[:MAX_EXCERPT]),
        runner_up=runner_type,
        runner_up_score=float(runner_score),
    )
