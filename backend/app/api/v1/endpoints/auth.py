"""Authentication endpoints, session cookie handling and CSRF bootstrap."""

from __future__ import annotations

from fastapi import APIRouter, Response

from app.api.v1.deps import AppSettings, CurrentUser, DbSession
from app.core.config import Settings
from app.core.csrf import (
    CSRF_COOKIE_NAME,
    SESSION_COOKIE_NAME,
    issue_csrf_token,
)
from app.core.errors import AppError, ErrorCode
from app.modules.auth.service import (
    authenticate,
    create_session,
    primary_workspace,
    register_user,
    resolve_session,
    revoke_session,
)
from app.schemas.auth import (
    AuthResponse,
    CsrfResponse,
    LoginRequest,
    RegisterRequest,
    UserResponse,
    WorkspaceSummary,
)
from fastapi import Request

router = APIRouter(tags=["auth"])

CSRF_COOKIE_MAX_AGE = 60 * 60 * 12


def _cookie_secure(settings: Settings) -> bool:
    return settings.app_env == "production"


def _set_session_cookie(response: Response, settings: Settings, token: str, max_age: int) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=max_age,
        httponly=True,
        secure=_cookie_secure(settings),
        samesite="lax",
        path="/",
    )


def _set_csrf_cookie(response: Response, settings: Settings, token: str) -> None:
    # Readable by the browser so it can be echoed in the X-CSRF-Token header.
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=token,
        max_age=CSRF_COOKIE_MAX_AGE,
        httponly=False,
        secure=_cookie_secure(settings),
        samesite="lax",
        path="/",
    )


def _auth_payload(db, user, settings: Settings) -> tuple[AuthResponse, str]:
    workspace = primary_workspace(db, user.id)
    if workspace is None:
        raise AppError(ErrorCode.INTERNAL_ERROR, "Workspace missing for account.", 500)
    membership_role = "owner"
    from app.modules.workspaces.permissions import get_membership

    membership = get_membership(db, workspace.id, user.id)
    if membership is not None:
        membership_role = membership.role
    token = issue_csrf_token(settings, session_token="")
    payload = AuthResponse(
        user=UserResponse.model_validate(user),
        workspace=WorkspaceSummary(
            id=workspace.id, name=workspace.name, slug=workspace.slug, role=membership_role
        ),
        csrf_token=token,
    )
    return payload, token


@router.get("/auth/csrf", response_model=CsrfResponse, summary="Mint a CSRF token")
def csrf_token(request: Request, response: Response, settings: AppSettings) -> CsrfResponse:
    """Return a token bound to the caller's current session cookie."""
    session_token = request.cookies.get(SESSION_COOKIE_NAME, "")
    token = issue_csrf_token(settings, session_token=session_token)
    _set_csrf_cookie(response, settings, token)
    return CsrfResponse(csrf_token=token)


@router.post(
    "/auth/register",
    response_model=AuthResponse,
    status_code=201,
    summary="Create an account, its workspace and a session",
)
def register(
    payload: RegisterRequest,
    response: Response,
    db: DbSession,
    settings: AppSettings,
) -> AuthResponse:
    """Register, auto-create one workspace, and sign the user in."""
    user, workspace = register_user(
        db,
        email=payload.email,
        password=payload.password,
        display_name=payload.display_name,
    )
    raw_token, _session = create_session(db, user=user, settings=settings)
    db.commit()

    membership_role = "owner"
    csrf = issue_csrf_token(settings, session_token=raw_token)
    _set_session_cookie(response, settings, raw_token, settings.session_ttl_hours * 3600)
    _set_csrf_cookie(response, settings, csrf)
    return AuthResponse(
        user=UserResponse.model_validate(user),
        workspace=WorkspaceSummary(
            id=workspace.id, name=workspace.name, slug=workspace.slug, role=membership_role
        ),
        csrf_token=csrf,
    )


@router.post("/auth/login", response_model=AuthResponse, summary="Sign in")
def login(
    payload: LoginRequest,
    response: Response,
    db: DbSession,
    settings: AppSettings,
) -> AuthResponse:
    """Verify credentials, rotate in a new session and return a CSRF token."""
    user = authenticate(db, email=payload.email, password=payload.password)
    raw_token, _session = create_session(db, user=user, settings=settings)
    db.commit()

    workspace = primary_workspace(db, user.id)
    if workspace is None:
        raise AppError(ErrorCode.INTERNAL_ERROR, "Workspace missing for account.", 500)
    from app.modules.workspaces.permissions import get_membership

    membership = get_membership(db, workspace.id, user.id)
    csrf = issue_csrf_token(settings, session_token=raw_token)
    _set_session_cookie(response, settings, raw_token, settings.session_ttl_hours * 3600)
    _set_csrf_cookie(response, settings, csrf)
    return AuthResponse(
        user=UserResponse.model_validate(user),
        workspace=WorkspaceSummary(
            id=workspace.id,
            name=workspace.name,
            slug=workspace.slug,
            role=membership.role if membership else "owner",
        ),
        csrf_token=csrf,
    )


@router.post("/auth/logout", status_code=204, summary="Sign out")
def logout(request: Request, response: Response, db: DbSession) -> Response:
    """Revoke the current session and clear both cookies."""
    from app.core.csrf import SESSION_COOKIE_NAME as _SESSION

    resolved = resolve_session(db, request.cookies.get(_SESSION))
    if resolved is not None:
        session, _user = resolved
        revoke_session(db, session)
    response.delete_cookie(SESSION_COOKIE_NAME, path="/")
    response.delete_cookie(CSRF_COOKIE_NAME, path="/")
    response.status_code = 204
    return response


@router.get("/auth/me", response_model=AuthResponse, summary="Current session")
def me(
    request: Request, response: Response, db: DbSession, settings: AppSettings
) -> AuthResponse:
    """Return the signed-in user, their workspace and a fresh CSRF token."""
    resolved = resolve_session(db, request.cookies.get(SESSION_COOKIE_NAME))
    if resolved is None:
        raise AppError(ErrorCode.AUTH_REQUIRED, "Sign in to continue.", 401)
    _session, user = resolved
    workspace = primary_workspace(db, user.id)
    if workspace is None:
        raise AppError(ErrorCode.INTERNAL_ERROR, "Workspace missing for account.", 500)
    from app.modules.workspaces.permissions import get_membership

    membership = get_membership(db, workspace.id, user.id)
    session_token = request.cookies.get(SESSION_COOKIE_NAME, "")
    csrf = issue_csrf_token(settings, session_token=session_token)
    _set_csrf_cookie(response, settings, csrf)
    return AuthResponse(
        user=UserResponse.model_validate(user),
        workspace=WorkspaceSummary(
            id=workspace.id,
            name=workspace.name,
            slug=workspace.slug,
            role=membership.role if membership else "owner",
        ),
        csrf_token=csrf,
    )
