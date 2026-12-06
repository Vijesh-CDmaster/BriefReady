"""Deterministic quotation verification (Product Spec Module 7).

The model never supplies trusted offsets. This module locates the quotation in
the preserved source text and returns the offsets it computed itself. Exact
substring matches are the norm; a whitespace-only difference may produce an
``interpretive`` match, which is never enough to confirm a requirement.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.models.enums import EvidenceMatch, EvidenceStatus

#: A quotation must be long enough to be meaningful evidence.
MIN_QUOTE_LENGTH = 3


@dataclass(frozen=True)
class EvidenceCheck:
    """The verifier's verdict for one proposed quotation."""

    status: str
    match_kind: str
    char_start: int | None
    char_end: int | None
    reason: str

    @property
    def is_verified(self) -> bool:
        return self.status == EvidenceStatus.VERIFIED.value


def _unverified(reason: str) -> EvidenceCheck:
    return EvidenceCheck(
        status=EvidenceStatus.UNVERIFIED.value,
        match_kind=EvidenceMatch.NONE.value,
        char_start=None,
        char_end=None,
        reason=reason,
    )


def _collapse_whitespace(text: str) -> tuple[str, list[int]]:
    """Collapse runs of whitespace, keeping each character's source offset."""
    collapsed: list[str] = []
    offsets: list[int] = []
    for index, char in enumerate(text):
        if char.isspace():
            if not collapsed or collapsed[-1] == " ":
                continue
            collapsed.append(" ")
            offsets.append(index)
        else:
            collapsed.append(char)
            offsets.append(index)
    return "".join(collapsed), offsets


def verify_quote(
    source_text: str, quote: str, proposed_start: int | None = None
) -> EvidenceCheck:
    """Locate ``quote`` in ``source_text`` and return computed offsets.

    ``proposed_start`` is only a hint. It is accepted when the text actually
    matches there; otherwise the quotation is searched for. A hint can never
    produce a verified verdict on its own.
    """
    if not source_text or not quote or not quote.strip():
        return _unverified("The quotation is empty.")
    if len(quote.strip()) < MIN_QUOTE_LENGTH:
        return _unverified("The quotation is too short to be evidence.")

    # Exact substring match at the proposed offset, only after re-checking it.
    if (
        proposed_start is not None
        and 0 <= proposed_start <= len(source_text) - len(quote)
        and source_text[proposed_start : proposed_start + len(quote)] == quote
    ):
        return EvidenceCheck(
            status=EvidenceStatus.VERIFIED.value,
            match_kind=EvidenceMatch.EXACT.value,
            char_start=proposed_start,
            char_end=proposed_start + len(quote),
            reason="Exact match at the proposed offset, re-checked by the server.",
        )

    index = source_text.find(quote)
    if index != -1:
        second = source_text.find(quote, index + 1)
        note = (
            "Exact match; the quotation appears more than once, first position kept."
            if second != -1
            else "Exact match found by the server."
        )
        return EvidenceCheck(
            status=EvidenceStatus.VERIFIED.value,
            match_kind=EvidenceMatch.EXACT.value,
            char_start=index,
            char_end=index + len(quote),
            reason=note,
        )

    # Whitespace-only differences: a spelling-level comparison.
    collapsed_source, offsets = _collapse_whitespace(source_text)
    collapsed_quote, _ = _collapse_whitespace(quote)
    collapsed_quote = collapsed_quote.strip()
    if collapsed_quote:
        normalized_index = collapsed_source.find(collapsed_quote)
        if normalized_index != -1:
            start = offsets[normalized_index]
            end = offsets[normalized_index + len(collapsed_quote) - 1] + 1
            return EvidenceCheck(
                status=EvidenceStatus.INTERPRETIVE.value,
                match_kind=EvidenceMatch.NORMALIZED.value,
                char_start=start,
                char_end=end,
                reason=(
                    "Only whitespace differs. An approximate match is never "
                    "treated as automatically verified."
                ),
            )

    return _unverified("The quotation does not appear in the source text.")


__all__ = ["EvidenceCheck", "MIN_QUOTE_LENGTH", "verify_quote"]
