"""Original request intake: immutable evidence sources."""

from __future__ import annotations

import hashlib
import logging
import os
import uuid
from datetime import datetime, timezone
from urllib.parse import quote

from fastapi import APIRouter, File, Form, Query, UploadFile
from fastapi.responses import Response
from sqlalchemy.exc import SQLAlchemyError

from app.api.v1.deps import CurrentUser, DbSession, require_project_permission
from app.core.errors import AppError, ErrorCode
from app.core.storage import get_storage
from app.models.client_request import ClientRequest
from app.models.enums import SourceType
from app.modules.audit.service import record_event
from app.modules.documents import (
    DocumentParseError,
    MAX_UPLOAD_BYTES as MAX_UPLOAD_FILE_BYTES,
    extract_text,
)
from app.modules.workspaces.permissions import Permission
from app.schemas.request import SourceCreate, SourceListResponse, SourceResponse
from sqlalchemy import func, select

router = APIRouter(tags=["sources"])
logger = logging.getLogger(__name__)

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
    label: str | None = Form(default=None),
) -> SourceResponse:
    project = require_project_permission(db, project_id, user, Permission.CLIENT_REQUEST_CREATE)

    original_name = (file.filename or "").strip()
    safe_name = os.path.basename(original_name.replace("\\", "/"))
    if not safe_name or safe_name in {".", ".."} or "\x00" in original_name:
        raise AppError(ErrorCode.INVALID_INPUT, "Unsafe or missing filename.", 422)
    if len(safe_name) > 200:
        raise AppError(ErrorCode.INVALID_INPUT, "Filename is too long.", 422)
    extension = os.path.splitext(safe_name.lower())[1]
    if extension not in {".pdf", ".docx", ".txt"}:
        raise AppError(ErrorCode.INVALID_INPUT, "Unsupported file type.", 415)

    content = await file.read()
    if len(content) == 0:
        raise AppError(ErrorCode.SOURCE_EMPTY, "The uploaded file is empty.", 422)
    if len(content) > MAX_UPLOAD_FILE_BYTES:
        raise AppError(
            ErrorCode.SOURCE_TOO_LARGE,
            f"File exceeds the maximum size of {MAX_UPLOAD_FILE_BYTES} bytes.",
            413,
        )

    try:
        parsed = extract_text(content, safe_name)
    except DocumentParseError as exc:
        error_code = {
            "EMPTY_DOCUMENT": ErrorCode.SOURCE_EMPTY,
            "FILE_TOO_LARGE": ErrorCode.SOURCE_TOO_LARGE,
        }.get(exc.code, ErrorCode.INVALID_INPUT)
        if exc.code == "UNSUPPORTED_FORMAT":
            status_code = 415
            error_code = ErrorCode.INVALID_INPUT
        elif exc.code == "FILE_TOO_LARGE":
            status_code = 413
        else:
            status_code = 422
        raise AppError(error_code, exc.message, status_code) from exc

    text = parsed.text
    if len(text.strip()) < MIN_SOURCE_LENGTH:
        raise AppError(
            ErrorCode.SOURCE_EMPTY,
            f"Extracted text must be at least {MIN_SOURCE_LENGTH} characters.",
            422,
        )
    if len(text) > MAX_SOURCE_LENGTH:
        raise AppError(
            ErrorCode.INVALID_INPUT,
            f"Extracted text must be at most {MAX_SOURCE_LENGTH} characters.",
            422,
        )

    file_hash = hashlib.sha256(content).hexdigest()

    existing = db.scalar(
        select(ClientRequest).where(
            ClientRequest.project_id == project.id,
            ClientRequest.file_sha256 == file_hash,
        )
    )
    if existing is not None:
        return _to_response(existing)

    source_id = uuid.uuid4()
    storage_key = f"{source_id}{extension}"
    storage = get_storage()
    try:
        storage.save(storage_key, content)
    except Exception as exc:
        try:
            storage.delete(storage_key)
        except Exception as cleanup_error:
            logger.error(
                "Failed to clean up uploaded object after storage failure (%s).",
                type(cleanup_error).__name__,
            )
        logger.error("Source upload storage failed (%s).", type(exc).__name__)
        raise AppError(
            ErrorCode.INTERNAL_ERROR, "Uploaded file could not be stored.", 500
        ) from exc

    source = ClientRequest(
        id=source_id,
        workspace_id=project.workspace_id,
        project_id=project.id,
        created_by_id=user.id,
        raw_content=text,
        content_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        source=SourceType.UPLOADED_DOCUMENT.value,
        label=(label.strip()[:200] if label and label.strip() else safe_name),
        received_at=datetime.now(timezone.utc),
        file_name=safe_name,
        file_size=len(content),
        file_content_type=parsed.content_type,
        file_sha256=file_hash,
        file_storage_path=storage_key,
        source_metadata={
            "filename": safe_name,
            "content_type": parsed.content_type,
            "page_count": parsed.page_count,
            "page_map": parsed.page_map_as_list(),
        },
    )
    try:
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
                "file_name": safe_name,
                "file_size": len(content),
                "content_sha256": source.content_sha256,
                "page_count": parsed.page_count,
            },
        )
        db.flush()
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        try:
            storage.delete(storage_key)
        except Exception as cleanup_error:
            logger.error(
                "Failed to clean up uploaded object after database failure (%s).",
                type(cleanup_error).__name__,
            )
        raise AppError(
            ErrorCode.INTERNAL_ERROR,
            "Uploaded file metadata could not be saved.",
            500,
        ) from exc
    return _to_response(source)


@router.get(
    "/projects/{project_id}/sources/{source_id}/file",
    summary="Download an uploaded source file",
)
def download_source_file(
    project_id: uuid.UUID,
    source_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
):
    project = require_project_permission(db, project_id, user, Permission.CLIENT_REQUEST_READ)
    source = db.get(ClientRequest, source_id)
    if source is None or source.project_id != project.id:
        raise AppError(ErrorCode.SOURCE_NOT_FOUND, "Source not found.", 404)
    if not source.file_storage_path:
        raise AppError(ErrorCode.SOURCE_NOT_FOUND, "No file stored for this source.", 404)

    try:
        data = get_storage().read(source.file_storage_path)
    except FileNotFoundError as exc:
        raise AppError(ErrorCode.SOURCE_NOT_FOUND, "Stored file not found.", 404) from exc
    filename = quote(source.file_name or "download")
    return Response(
        content=data,
        media_type=source.file_content_type or "application/octet-stream",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
    )


@router.delete(
    "/projects/{project_id}/sources/{source_id}/file",
    status_code=204,
    summary="Delete an uploaded source file (source record preserved)",
)
def delete_source_file(
    project_id: uuid.UUID,
    source_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
):
    project = require_project_permission(db, project_id, user, Permission.CLIENT_REQUEST_CREATE)
    source = db.get(ClientRequest, source_id)
    if source is None or source.project_id != project.id:
        raise AppError(ErrorCode.SOURCE_NOT_FOUND, "Source not found.", 404)
    if source.file_storage_path:
        storage = get_storage()
        if storage.exists(source.file_storage_path):
            storage.delete(source.file_storage_path)
            record_event(
                db,
                workspace_id=project.workspace_id,
                project_id=project.id,
                action="file_deleted",
                entity_type="source",
                entity_id=source.id,
                actor_user_id=user.id,
                new_value={"file_name": source.file_name},
            )
            db.flush()
    return None


from pydantic import BaseModel as _BaseModel


class _PiiDetectRequest(_BaseModel):
    text: str


@router.post("/projects/{project_id}/pii/detect", summary="Detect PII in text before AI processing")
def detect_pii(project_id: uuid.UUID, payload: _PiiDetectRequest, db: DbSession, user: CurrentUser):
    require_project_permission(db, project_id, user, Permission.PROJECT_READ)
    from app.core.redaction import _EMAIL, _PHONE

    items = []
    for m in _EMAIL.finditer(payload.text):
        items.append({"type": "email", "value": m.group(0), "start": m.start(), "end": m.end()})
    for m in _PHONE.finditer(payload.text):
        items.append({"type": "phone", "value": m.group(0), "start": m.start(), "end": m.end()})
    return {"items": items, "count": len(items)}
