"""Deterministic, rule-based dependency suggestion.

No AI/ML. Suggestions are derived from explicit language in requirement
statements and remain ``suggested`` until a human approves them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class SuggestedDependency:
    source_statement: str
    target_statement: str
    dependency_type: str
    explanation: str


_PAIR_MARKERS: tuple[tuple[str, str], ...] = (
    ("depends on", "depends_on"),
    ("requires", "depends_on"),
    ("needs", "depends_on"),
    ("prerequisite", "prerequisite"),
    ("blocked by", "blocks"),
    ("waits for", "blocks"),
    ("after", "prerequisite"),
)


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def _match_requirement(statement: str, candidates: list[str]) -> str | None:
    """Return the candidate statement that best contains the referenced phrase."""
    needle = _normalize(statement)
    if len(needle) < 4:
        return None
    best: tuple[int, str] | None = None
    for cand in candidates:
        cn = _normalize(cand)
        if needle in cn:
            score = len(needle)
            if best is None or score > best[0]:
                best = (score, cand)
    return best[1] if best else None


def suggest_dependencies(statements: list[str]) -> list[SuggestedDependency]:
    """Produce reviewable dependency suggestions from requirement statements."""
    out: list[SuggestedDependency] = []
    seen: set[tuple[str, str, str]] = set()
    normalized = [_normalize(s) for s in statements]
    for i, src in enumerate(statements):
        low = _normalize(src)
        for marker, dep_type in _PAIR_MARKERS:
            if marker not in low:
                continue
            # The phrase after the marker is treated as the referenced requirement.
            idx = low.find(marker)
            tail = src[idx + len(marker) :].strip(" .,:;").strip()
            if not tail:
                continue
            # Try to resolve tail to one of the other statements.
            others = [s for j, s in enumerate(statements) if j != i]
            target = _match_requirement(tail, others)
            if target is None:
                # Fall back: any other statement sharing a significant token.
                target = _match_requirement(
                    " ".join(tail.split()[:6]), others
                )
            if target is None or target == src:
                continue
            key = (_normalize(src), _normalize(target), dep_type)
            if key in seen:
                continue
            seen.add(key)
            out.append(
                SuggestedDependency(
                    source_statement=src,
                    target_statement=target,
                    dependency_type=dep_type,
                    explanation=f"Detected from statement language: '{marker}'.",
                )
            )
    # Also handle "X must be available after Y is implemented" style: marker 'after'
    # already covered. Dedup by exact pair.
    return out


__all__ = ["SuggestedDependency", "suggest_dependencies"]