"""Deterministic, rule-only requirement extraction (no AI required).

Every candidate carries the exact sentence it came from, so the verifier and
the database trigger can re-check it character-for-character. Rules are
deliberately conservative: a sentence becomes an explicit requirement only
when it contains a commitment cue, and a vague-only sentence is marked unclear
rather than being turned into an invented deliverable.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.models.enums import RequirementCategory


@dataclass(frozen=True)
class RequirementCandidate:
    """One proposed requirement with its supporting quotation."""

    statement: str
    category: str
    quote: str
    is_explicit: bool
    confidence: float | None = None


#: Words that signal the client is asking for or requiring something.
COMMITMENT_CUES: tuple[str, ...] = (
    "need",
    "needs",
    "needed",
    "must",
    "should",
    "require",
    "requires",
    "required",
    "want",
    "wants",
    "expect",
    "expects",
    "deliver",
    "delivers",
    "delivery",
    "provide",
    "provides",
    "include",
    "includes",
    "including",
    "build",
    "create",
    "add",
    "support",
    "supports",
    "integrate",
    "integration",
    "deadline",
    "budget",
    "launch",
    "by ",
    "before ",
    "asap",
)

#: Vague marketing words. Their presence alone never confirms a requirement.
VAGUE_TERMS: tuple[str, ...] = (
    "modern",
    "premium",
    "simple",
    "user-friendly",
    "user friendly",
    "fast",
    "quick",
    "quickly",
    "secure",
    "scalable",
    "professional",
    "complete",
    "attractive",
    "automatic",
    "advanced",
    "seamless",
    "asap",
    "soon",
    "nice",
    "clean",
    "better",
    "state-of-the-art",
    "world-class",
    "high quality",
    "high-quality",
)

#: Ordered keyword → category mapping; the first matching bucket wins.
_CATEGORY_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        RequirementCategory.DEADLINE.value,
        ("deadline", "asap", "launch", "by march", "by april", "by may", "by june",
         "next month", "next week", "before ", "weeks", "timeline", "go live"),
    ),
    (
        RequirementCategory.BUDGET.value,
        ("budget", "cost", "price", "pricing", "quote", "₹", "rs.", "rupees", "$", "payment terms"),
    ),
    (
        RequirementCategory.EXCLUSION.value,
        ("not needed", "not required", "exclude", "out of scope", "do not include",
         "don't include", "without "),
    ),
    (
        RequirementCategory.ACCEPTANCE_CRITERIA.value,
        ("acceptance", "sign off", "sign-off", "approval", "definition of done",
         "until i approve", "approve"),
    ),
    (
        RequirementCategory.INTEGRATION.value,
        ("integrat", "razorpay", "stripe", "paypal", "whatsapp", "crm", "mailchimp",
         "api", "gateway", "zapier", "third-party", "third party"),
    ),
    (
        RequirementCategory.TECH_CONSTRAINT.value,
        ("wordpress", "shopify", "react", "next.js", "flutter", "android", "ios",
         "technology", "hosting", "domain", "cms", "database", "python", "node"),
    ),
    (
        RequirementCategory.DESIGN_PREFERENCE.value,
        ("logo", "brand", "colour", "color", "font", "typography", "design",
         "visual", "look and feel", "premium look", "ui", "ux"),
    ),
    (
        RequirementCategory.CONTENT_ASSET.value,
        ("content", "copy", "photo", "photos", "image", "images", "video", "blog",
         "menu", "text for", "catalogue", "catalog", "assets"),
    ),
    (
        RequirementCategory.ROLE.value,
        ("admin", "role", "login", "log in", "sign up", "account", "permission",
         "user type", "customer account"),
    ),
    (
        RequirementCategory.RESPONSIBILITY.value,
        ("we will provide", "we'll provide", "client will", "i will", "you will",
         "developer will", "you handle", "we handle", "will send"),
    ),
    (
        RequirementCategory.NON_FUNCTIONAL.value,
        ("fast", "slow", "performance", "speed", "secure", "security", "responsive",
         "scalable", "accessib", "uptime", "offline"),
    ),
    (
        RequirementCategory.OUTPUT_FORMAT.value,
        ("pdf", "docx", "figma", "svg", "png", "jpg", "file format", "source file"),
    ),
    (
        RequirementCategory.DELIVERABLE.value,
        ("deliverable", "final files", "handover", "hand over", "package", "export"),
    ),
    (
        RequirementCategory.FEATURE.value,
        ("page", "pages", "feature", "form", "dashboard", "search", "cart",
         "checkout", "booking", "notification", "chat", "chatbot", "assistant",
         "website", "app", "module", "guide", "book", "chapter"),
    ),
    (
        RequirementCategory.OBJECTIVE.value,
        ("goal", "aim", "purpose", "helps", "so that", "in order to", "want to"),
    ),
)

_SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?;])\s+|\n+")
_WHITESPACE = re.compile(r"\s+")

#: Whole-word cue matching: "requirement" must not match the cue "require",
#: and an unrelated sentence must never become a commitment by accident.
_COMMITMENT_PATTERN = re.compile(
    r"(?<![a-z0-9])(?:"
    + "|".join(
        re.escape(cue) for cue in sorted(COMMITMENT_CUES, key=len, reverse=True)
    )
    + r")(?![a-z0-9])",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Sentence:
    """A sentence with exact source offsets."""

    start: int
    end: int
    text: str


def split_sentences(text: str) -> list[Sentence]:
    """Split ``text`` into sentences, preserving exact offsets."""
    sentences: list[Sentence] = []
    cursor = 0

    def _append(start: int, end: int) -> None:
        raw = text[start:end]
        stripped = raw.strip()
        if not stripped:
            return
        offset = start + (len(raw) - len(raw.lstrip()))
        sentences.append(
            Sentence(start=offset, end=offset + len(stripped), text=stripped)
        )

    for match in _SENTENCE_BOUNDARY.finditer(text):
        _append(cursor, match.start())
        cursor = match.end()
    _append(cursor, len(text))
    return sentences


def classify_category(sentence: str) -> str:
    """Return the first matching requirement category for a sentence."""
    lowered = sentence.lower()
    for category, keywords in _CATEGORY_RULES:
        if any(keyword in lowered for keyword in keywords):
            return category
    return RequirementCategory.FUNCTIONAL.value


def has_commitment_cue(sentence: str) -> bool:
    """Return whether a sentence asks for something concrete."""
    return _COMMITMENT_PATTERN.search(sentence) is not None


def vague_terms_in(sentence: str) -> list[str]:
    """Return the vague marketing words present in a sentence."""
    lowered = sentence.lower()
    return [term for term in VAGUE_TERMS if term in lowered]


def _clauses(sentence: str) -> list[str]:
    """Split a compound sentence into smaller requirement clauses."""
    parts = re.split(r"\s*(?:,|;|\band\b|\bor\b)\s*", sentence, flags=re.IGNORECASE)
    parts = [part.strip(" ,;") for part in parts if len(part.strip()) >= 4]
    if len(parts) <= 1:
        return [sentence]
    return parts


def _dedup_key(statement: str) -> str:
    return _WHITESPACE.sub(" ", statement).strip().lower()


def extract_requirements(
    text: str, project_type: str | None = None
) -> list[RequirementCandidate]:
    """Extract conservative, evidence-carrying candidates from raw text.

    Compound sentences are split into smaller clauses so multi-deliverable
    requests do not collapse into a single vague requirement. ``project_type``
    is accepted for mode-aware callers but does not relax evidence rules.
    """
    if not text.strip():
        return []

    candidates: list[RequirementCandidate] = []
    seen: set[str] = set()
    for sentence in split_sentences(text):
        if len(sentence.text) < 12:
            continue
        explicit = has_commitment_cue(sentence.text)
        vague = vague_terms_in(sentence.text)
        if not explicit and not vague:
            continue

        for clause in _clauses(sentence.text):
            normalized = _WHITESPACE.sub(" ", clause).strip()
            if len(normalized) < 4:
                continue
            key = _dedup_key(normalized)
            if key in seen:
                continue
            # Drop a clause that is already covered by a longer kept clause.
            if any(key in existing or existing in key for existing in seen):
                continue
            seen.add(key)

            # The quotation is always the concrete clause itself, which must be a
            # verifiable substring of the preserved source. We never fall back to
            # the whole sentence as evidence for an individual clause: that would
            # silently mark a sub-phrase as verified without checking it.
            if clause not in text:
                continue
            candidates.append(
                RequirementCandidate(
                    statement=normalized,
                    category=classify_category(
                        normalized if len(normalized) > 12 else sentence.text
                    ),
                    quote=clause,
                    is_explicit=explicit or has_commitment_cue(clause),
                    confidence=None,
                )
            )
    return candidates


__all__ = [
    "COMMITMENT_CUES",
    "VAGUE_TERMS",
    "RequirementCandidate",
    "Sentence",
    "classify_category",
    "extract_requirements",
    "has_commitment_cue",
    "split_sentences",
    "vague_terms_in",
]
