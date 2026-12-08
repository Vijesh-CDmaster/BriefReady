"""Stable error contract (Product Spec §30).

Handlers return ``{"detail": <safe message>, "code": <stable code>}`` and never
expose stack traces, prompts, provider secrets or raw client text.
"""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)


class ErrorCode:
    """Stable machine-readable error codes."""

    AUTH_REQUIRED = "AUTH_REQUIRED"
    INVALID_CREDENTIALS = "INVALID_CREDENTIALS"
    EMAIL_TAKEN = "EMAIL_TAKEN"
    PASSWORD_RESET_INVALID = "PASSWORD_RESET_INVALID"
    PASSWORD_RESET_UNAVAILABLE = "PASSWORD_RESET_UNAVAILABLE"
    ACCESS_DENIED = "ACCESS_DENIED"
    PROJECT_NOT_FOUND = "PROJECT_NOT_FOUND"
    SOURCE_NOT_FOUND = "SOURCE_NOT_FOUND"
    WORKSPACE_NOT_FOUND = "WORKSPACE_NOT_FOUND"
    SOURCE_EMPTY = "SOURCE_EMPTY"
    SOURCE_TOO_LARGE = "SOURCE_TOO_LARGE"
    ANALYSIS_NOT_FOUND = "ANALYSIS_NOT_FOUND"
    REQUIREMENT_NOT_FOUND = "REQUIREMENT_NOT_FOUND"
    UNVERIFIED_REQUIREMENT = "UNVERIFIED_REQUIREMENT"
    INVALID_INPUT = "INVALID_INPUT"
    CSRF_FAILED = "CSRF_FAILED"
    AI_UNAVAILABLE = "AI_UNAVAILABLE"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class AppError(Exception):
    """An application error with a stable code and safe message."""

    def __init__(self, code: str, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def _payload(code: str, message: str) -> dict[str, str]:
    return {"detail": message, "code": code}


def _error_headers(request: Request, extra: dict[str, str] | None = None) -> dict[str, str]:
    headers = dict(extra or {})
    if request.url.path.startswith("/api/v1/client-portal/"):
        headers.update(
            {
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "X-Robots-Tag": "noindex, nofollow",
            }
        )
    return headers


def register_error_handlers(app: FastAPI) -> None:
    """Install the project-wide error handlers."""

    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=_payload(exc.code, exc.message),
            headers=_error_headers(request),
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = ErrorCode.AUTH_REQUIRED if exc.status_code == 401 else ErrorCode.INVALID_INPUT
        if exc.status_code == 403:
            code = ErrorCode.ACCESS_DENIED
        detail = exc.detail if isinstance(exc.detail, str) else "Request failed."
        return JSONResponse(
            status_code=exc.status_code,
            content=_payload(code, detail),
            headers=_error_headers(request, exc.headers),
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        # Only field locations and messages - never the submitted values.
        fields = sorted(
            {
                ".".join(str(part) for part in error["loc"][1:]) or "body"
                for error in exc.errors()
            }
        )
        message = "Invalid input for: " + ", ".join(fields) if fields else "Invalid input."
        return JSONResponse(
            status_code=422,
            content={**_payload(ErrorCode.INVALID_INPUT, message), "fields": fields},
            headers=_error_headers(request),
        )

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error: %s", type(exc).__name__)
        return JSONResponse(
            status_code=500,
            content=_payload(ErrorCode.INTERNAL_ERROR, "An unexpected error occurred."),
            headers=_error_headers(request),
        )
