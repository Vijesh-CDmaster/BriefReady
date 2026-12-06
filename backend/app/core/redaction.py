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


def contains_pii(text: str) -> bool:
    return bool(_EMAIL.search(text) or _PHONE.search(text))
