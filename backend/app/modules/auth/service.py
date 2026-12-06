"""Registration, login and session lifecycle (Spec §24.2-24.4)."""

from __future__ import annotations

import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.core.security import (
    generate_session_token,
    hash_password,
    hash_session_token,
    needs_rehash,
    verify_password,
)
from app.models.auth_session import AuthSession
from app.models.enums import MembershipRole
from app.models.membership import WorkspaceMember
from app.models.password_reset import PasswordResetToken
from app.models.user import User
from app.models.workspace import Workspace
from app.modules.audit.service import record_event

MIN_PASSWORD_LENGTH = 8
RESET_TOKEN_TTL_MINUTES = 60
_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_email(email: str) -> str:
    """Lower-case and trim an email address."""
    return email.strip().lower()


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "workspace"


def register_user(
    db: Session, *, email: str, password: str, display_name: str
) -> tuple[User, Workspace]:
    """Create a user, their first workspace and owner membership atomically."""
    normalized = normalize_email(email)
    if not _EMAIL_PATTERN.match(normalized):
        raise AppError(ErrorCode.INVALID_INPUT, "Enter a valid email address.", 422)
    if len(password) < MIN_PASSWORD_LENGTH:
        raise AppError(
            ErrorCode.INVALID_INPUT,
            f"Password must be at least {MIN_PASSWORD_LENGTH} characters.",
            422,
        )
    display = display_name.strip() or normalized.split("@")[0]
    if not display:
        raise AppError(ErrorCode.INVALID_INPUT, "Display name is required.", 422)

    existing = db.scalar(select(User).where(User.email == normalized))
    if existing is not None:
        raise AppError(
            ErrorCode.EMAIL_TAKEN, "An account with this email already exists.", 409
        )

    user = User(
        email=normalized, display_name=display, password_hash=hash_password(password)
    )
    db.add(user)
    db.flush()

    workspace = Workspace(
        name=f"{display}'s workspace",
        slug=f"{_slugify(display)}-{uuid.uuid4().hex[:8]}",
        created_by_id=user.id,
    )
    db.add(workspace)
    db.flush()

    db.add(
        WorkspaceMember(
            workspace_id=workspace.id, user_id=user.id, role=MembershipRole.OWNER.value
        )
    )
    record_event(
        db,
        workspace_id=workspace.id,
        action="created",
        entity_type="workspace",
        entity_id=workspace.id,
        actor_user_id=user.id,
    )
    db.flush()
    return user, workspace


def authenticate(db: Session, *, email: str, password: str) -> User:
    """Verify credentials and return the user, or raise a safe error."""
    user = db.scalar(select(User).where(User.email == normalize_email(email)))
    if user is None or not verify_password(password, user.password_hash):
        # Identical error for unknown email and wrong password.
        raise AppError(
            ErrorCode.INVALID_CREDENTIALS, "Invalid email or password.", 401
        )
    if not user.is_active:
        raise AppError(ErrorCode.INVALID_CREDENTIALS, "This account is inactive.", 403)
    if user.password_hash and needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    user.last_login_at = datetime.now(timezone.utc)
    db.flush()
    return user


def create_session(
    db: Session, *, user: User, settings: Settings
) -> tuple[str, AuthSession]:
    """Issue a new opaque session token for ``user``."""
    raw_token, token_hash = generate_session_token()
    session = AuthSession(
        user_id=user.id,
        token_hash=token_hash,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=settings.session_ttl_hours),
    )
    db.add(session)
    db.flush()
    return raw_token, session


def resolve_session(db: Session, raw_token: str | None) -> tuple[AuthSession, User] | None:
    """Return the live session and user for ``raw_token``, if any."""
    if not raw_token:
        return None
    session = db.scalar(
        select(AuthSession).where(AuthSession.token_hash == hash_session_token(raw_token))
    )
    if session is None or session.revoked_at is not None:
        return None
    expires_at = session.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at <= datetime.now(timezone.utc):
        return None
    user = db.get(User, session.user_id)
    if user is None or not user.is_active:
        return None
    return session, user


def revoke_session(db: Session, session: AuthSession) -> None:
    """Revoke one session (logout)."""
    session.revoked_at = datetime.now(timezone.utc)
    db.flush()


def create_password_reset_token(db: Session, *, user: User) -> str:
    """Invalidate outstanding tokens and issue one fresh reset token."""
    now = datetime.now(timezone.utc)
    db.execute(
        update(PasswordResetToken)
        .where(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.used_at.is_(None),
        )
        .values(used_at=now)
    )
    raw_token = secrets.token_urlsafe(32)
    db.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=hash_session_token(raw_token),
            expires_at=now + timedelta(minutes=RESET_TOKEN_TTL_MINUTES),
        )
    )
    db.flush()
    return raw_token


def request_password_reset(db: Session, *, email: str) -> tuple[User, str] | None:
    """Issue a reset token for ``email``.

    Returns ``None`` for an unknown or inactive account so the caller can
    answer identically and avoid confirming which addresses are registered.
    """
    user = db.scalar(select(User).where(User.email == normalize_email(email)))
    if user is None or not user.is_active:
        return None
    return user, create_password_reset_token(db, user=user)


def reset_password(db: Session, *, token: str, password: str) -> User:
    """Consume a reset token and set a new password, revoking old sessions."""
    if len(password) < MIN_PASSWORD_LENGTH:
        raise AppError(
            ErrorCode.INVALID_INPUT,
            f"Password must be at least {MIN_PASSWORD_LENGTH} characters.",
            422,
        )
    now = datetime.now(timezone.utc)
    record = db.scalar(
        select(PasswordResetToken).where(
            PasswordResetToken.token_hash == hash_session_token(token)
        )
    )
    if record is not None:
        expires_at = record.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if record.used_at is not None or expires_at <= now:
            record = None
    user = db.get(User, record.user_id) if record is not None else None
    if record is None or user is None or not user.is_active:
        raise AppError(
            ErrorCode.PASSWORD_RESET_INVALID,
            "This reset link is invalid or has expired. Request a new one.",
            400,
        )

    user.password_hash = hash_password(password)
    record.used_at = now
    db.execute(
        update(AuthSession)
        .where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    workspace = primary_workspace(db, user.id)
    if workspace is not None:
        record_event(
            db,
            workspace_id=workspace.id,
            action="password_reset",
            entity_type="user",
            entity_id=user.id,
            actor_user_id=user.id,
        )
    db.flush()
    return user


def primary_workspace(db: Session, user_id: uuid.UUID) -> Workspace | None:
    """Return the oldest workspace the user belongs to."""
    return db.scalar(
        select(Workspace)
        .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
        .where(WorkspaceMember.user_id == user_id)
        .order_by(Workspace.created_at, Workspace.id)
    )
