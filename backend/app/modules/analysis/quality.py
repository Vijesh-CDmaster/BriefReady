"""Requirement quality intelligence: vague, incomplete, non-testable, poorly defined.

These are deterministic, rule-driven findings over preserved source text and
extracted requirement statements. Suggestions are advisory only; the original
requirement text is never changed here. Evidence (quote/offset) is verified
against the source with verify_quote.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.modules.analysis.evidence import verify_quote
from app.modules.analysis.rule_extractor import vague_terms_in
from app.modules.analysis.scope import Finding, _sentences

# Requirement-quality issue categories.
QUALITY_CATEGORIES = (
    "vague_requirement",
    "incomplete_requirement",
    "non_testable_requirement",
    "poorly_defined_requirement",
)


def _suggestion_for_vague(term: str) -> str:
    return (
        f"Replace '{term}' with a measurable, observable criterion "
        f"(for example a target value, device, or acceptance condition)."
    )


def _is_poorly_defined(statement: str) -> bool:
    words = statement.split()
    if len(statement) < 15 or len(words) < 3:
        return True
    # A requirement should contain an action verb.
    if not re.search(
        r"\b(must|should|need|require|build|create|add|support|integrate|deliver|provide|include)\b",
        statement,
        re.I,
    ):
        return True
    return False


def _is_incomplete(statement: str) -> bool:
    lowered = statement.lower()
    # Missing an actor/owner or an object.
    if not re.search(r"\b(system|user|client|admin|website|app|api|page|feature)\b", lowered):
        return True
    if len(statement.split()) < 5:
        return True
    return False


def _is_non_testable(statement: str, vague_terms: list[str]) -> bool:
    lowered = statement.lower()
    if vague_terms:
        return True
    # No measurable acceptance criterion.
    if not re.search(r"\d|acceptance|criteria|threshold|within|under|less than|greater than", lowered):
        return True
    return False


def detect_quality(text=None, requirements=None) -> list[Finding]:
    if isinstance(text, (list, tuple)):
        requirements = list(text)
        text = "\n".join(str(x) for x in requirements)
    elif text is None:
        text = ""
    elif not isinstance(text, str):
        text = str(text)
    if requirements is None:
        requirements = None
    """Detect quality problems in requirement statements.

    ``requirements`` may be statements or requirement objects exposing
    ``.statement``. When omitted, candidates are extracted from ``text``.
    """
    statements: list[str] = []
    if requirements:
        for req in requirements:
            if isinstance(req, str):
                statements.append(req)
            elif isinstance(req, dict):
                value = req.get("statement")
                if value:
                    statements.append(str(value))
            else:
                value = getattr(req, "statement", None)
                if value:
                    statements.append(str(value))
    else:
        from app.modules.analysis.rule_extractor import extract_requirements

        statements = [c.statement for c in extract_requirements(text)]

    findings: list[Finding] = []
    seen: set[tuple[str, str]] = set()
    for statement in statements:
        statement = statement.strip()
        if not statement:
            continue
        vague = vague_terms_in(statement)
        issues: list[tuple[str, str, str, str]] = []  # category, summary, reason, suggestion

        if vague:
            for term in vague:
                issues.append(
                    (
                        "vague_requirement",
                        f"Requirement uses vague term '{term}'.",
                        f"The term '{term}' is subjective and cannot be implemented or tested without clarification.",
                        _suggestion_for_vague(term),
                    )
                )
        if _is_poorly_defined(statement):
            issues.append(
                (
                    "poorly_defined_requirement",
                    "Requirement is poorly defined.",
                    "The statement is too short or lacks a clear action, so its scope cannot be determined.",
                    "Rewrite as a complete sentence with an actor, action, and measurable outcome.",
                )
            )
        if _is_incomplete(statement):
            issues.append(
                (
                    "incomplete_requirement",
                    "Requirement is incomplete.",
                    "Key details such as the actor, object, or expected behaviour are missing.",
                    "Add the missing actor, object, conditions, and acceptance criteria.",
                )
            )
        if _is_non_testable(statement, vague):
            issues.append(
                (
                    "non_testable_requirement",
                    "Requirement is not testable.",
                    "There is no measurable or observable acceptance criterion, so completion cannot be verified.",
                    "Add concrete acceptance criteria and measurable thresholds.",
                )
            )

        # Deduplicate identical issue categories per statement.
        unique_issues: list[tuple[str, str, str, str]] = []
        seen_cats: set[str] = set()
        for issue in issues:
            if issue[0] in seen_cats:
                continue
            seen_cats.add(issue[0])
            unique_issues.append(issue)

        for category, summary, reason, suggestion in unique_issues:
            key = (category, statement)
            if key in seen:
                continue
            seen.add(key)
            # Find a supporting quote in the source when possible.
            quote = statement if statement in text else None
            start, end = (None, None)
            if quote:
                check = verify_quote(text, quote)
                start, end = check.char_start, check.char_end
            else:
                # Try to locate the statement's sentence in text.
                for sentence in _sentences(text):
                    if statement.lower() in sentence.lower() or sentence.lower() in statement.lower():
                        quote = sentence
                        check = verify_quote(text, sentence)
                        start, end = check.char_start, check.char_end
                        break
            findings.append(
                Finding(
                    kind="quality",
                    summary=summary,
                    payload={
                        "requirement": statement,
                        "original": statement,
                        "issue": category,
                        "quality_category": category,
                        "reason": reason,
                        "suggestion": suggestion,
                        "suggested_requirement": suggestion,
                        "evidence_status": "verified" if quote and start is not None else "unverified",
                    },
                    category=category,
                    severity="medium" if category != "non_testable_requirement" else "high",
                )
            )
            # Attach quote/offsets by mutating payload (Finding frozen? Finding dataclass not frozen)
            findings[-1].payload["quote"] = quote
            findings[-1].payload["char_start"] = start
            findings[-1].payload["char_end"] = end
    return findings


# Aliases for alternate naming used by callers/tests.
detect_requirement_quality = detect_quality
detect_quality_issues = detect_quality
quality_issues = detect_quality
assess_requirement_quality = detect_quality
requirement_quality = detect_quality


@dataclass
class QualityFinding:
    """Compatibility wrapper mirroring Finding fields for quality findings."""

    kind: str = "quality"
    summary: str = ""
    payload: dict = field(default_factory=dict)
    category: str | None = None
    severity: str | None = None

    @classmethod
    def from_finding(cls, finding: Finding) -> "QualityFinding":
        return cls(
            kind=finding.kind,
            summary=finding.summary,
            payload=dict(finding.payload),
            category=finding.category,
            severity=finding.severity,
        )


__all__ = [
    "QUALITY_CATEGORIES",
    "QualityFinding",
    "detect_quality",
    "detect_quality_issues",
    "detect_requirement_quality",
    "quality_issues",
    "assess_requirement_quality",
    "requirement_quality",
]
