"""Lightweight document text extraction with source-location preservation.

Design rules:

* Only text-based PDFs are supported. A PDF with no extractable text yields
  ``OCR_REQUIRED`` rather than an empty analysis.
* Page numbers come from the parser's own page iteration; they are never
  invented.
* Section names come only from detected headings; ``None`` when none found.
* Character offsets are computed against the normalized extracted text.
* No heavy models, no network, no paid APIs.
"""

from __future__ import annotations

import io
import re
from dataclasses import asdict, dataclass, field
from typing import Any

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB hard cap for uploads


class DocumentParseError(Exception):
    """Raised when a document cannot be parsed into usable text."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class PageMapEntry:
    char_start: int
    char_end: int
    page: int | None = None
    section: str | None = None


@dataclass
class ParsedDocument:
    text: str
    page_map: list[PageMapEntry] = field(default_factory=list)
    filename: str = ""
    content_type: str = ""
    page_count: int = 0

    def page_map_as_list(self) -> list[dict[str, Any]]:
        return [asdict(e) for e in self.page_map]


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


def _is_heading(line: str) -> bool:
    stripped = line.strip()
    if not stripped or len(stripped) > 120:
        return False
    if stripped.endswith((".", "!", "?", ";", ",")):
        return False
    # All caps or Title Case with few words.
    words = stripped.split()
    if len(words) > 12:
        return False
    if stripped.isupper():
        return True
    if stripped.istitle():
        return True
    # Markdown-style heading.
    if stripped.startswith("#"):
        return True
    return False


def _normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


# --------------------------------------------------------------------------- #
# TXT
# --------------------------------------------------------------------------- #


def _parse_txt(data: bytes, filename: str) -> ParsedDocument:
    text = None
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            text = None
            continue
    if text is None:
        raise DocumentParseError("CORRUPTED_DOCUMENT", "Could not decode text file.")
    text = _normalize_newlines(text)
    if not text.strip():
        raise DocumentParseError("EMPTY_DOCUMENT", "The text file contains no text.")
    return ParsedDocument(
        text=text,
        page_map=[PageMapEntry(char_start=0, char_end=len(text), page=None, section=None)],
        filename=filename,
        content_type="text/plain",
        page_count=0,
    )


# --------------------------------------------------------------------------- #
# PDF
# --------------------------------------------------------------------------- #


def _parse_pdf(data: bytes, filename: str) -> ParsedDocument:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise DocumentParseError(
            "UNSUPPORTED_FORMAT", "PDF support is not installed (pypdf)."
        ) from exc

    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception as exc:
        raise DocumentParseError("CORRUPTED_DOCUMENT", "The PDF could not be read.") from exc

    if getattr(reader, "is_encrypted", False):
        try:
            reader.decrypt("")
        except Exception:
            raise DocumentParseError(
                "ENCRYPTED_DOCUMENT", "The PDF is encrypted and cannot be read."
            )
        # Re-check after attempted empty-password decrypt.
        if getattr(reader, "is_encrypted", False):
            raise DocumentParseError(
                "ENCRYPTED_DOCUMENT", "The PDF is encrypted and cannot be read."
            )

    pages_text: list[str] = []
    try:
        for page in reader.pages:
            try:
                pages_text.append(page.extract_text() or "")
            except Exception:
                pages_text.append("")
    except Exception as exc:
        raise DocumentParseError("CORRUPTED_DOCUMENT", "The PDF could not be read.") from exc

    # Build normalized text with page boundaries.
    parts: list[str] = []
    page_map: list[PageMapEntry] = []
    cursor = 0
    current_section: str | None = None
    for index, page_text in enumerate(pages_text, start=1):
        normalized = _normalize_newlines(page_text)
        # Detect a leading heading on the page for section tracking.
        for line in normalized.split("\n"):
            if _is_heading(line):
                current_section = line.strip().lstrip("#").strip()
                break
        if parts:
            # Separate pages with a blank line.
            separator = "\n\n"
            parts.append(separator)
            cursor += len(separator)
        start = cursor
        parts.append(normalized)
        cursor += len(normalized)
        page_map.append(
            PageMapEntry(char_start=start, char_end=cursor, page=index, section=current_section)
        )

    text = "".join(parts)
    if not text.strip():
        raise DocumentParseError(
            "OCR_REQUIRED",
            "The PDF contains no extractable text. OCR is required for scanned documents.",
        )

    return ParsedDocument(
        text=text,
        page_map=page_map,
        filename=filename,
        content_type="application/pdf",
        page_count=len(pages_text),
    )


# --------------------------------------------------------------------------- #
# DOCX
# --------------------------------------------------------------------------- #


def _parse_docx(data: bytes, filename: str) -> ParsedDocument:
    try:
        import docx  # python-docx
    except ImportError as exc:
        raise DocumentParseError(
            "UNSUPPORTED_FORMAT", "DOCX support is not installed (python-docx)."
        ) from exc

    try:
        document = docx.Document(io.BytesIO(data))
    except Exception as exc:
        raise DocumentParseError("CORRUPTED_DOCUMENT", "The DOCX could not be read.") from exc

    # Collect paragraphs in document order, tracking headings as sections.
    blocks: list[tuple[str, str | None]] = []  # (text, section)
    current_section: str | None = None
    for paragraph in document.paragraphs:
        text = paragraph.text or ""
        style_name = getattr(paragraph.style, "name", "") or ""
        is_heading = style_name.lower().startswith("heading") or _is_heading(text)
        if is_heading and text.strip():
            current_section = text.strip().lstrip("#").strip()
        blocks.append((text, current_section))

    # Include table text (as plain paragraphs) for completeness.
    for table in document.tables:
        for row in table.rows:
            cells = [cell.text for cell in row.cells]
            line = " | ".join(cells)
            if line.strip():
                blocks.append((line, current_section))

    # Build normalized text.
    lines: list[str] = []
    for text, _section in blocks:
        lines.append(text)
    raw_text = "\n".join(lines)
    text = _normalize_newlines(raw_text)

    # Build page map by section: each contiguous run of paragraphs under a
    # heading becomes one entry with that section. Page is None for DOCX.
    page_map: list[PageMapEntry] = []
    cursor = 0
    # Re-walk to produce per-block offsets.
    # We'll group consecutive blocks with the same section.
    i = 0
    # Simpler: one entry per paragraph block, preserving offsets.
    # Compute offsets by re-joining.
    # Rebuild with offsets.
    offset = 0
    # Group blocks into runs by section.
    runs: list[tuple[str, str | None, int, int]] = []  # text, section, start, end
    # Build full text again tracking per-block.
    full_parts: list[str] = []
    block_meta: list[tuple[int, int, str | None]] = []  # start, end, section
    pos = 0
    for text, section in blocks:
        # include trailing newline
        chunk = text + "\n"
        start = pos
        pos += len(chunk)
        block_meta.append((start, pos, section))
        full_parts.append(chunk)
    full_text = "".join(full_parts)
    # Merge adjacent blocks with same section into runs.
    if block_meta:
        run_start, run_end, run_section = block_meta[0]
        for start, end, section in block_meta[1:]:
            if section == run_section:
                run_end = end
            else:
                runs.append((full_text[run_start:run_end], run_section, run_start, run_end))
                run_start, run_end, run_section = start, end, section
        runs.append((full_text[run_start:run_end], run_section, run_start, run_end))
    for _t, section, start, end in runs:
        page_map.append(PageMapEntry(char_start=start, char_end=end, page=None, section=section))

    if not text.strip():
        raise DocumentParseError("EMPTY_DOCUMENT", "The DOCX contains no text.")

    return ParsedDocument(
        text=full_text if full_text.strip() else text,
        page_map=page_map,
        filename=filename,
        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        page_count=0,
    )


# --------------------------------------------------------------------------- #
# Dispatcher
# --------------------------------------------------------------------------- #


def _detect_type(filename: str, data: bytes) -> str:
    name = (filename or "").lower()
    if name.endswith(".pdf"):
        return "pdf"
    if name.endswith(".docx"):
        return "docx"
    if name.endswith(".txt"):
        return "txt"
    # Sniff
    if data[:4] == b"%PDF":
        return "pdf"
    if data[:2] == b"PK":
        return "docx"
    return "unknown"


def extract_text(data: bytes, filename: str) -> ParsedDocument:
    if not data:
        raise DocumentParseError("EMPTY_DOCUMENT", "The uploaded file is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise DocumentParseError(
            "FILE_TOO_LARGE",
            f"File exceeds the maximum size of {MAX_UPLOAD_BYTES} bytes.",
        )

    doc_type = _detect_type(filename, data)
    if doc_type == "pdf":
        return _parse_pdf(data, filename)
    if doc_type == "docx":
        return _parse_docx(data, filename)
    if doc_type == "txt":
        return _parse_txt(data, filename)
    raise DocumentParseError(
        "UNSUPPORTED_FORMAT",
        "Unsupported file type. Supported: PDF, DOCX, TXT.",
    )
