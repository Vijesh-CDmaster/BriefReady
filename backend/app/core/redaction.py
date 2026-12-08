"""Redaction helpers for sensitive identifiers before external AI processing.

The preserved source text stays immutable; redaction only affects the copy
sent to the AI provider. Evidence verification still runs against the original.
"""

from __future__ import annotations

import re

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE = re.compile(r"(?<!\d)(?:\+?\d[\d\s\-().]{7,}\d)(?!\d)")


def redact_pii(text: str) -> str:
    """Replace emails and phone numbers with a placeholder."""
    result = _EMAIL.sub("[REDACTED_EMAIL]", text)
    result = _PHONE.sub("[REDACTED_PHONE]", result)
    return result


def redact_spans(text: str, spans: list[tuple[int, int]], placeholder: str = "[REDACTED]") -> str:
    """Redact the given character-offset spans (applied in reverse order)."""
    if not spans:
        return text
    # sort and merge
    ordered = sorted(spans)
    result = list(text)
    # build output by slicing
    out: list[str] = []
    cursor = 0
    for start, end in ordered:
        if start < cursor:
            continue
        out.append(text[cursor:start])
        out.append(placeholder)
        cursor = max(cursor, end)
    out.append(text[cursor:])
    return "".join(out)


def contains_pii(text: str) -> bool:
    return bool(_EMAIL.search(text) or _PHONE.search(text))
