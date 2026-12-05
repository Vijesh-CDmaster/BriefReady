"""Sensitive values and client evidence must never reach log output."""

from __future__ import annotations

import logging

from app.core.logging import SensitiveDataFilter, redact_sensitive


def test_redact_sensitive_values() -> None:
    message = (
        "login attempt password=hunter2 token: abc123 "
        "Authorization: Bearer header.payload.signature api_key=sk-live-1"
    )
    redacted = redact_sensitive(message)

    for secret in ("hunter2", "abc123", "header.payload.signature", "sk-live-1"):
        assert secret not in redacted
    assert "[REDACTED]" in redacted


def test_client_request_content_is_redacted() -> None:
    redacted = redact_sensitive(
        "ingest raw_content: Client wants a 12 page brochure site by March"
    )
    assert "12 page brochure" not in redacted


def test_filter_scrubs_formatted_records() -> None:
    record = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="session token=%s for user",
        args=("tok_live_value",),
        exc_info=None,
    )

    assert SensitiveDataFilter().filter(record) is True
    assert "tok_live_value" not in record.getMessage()
    assert "[REDACTED]" in record.getMessage()
