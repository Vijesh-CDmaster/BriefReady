"""CSRF protection for cookie-authenticated, state-changing requests.

Uses a signed double-submit token. The token is an HMAC over a random nonce
plus the current session cookie value, so a token minted for one session cannot
be replayed against another. Authentication arrives in Milestone 2; the
middleware only enforces CSRF when a session cookie is actually present, which
keeps unauthenticated routes and the health check unaffected.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import JSONResponse, Response

from app.core.config import Settings, get_settings

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})
CSRF_HEADER_NAME = "X-CSRF-Token"
CSRF_COOKIE_NAME = "briefready_csrf"
SESSION_COOKIE_NAME = "briefready_session"


class CSRFError(Exception):
    """Raised when a state-changing request fails CSRF validation."""

    def __init__(self, detail: str, status_code: int = 403) -> None:
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code


def _secret(settings: Settings) -> str:
    secret = settings.security_secret_key
    if secret is None or not secret.get_secret_value():
        raise CSRFError("CSRF secret is not configured.", status_code=500)
    return secret.get_secret_value()


def _signature(nonce: str, bound_value: str, secret: str) -> str:
    message = f"{nonce}:{bound_value}".encode()
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def issue_csrf_token(settings: Settings, session_token: str = "") -> str:
    """Mint a CSRF token bound to the supplied session cookie value."""
    nonce = secrets.token_urlsafe(32)
    return f"{nonce}.{_signature(nonce, session_token, _secret(settings))}"


def verify_csrf_token(
    token: str | None, settings: Settings, session_token: str = ""
) -> bool:
    """Return True when the token's signature is valid for this session."""
    if not token or "." not in token:
        return False
    nonce, _, signature = token.partition(".")
    if not nonce or not signature:
        return False
    expected = _signature(nonce, session_token, _secret(settings))
    return hmac.compare_digest(expected, signature)


def validate_csrf_request(request: Request, settings: Settings | None = None) -> None:
    """Reject unsafe cookie-authenticated requests without a valid token."""
    if request.method in SAFE_METHODS:
        return

    resolved = settings or get_settings()
    origin = request.headers.get("origin")
    if origin and origin not in resolved.cors_origin_list:
        raise CSRFError("Cross-origin unsafe request rejected.")

    session_token = request.cookies.get(SESSION_COOKIE_NAME)
    if not session_token:
        # Not cookie-authenticated: CSRF does not apply.
        return

    header_token = request.headers.get(CSRF_HEADER_NAME)
    cookie_token = request.cookies.get(CSRF_COOKIE_NAME)
    if not header_token or not cookie_token:
        raise CSRFError("Missing CSRF token.")
    if not hmac.compare_digest(header_token, cookie_token):
        raise CSRFError("CSRF token mismatch.")
    if not verify_csrf_token(header_token, resolved, session_token):
        raise CSRFError("Invalid CSRF token.")


class CSRFMiddleware(BaseHTTPMiddleware):
    """Enforce :func:`validate_csrf_request` on every routed request."""

    def __init__(self, app, settings: Settings | None = None) -> None:  # noqa: ANN001
        super().__init__(app)
        self.settings = settings

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        try:
            validate_csrf_request(request, self.settings)
        except CSRFError as exc:
            return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
        return await call_next(request)
