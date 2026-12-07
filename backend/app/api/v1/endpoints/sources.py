"""Original request intake: immutable evidence sources."""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone

import os

from fastapi import APIRouter, Depends, File, Query, UploadFile

from app.modules.documents import DocumentParseError, extract_text, MAX_UPLOAD_BYTES as MAX_UPLOAD_FILE_BYTES

from app.api.v1.deps import CurrentUser, DbSession, require_project_permission
from app.core.errors import AppError, ErrorCode
from app.models.client_request import ClientRequest
from app.models.enums import SourceType
from app.modules.audit.service import record_event
from app.modules.workspaces.permissions import Permission
from app.schemas.request import SourceCreate, SourceListResponse, SourceResponse
from sqlalchemy import func, select

router = APIRouter(tags=["sources"])

MIN_SOURCE_LENGTH = 20
MAX_SOURCE_LENGTH = 50000


def _to_response(source: ClientRequest) -> SourceResponse:
    return SourceResponse.model_validate(source)


@router.post(
    "/projects/{project_id}/sources",
    response_model=SourceResponse,
    status_code=201,
    summary="Add an original request or client reply",
)
def create_source(
    project_id: uuid.UUID,
    payload: SourceCreate,
    db: DbSession,
    user: CurrentUser,
) -> SourceResponse:
    """Store the request verbatim with a server-computed SHA-256 hash."""
    project = require_project_permission(db, project_id, user, Permission.CLIENT_REQUEST_CREATE)

    text = payload.raw_text
    if len(text.strip()) < MIN_SOURCE_LENGTH:
        raise AppError(
            ErrorCode.SOURCE_EMPTY,
            f"Request text must be at least {MIN_SOURCE_LENGTH} characters.",
            422,
        )
    if len(text) > MAX_SOURCE_LENGTH:
        raise AppError(
            ErrorCode.SOURCE_EMPTY,
            f"Request text must be at most {MAX_SOURCE_LENGTH} characters.",
            422,
        )

    source = ClientRequest(
        workspace_id=project.workspace_id,
        project_id=project.id,
        created_by_id=user.id,
        raw_content=text,
        content_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        source=payload.source_type.value,
        label=payload.label,
        received_at=datetime.now(timezone.utc),
    )
    db.add(source)
    db.flush()

    record_event(
        db,
        workspace_id=project.workspace_id,
        project_id=project.id,
        action="created",
        entity_type="source",
        entity_id=source.id,
        actor_user_id=user.id,
        new_value={
            "source_type": source.source,
            "content_sha256": source.content_sha256,
            "characters": len(text),
        },
    )
    db.flush()
    return _to_response(source)


@router.get(
    "/projects/{project_id}/sources",
    response_model=SourceListResponse,
    summary="List sources for a project",
)
def list_sources(
    project_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    include_archived: bool = Query(default=False),
) -> SourceListResponse:
    """Return sources newest first; archived sources are hidden by default."""
    project = require_project_permission(db, project_id, user, Permission.CLIENT_REQUEST_READ)

    statement = select(ClientRequest).where(ClientRequest.project_id == project.id)
    if not include_archived:
        statement = statement.where(ClientRequest.deleted_at.is_(None))
    statement = statement.order_by(ClientRequest.created_at.desc(), ClientRequest.id.desc())
    items = list(db.scalars(statement).all())

    total = db.scalar(
        select(func.count())
        .select_from(ClientRequest)
        .where(ClientRequest.project_id == project.id)
    )
    return SourceListResponse(
        items=[_to_response(item) for item in items], total=int(total or 0)
    )


@router.get(
    "/sources/{source_id}",
    response_model=SourceResponse,
    summary="Read one evidence source verbatim",
)
def get_source(source_id: uuid.UUID, db: DbSession, user: CurrentUser) -> SourceResponse:
    """Return a single source the user may read."""
    source = db.get(ClientRequest, source_id)
    if source is None:
        raise AppError(ErrorCode.SOURCE_NOT_FOUND, "Source not found.", 404)
    require_project_permission(db, source.project_id, user, Permission.CLIENT_REQUEST_READ)  # type: ignore[arg-type]
    return _to_response(source)


@router.post(
    "/sources/{source_id}/archive",
    response_model=SourceResponse,
    summary="Soft-delete a source (evidence rows are never destroyed)",
)
def archive_source(
    source_id: uuid.UUID, db: DbSession, user: CurrentUser
) -> SourceResponse:
    """Hide a source without deleting the preserved text."""
    source = db.get(ClientRequest, source_id)
    if source is None:
        raise AppError(ErrorCode.SOURCE_NOT_FOUND, "Source not found.", 404)
    project = require_project_permission(
        db, source.project_id, user, Permission.CLIENT_REQUEST_CREATE  # type: ignore[arg-type]
    )
    if source.deleted_at is None:
        source.deleted_at = datetime.now(timezone.utc)
        record_event(
            db,
            workspace_id=project.workspace_id,
            project_id=project.id,
            action="archived",
            entity_type="source",
            entity_id=source.id,
            actor_user_id=user.id,
        )
        db.flush()
    return _to_response(source)


_ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt"}


@router.post(
    "/projects/{project_id}/sources/upload",
    response_model=SourceResponse,
    status_code=201,
    summary="Upload a document as an immutable evidence source",
)
async def upload_source(
    project_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    file: UploadFile = File(...),
) -> SourceResponse:
    """Parse an uploaded document and store its extracted text as a source."""
    project = require_project_permission(db, project_id, user, Permission.CLIENT_REQUEST_CREATE)

    raw_filename = file.filename or ""
    filename = os.path.basename(raw_filename).strip()
    if not filename or filename in (".", "..") or "/" in raw_filename or chr(0) in raw_filename:
        raise AppError(ErrorCode.INVALID_INPUT, "Unsafe or missing filename.", 422)
    if len(filename) > 200:
        raise AppError(ErrorCode.INVALID_INPUT, "Filename is too long.", 422)
    _, ext = os.path.splitext(filename.lower())
    if ext not in _ALLOWED_EXTENSIONS:
        raise AppError(
            ErrorCode.INVALID_INPUT,
            "Unsupported file type. Supported: PDF, DOCX, TXT.",
            415,
        )

    data = await file.read()
    if not data:
        raise AppError(ErrorCode.SOURCE_EMPTY, "The uploaded file is empty.", 422)
    if len(data) > MAX_UPLOAD_FILE_BYTES:
        raise AppError(
            ErrorCode.SOURCE_TOO_LARGE,
            f"File exceeds the maximum size of {MAX_UPLOAD_FILE_BYTES} bytes.",
            413,
        )

    try:
        parsed = extract_text(data, filename)
    except DocumentParseError as exc:
        code_map = {
            "EMPTY_DOCUMENT": ErrorCode.SOURCE_EMPTY,
            "FILE_TOO_LARGE": ErrorCode.SOURCE_TOO_LARGE,
            "UNSUPPORTED_FORMAT": ErrorCode.INVALID_INPUT,
            "CORRUPTED_DOCUMENT": ErrorCode.INVALID_INPUT,
            "ENCRYPTED_DOCUMENT": ErrorCode.INVALID_INPUT,
            "OCR_REQUIRED": ErrorCode.INVALID_INPUT,
        }
        err_code = code_map.get(exc.code, ErrorCode.INVALID_INPUT)
        status = 413 if exc.code == "FILE_TOO_LARGE" else 422
        raise AppError(err_code, exc.message, status) from exc

    text = parsed.text
    if len(text.strip()) < MIN_SOURCE_LENGTH:
        raise AppError(
            ErrorCode.SOURCE_EMPTY,
            f"Extracted text must be at least {MIN_SOURCE_LENGTH} characters.",
            422,
        )
    if len(text) > MAX_SOURCE_LENGTH:
        raise AppError(
            ErrorCode.SOURCE_EMPTY,
            f"Extracted text must be at most {MAX_SOURCE_LENGTH} characters.",
            422,
        )

    source = ClientRequest(
        workspace_id=project.workspace_id,
        project_id=project.id,
        created_by_id=user.id,
        raw_content=text,
        content_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        source=SourceType.UPLOADED_DOCUMENT.value,
        label=filename,
        received_at=datetime.now(timezone.utc),
        source_metadata={
            "filename": filename,
            "content_type": parsed.content_type,
            "page_count": parsed.page_count,
            "page_map": parsed.page_map_as_list(),
        },
    )
    db.add(source)
    db.flush()

    record_event(
        db,
        workspace_id=project.workspace_id,
        project_id=project.id,
        action="created",
        entity_type="source",
        entity_id=source.id,
        actor_user_id=user.id,
        new_value={
            "source_type": source.source,
            "content_sha256": source.content_sha256,
            "characters": len(text),
            "filename": filename,
            "page_count": parsed.page_count,
        },
    )
    db.flush()
    return _to_response(source)
