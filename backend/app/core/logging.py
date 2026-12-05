"""Structured logging configuration without exposing secrets or client content."""

import logging
import re
import sys

REDACTED = "[REDACTED]"

# key=value / key: value / JSON-style "key": "value" credentials.
_SENSITIVE_PATTERNS = (
    re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]+"),
    re.compile(
        r"(?i)\b(password|passwd|secret|token|authorization|api[_-]?key|"
        r"cookie|session[_-]?id|csrf)\b(\s*[:=]\s*)(\"[^\"]*\"|'[^']*'|[^\s,;&]+)"
    ),
    # Client request evidence must never be written to logs.
    re.compile(r"(?i)\b(raw_content|client_request_text|request_body)\b(\s*[:=]\s*)(.*)"),
)


def redact_sensitive(text: str) -> str:
    """Return ``text`` with credentials and client evidence removed."""
    redacted = text
    for pattern in _SENSITIVE_PATTERNS:
        if pattern.groups >= 3:
            redacted = pattern.sub(lambda m: f"{m.group(1)}{m.group(2)}{REDACTED}", redacted)
        else:
            redacted = pattern.sub(REDACTED, redacted)
    return redacted


class SensitiveDataFilter(logging.Filter):
    """Scrub credentials and client evidence from every formatted record."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # noqa: BLE001 - never break logging on odd args
            return True
        redacted = redact_sensitive(message)
        if redacted != message:
            record.msg = redacted
            record.args = ()
        return True


def configure_logging(level: str = "INFO") -> None:
    """Configure the root application logger with redaction enabled."""
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        stream=sys.stdout,
        force=True,
    )
    sensitive_filter = SensitiveDataFilter()
    for handler in logging.getLogger().handlers:
        if not any(isinstance(f, SensitiveDataFilter) for f in handler.filters):
            handler.addFilter(sensitive_filter)
