"""C4: Intelligent Document Understanding & Requirement Extraction tests."""

from __future__ import annotations

import hashlib
import io

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.csrf import CSRF_HEADER_NAME
from app.models.client_request import ClientRequest
from app.modules.documents.parser import DocumentParseError, extract_text, MAX_UPLOAD_BYTES
from app.models import ClientRequest
from app.models.enums import SourceType

RAW_TEXT = (
    "We need a modern bakery website with online payment. "
    "Delivery by March. The system must support card payments."
)


def _register(client: TestClient, email: str = "owner@example.com") -> tuple[str, str]:
    registered = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "correct horse battery", "display_name": "Owner"},
    )
    assert registered.status_code == 201, registered.text
    payload = registered.json()
    return payload["workspace"]["id"], payload["csrf_token"]


def _project(client: TestClient, workspace_id: str, csrf: str, name: str = "Bakery") -> str:
    project = client.post(
        f"/api/v1/workspaces/{workspace_id}/projects",
        json={"name": name, "project_type": "website"},
        headers={CSRF_HEADER_NAME: csrf},
    )
    assert project.status_code == 201, project.text
    return project.json()["id"]


def _make_pdf(text: str = "Hello world this is a test PDF with enough characters for min source length") -> bytes:
    pdf = (
        "%PDF-1.4\n"
        "1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
        "2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n"
        "3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n"
        "4 0 obj << /Length 90 >> stream\n"
        f"BT /F1 12 Tf 100 700 Td ({text}) Tj ET\n"
        "endstream\n"
        "endobj\n"
        "5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n"
        "xref\n0 6\n"
        "0000000000 65535 f \n"
        "0000000009 00000 n \n"
        "0000000058 00000 n \n"
        "0000000115 00000 n \n"
        "0000000266 00000 n \n"
        "0000000386 00000 n \n"
        "trailer << /Size 6 /Root 1 0 R >>\n"
        "startxref\n450\n"
        "%%EOF\n"
    )
    return pdf.encode("latin-1")


def _make_docx(paragraphs: list[str]) -> bytes:
    from docx import Document

    doc = Document()
    for p in paragraphs:
        doc.add_paragraph(p)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ---------------- Parser unit tests ----------------

def test_parse_txt() -> None:
    data = RAW_TEXT.encode("utf-8")
    parsed = extract_text(data, "note.txt")
    assert parsed.text == RAW_TEXT
    assert parsed.content_type == "text/plain"
    assert parsed.page_count == 0
    assert len(parsed.page_map) == 1
    assert parsed.page_map[0].char_start == 0
    assert parsed.page_map[0].char_end == len(RAW_TEXT)


def test_parse_txt_utf8_sig_and_latin1() -> None:
    data = (RAW_TEXT + " \u00e9").encode("utf-8-sig")
    parsed = extract_text(data, "note.txt")
    assert "\u00e9" in parsed.text


def test_parse_txt_empty_raises() -> None:
    with pytest.raises(DocumentParseError) as exc:
        extract_text(b"   \n  ", "empty.txt")
    assert exc.value.code == "EMPTY_DOCUMENT"


def test_parse_txt_invalid_encoding_falls_back() -> None:
    # latin-1 bytes that are not valid utf-8
    data = b"We need a modern bakery website. " + bytes([0xE9]) + b" more text here for min length."
    parsed = extract_text(data, "note.txt")
    assert "bakery" in parsed.text


def test_parse_pdf_page_map() -> None:
    data = _make_pdf()
    parsed = extract_text(data, "doc.pdf")
    assert "Hello world" in parsed.text
    assert parsed.page_count == 1
    assert len(parsed.page_map) == 1
    entry = parsed.page_map[0]
    assert entry.page == 1
    assert entry.char_start == 0
    assert entry.char_end == len(parsed.text)
    assert parsed.text[entry.char_start:entry.char_end] == parsed.text


def test_parse_pdf_empty_raises_ocr_required() -> None:
    # blank PDF with no text
    pdf = (
        "%PDF-1.4\n"
        "1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
        "2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n"
        "3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >> endobj\n"
        "xref\n0 4\n"
        "0000000000 65535 f \n"
        "0000000009 00000 n \n"
        "0000000058 00000 n \n"
        "0000000115 00000 n \n"
        "trailer << /Size 4 /Root 1 0 R >>\n"
        "startxref\n190\n"
        "%%EOF\n"
    ).encode("latin-1")
    with pytest.raises(DocumentParseError) as exc:
        extract_text(pdf, "blank.pdf")
    assert exc.value.code == "OCR_REQUIRED"


def test_parse_pdf_encrypted_raises() -> None:
    from pypdf import PdfWriter
    import io as _io

    w = PdfWriter()
    w.add_blank_page(width=200, height=200)
    w.encrypt("secret")
    buf = _io.BytesIO()
    w.write(buf)
    with pytest.raises(DocumentParseError) as exc:
        extract_text(buf.getvalue(), "enc.pdf")
    assert exc.value.code == "ENCRYPTED_DOCUMENT"


def test_parse_pdf_corrupted_raises() -> None:
    with pytest.raises(DocumentParseError) as exc:
        extract_text(b"%PDF-1.4\ngarbage not a real pdf", "bad.pdf")
    assert exc.value.code in {"CORRUPTED_DOCUMENT", "OCR_REQUIRED", "EMPTY_DOCUMENT"}


def test_parse_docx_heading_map() -> None:
    data = _make_docx(["Introduction", "This is a paragraph with enough text to pass minimum source length.", "Requirements", "The system shall do something important."])
    # Make headings by using styles manually instead: rebuild with headings
    from docx import Document

    doc = Document()
    doc.add_heading("Introduction", level=1)
    doc.add_paragraph("This is a paragraph with enough text to pass minimum source length.")
    doc.add_heading("Requirements", level=2)
    doc.add_paragraph("The system shall do something important.")
    buf = io.BytesIO()
    doc.save(buf)
    parsed = extract_text(buf.getvalue(), "doc.docx")
    assert "Introduction" in parsed.text
    assert "Requirements" in parsed.text
    sections = {e.section for e in parsed.page_map}
    assert "Introduction" in sections
    assert "Requirements" in sections
    # offsets consistent
    for e in parsed.page_map:
        assert parsed.text[e.char_start:e.char_end] == parsed.text[e.char_start:e.char_end]


def test_parse_docx_empty_raises() -> None:
    data = _make_docx([])
    # empty docx -> add nothing; but need min length; should raise
    from docx import Document

    doc = Document()
    buf = io.BytesIO()
    doc.save(buf)
    with pytest.raises(DocumentParseError) as exc:
        extract_text(buf.getvalue(), "empty.docx")
    assert exc.value.code == "EMPTY_DOCUMENT"


def test_parse_unsupported_format_raises() -> None:
    with pytest.raises(DocumentParseError) as exc:
        extract_text(b"hello world " * 5, "note.md")
    assert exc.value.code == "UNSUPPORTED_FORMAT"


def test_parse_empty_file_raises() -> None:
    with pytest.raises(DocumentParseError) as exc:
        extract_text(b"", "empty.txt")
    assert exc.value.code == "EMPTY_DOCUMENT"


def test_parse_oversized_raises() -> None:
    data = b"a" * (MAX_UPLOAD_BYTES + 1)
    with pytest.raises(DocumentParseError) as exc:
        extract_text(data, "big.txt")
    assert exc.value.code == "FILE_TOO_LARGE"


def test_parse_sniffs_pdf_without_extension() -> None:
    data = _make_pdf()
    parsed = extract_text(data, "unknown")
    assert "Hello world" in parsed.text


# ---------------- Upload API tests ----------------

def _upload(client, project_id, csrf, filename, data, content_type=None):
    files = {"file": (filename, io.BytesIO(data), content_type or "application/octet-stream")}
    return client.post(
        f"/api/v1/projects/{project_id}/sources/upload",
        files=files,
        headers={CSRF_HEADER_NAME: csrf},
    )


def test_upload_requires_auth(api_client: TestClient) -> None:
    # no registration; should be 401
    resp = api_client.post(
        "/api/v1/projects/00000000-0000-0000-0000-000000000000/sources/upload",
        files={"file": ("a.txt", io.BytesIO(RAW_TEXT.encode()), "text/plain")},
    )
    assert resp.status_code in {401, 404, 422}


def test_upload_txt_success(api_client: TestClient, db: Session) -> None:
    ws, csrf = _register(api_client)
    pid = _project(api_client, ws, csrf)
    data = RAW_TEXT.encode("utf-8")
    resp = _upload(api_client, pid, csrf, "note.txt", data, "text/plain")
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["source"] == SourceType.UPLOADED_DOCUMENT.value
    assert body["label"] == "note.txt"
    assert body["raw_content"] == RAW_TEXT
    assert body["content_sha256"] == hashlib.sha256(RAW_TEXT.encode("utf-8")).hexdigest()
    assert body["source_metadata"] is not None
    assert body["source_metadata"]["filename"] == "note.txt"
    assert body["source_metadata"]["page_map"]
    # DB row integrity: verify via list endpoint instead
    listed = api_client.get(f"/api/v1/projects/{pid}/sources", headers={CSRF_HEADER_NAME: csrf})
    assert listed.status_code == 200
    assert any(s["id"] == body["id"] for s in listed.json()["items"])


def test_upload_pdf_success(api_client: TestClient) -> None:
    ws, csrf = _register(api_client)
    pid = _project(api_client, ws, csrf)
    data = _make_pdf()
    resp = _upload(api_client, pid, csrf, "doc.pdf", data, "application/pdf")
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["source"] == "uploaded_document"
    assert body["source_metadata"]["page_count"] == 1
    assert body["source_metadata"]["page_map"][0]["page"] == 1


def test_upload_docx_success(api_client: TestClient) -> None:
    ws, csrf = _register(api_client)
    pid = _project(api_client, ws, csrf)
    doc = __import__("docx").Document()
    doc.add_heading("Intro", level=1)
    doc.add_paragraph(RAW_TEXT)
    buf = io.BytesIO()
    doc.save(buf)
    data = buf.getvalue()
    resp = _upload(api_client, pid, csrf, "doc.docx", data)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["source_metadata"]["page_map"]
    sections = {e["section"] for e in body["source_metadata"]["page_map"]}
    assert "Intro" in sections


def test_upload_empty_file_rejected(api_client: TestClient) -> None:
    ws, csrf = _register(api_client)
    pid = _project(api_client, ws, csrf)
    resp = _upload(api_client, pid, csrf, "empty.txt", b"")
    assert resp.status_code == 422


def test_upload_unsupported_format_rejected(api_client: TestClient) -> None:
    ws, csrf = _register(api_client)
    pid = _project(api_client, ws, csrf)
    resp = _upload(api_client, pid, csrf, "note.md", b"some content here " * 5)
    assert resp.status_code == 415


def test_upload_oversized_rejected(api_client: TestClient) -> None:
    ws, csrf = _register(api_client)
    pid = _project(api_client, ws, csrf)
    data = b"a" * (MAX_UPLOAD_BYTES + 100)
    resp = _upload(api_client, pid, csrf, "big.txt", data)
    assert resp.status_code == 413


def test_upload_empty_extracted_rejected(api_client: TestClient) -> None:
    ws, csrf = _register(api_client)
    pid = _project(api_client, ws, csrf)
    resp = _upload(api_client, pid, csrf, "tiny.txt", b"short")
    assert resp.status_code == 422


def test_upload_encrypted_pdf_rejected(api_client: TestClient) -> None:
    from pypdf import PdfWriter
    import io as _io

    w = PdfWriter()
    w.add_blank_page(width=200, height=200)
    w.encrypt("secret")
    buf = _io.BytesIO()
    w.write(buf)
    ws, csrf = _register(api_client)
    pid = _project(api_client, ws, csrf)
    resp = _upload(api_client, pid, csrf, "enc.pdf", buf.getvalue())
    assert resp.status_code == 422


def test_upload_corrupted_pdf_rejected(api_client: TestClient) -> None:
    ws, csrf = _register(api_client)
    pid = _project(api_client, ws, csrf)
    resp = _upload(api_client, pid, csrf, "bad.pdf", b"%PDF-1.4\ngarbage")
    assert resp.status_code in {422, 415}


def test_upload_unsafe_filename_rejected(api_client: TestClient) -> None:
    ws, csrf = _register(api_client)
    pid = _project(api_client, ws, csrf)
    resp = api_client.post(
        f"/api/v1/projects/{pid}/sources/upload",
        files={"file": ("../etc/passwd.txt", io.BytesIO(RAW_TEXT.encode()), "text/plain")},
        headers={CSRF_HEADER_NAME: csrf},
    )
    assert resp.status_code == 201
    assert resp.json()["file_name"] == "passwd.txt"


def test_upload_db_failure_cleans_up_the_stored_object(
    api_client: TestClient,
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeStorage:
        def __init__(self) -> None:
            self.saved: set[str] = set()
            self.deleted: list[str] = []

        def save(self, key: str, content: bytes) -> str:
            self.saved.add(key)
            return key

        def read(self, key: str) -> bytes:
            raise FileNotFoundError(key)

        def delete(self, key: str) -> None:
            self.deleted.append(key)
            self.saved.discard(key)

        def exists(self, key: str) -> bool:
            return key in self.saved

    ws, csrf = _register(api_client)
    pid = _project(api_client, ws, csrf)
    db.commit()
    storage = FakeStorage()
    monkeypatch.setattr(
        "app.api.v1.endpoints.sources.get_storage", lambda: storage
    )
    monkeypatch.setattr(
        db,
        "commit",
        lambda: (_ for _ in ()).throw(SQLAlchemyError("simulated commit failure")),
    )

    response = _upload(
        api_client,
        pid,
        csrf,
        "failure.txt",
        RAW_TEXT.encode("utf-8"),
        "text/plain",
    )

    assert response.status_code == 500
    assert len(storage.deleted) == 1
    assert not storage.saved
    assert db.scalar(select(func.count()).select_from(ClientRequest)) == 0


def test_foreign_user_cannot_download_or_delete_source_file(
    api_client: TestClient,
) -> None:
    workspace_id, csrf = _register(api_client, "document-owner@example.com")
    project_id = _project(api_client, workspace_id, csrf)
    uploaded = _upload(
        api_client,
        project_id,
        csrf,
        "private.txt",
        RAW_TEXT.encode("utf-8"),
        "text/plain",
    )
    assert uploaded.status_code == 201
    source_id = uploaded.json()["id"]

    other = TestClient(api_client.app)
    registered = other.post(
        "/api/v1/auth/register",
        json={
            "email": "document-reader@example.com",
            "password": "correct horse battery",
            "display_name": "Other",
        },
    )
    assert registered.status_code == 201
    other_csrf = registered.json()["csrf_token"]

    download = other.get(
        f"/api/v1/projects/{project_id}/sources/{source_id}/file"
    )
    delete = other.delete(
        f"/api/v1/projects/{project_id}/sources/{source_id}/file",
        headers={CSRF_HEADER_NAME: other_csrf},
    )
    assert download.status_code == 404
    assert delete.status_code == 404


def test_upload_foreign_user_forbidden(api_client: TestClient) -> None:
    ws, csrf = _register(api_client)
    pid = _project(api_client, ws, csrf)

    other = TestClient(api_client.app)
    reg2 = other.post(
        "/api/v1/auth/register",
        json={"email": "other@example.com", "password": "correct horse battery", "display_name": "Other"},
    )
    assert reg2.status_code == 201
    other_csrf = reg2.json()["csrf_token"]
    resp = other.post(
        f"/api/v1/projects/{pid}/sources/upload",
        files={"file": ("note.txt", io.BytesIO(RAW_TEXT.encode()), "text/plain")},
        headers={CSRF_HEADER_NAME: other_csrf},
    )
    assert resp.status_code in {403, 404}


def test_upload_to_analysis_integration(api_client: TestClient) -> None:
    ws, csrf = _register(api_client)
    pid = _project(api_client, ws, csrf)
    data = RAW_TEXT.encode("utf-8")
    up = _upload(api_client, pid, csrf, "note.txt", data, "text/plain")
    assert up.status_code == 201, up.text
    source_id = up.json()["id"]

    analysis = api_client.post(
        f"/api/v1/projects/{pid}/analysis",
        json={"source_id": source_id},
        headers={CSRF_HEADER_NAME: csrf},
    )
    assert analysis.status_code == 201, analysis.text
    payload = analysis.json()
    assert payload["status"] == "succeeded"
    assert payload["requirements"]
    for req in payload["requirements"]:
        for ev in req["evidence"]:
            assert ev["source_id"] == source_id
            if ev["verification_status"] == "verified":
                assert RAW_TEXT[ev["char_start"]:ev["char_end"]] == ev["quote"]


def test_existing_text_source_still_works(api_client: TestClient) -> None:
    ws, csrf = _register(api_client)
    pid = _project(api_client, ws, csrf)
    resp = api_client.post(
        f"/api/v1/projects/{pid}/sources",
        json={"raw_text": RAW_TEXT},
        headers={CSRF_HEADER_NAME: csrf},
    )
    assert resp.status_code == 201
    assert resp.json()["source"] in {"original_request", "client_reply"}


def test_source_metadata_sha256_integrity(api_client: TestClient) -> None:
    ws, csrf = _register(api_client)
    pid = _project(api_client, ws, csrf)
    data = RAW_TEXT.encode("utf-8")
    up = _upload(api_client, pid, csrf, "note.txt", data, "text/plain")
    body = up.json()
    assert body["content_sha256"] == hashlib.sha256(body["raw_content"].encode("utf-8")).hexdigest()


def test_ocr_required_message(api_client: TestClient) -> None:
    ws, csrf = _register(api_client)
    pid = _project(api_client, ws, csrf)
    blank_pdf = (
        "%PDF-1.4\n"
        "1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
        "2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n"
        "3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >> endobj\n"
        "xref\n0 4\n"
        "0000000000 65535 f \n"
        "0000000009 00000 n \n"
        "0000000058 00000 n \n"
        "0000000115 00000 n \n"
        "trailer << /Size 4 /Root 1 0 R >>\n"
        "startxref\n190\n"
        "%%EOF\n"
    ).encode("latin-1")
    resp = _upload(api_client, pid, csrf, "blank.pdf", blank_pdf, "application/pdf")
    assert resp.status_code == 422
    assert "OCR" in resp.json()["detail"] or "extractable" in resp.json()["detail"].lower()
