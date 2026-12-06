"""Authentication request/response contracts."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class RegisterRequest(BaseModel):
    """Account creation payload."""

    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=8, max_length=200)
    display_name: str = Field(min_length=1, max_length=120)


class LoginRequest(BaseModel):
    """Login payload."""

    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=200)


class WorkspaceSummary(BaseModel):
    """A workspace the user can act in."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    role: str


class UserResponse(BaseModel):
    """Public user fields."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    display_name: str
    created_at: datetime


class AuthResponse(BaseModel):
    """Session bootstrap response: user, workspace and CSRF token."""

    user: UserResponse
    workspace: WorkspaceSummary
    csrf_token: str


class CsrfResponse(BaseModel):
    """A freshly minted CSRF token."""

    csrf_token: str


class ForgotPasswordRequest(BaseModel):
    """Start a password reset for an email address."""

    email: str = Field(min_length=3, max_length=320)


class ForgotPasswordResponse(BaseModel):
    """Result of a reset request.

    ``reset_token`` is only populated in development and test builds, where no
    email delivery is configured; the browser can then continue directly.
    """

    reset_token: str | None = None
    expires_in_minutes: int


class ResetPasswordRequest(BaseModel):
    """Choose a new password with a reset token."""

    token: str = Field(min_length=16, max_length=200)
    password: str = Field(min_length=8, max_length=200)
