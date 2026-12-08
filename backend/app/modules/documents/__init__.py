"""Document parsing (PDF, DOCX, TXT) for CodeAstra.

Lightweight, CPU-only, offline. Produces normalized text plus a page/section
character-offset map so extracted requirements stay traceable to their source.
"""

from app.modules.documents.parser import (
    MAX_UPLOAD_BYTES,
    DocumentParseError,
    ParsedDocument,
    extract_text,
)

__all__ = ["MAX_UPLOAD_BYTES", "DocumentParseError", "ParsedDocument", "extract_text"]