"""Password hashing and opaque session tokens.

Passwords use Argon2id. Session tokens are random 256-bit values; only their
SHA-256 digest is persisted, so a database read cannot produce a usable token.
"""

from __future__ import annotations

import hashlib
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    """Return an Argon2id encoded hash for ``password``."""
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    """Return True when ``password`` matches the stored Argon2id hash."""
    if not password_hash:
        return False
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    """Return True when the stored hash uses outdated parameters."""
    try:
        return _hasher.check_needs_rehash(password_hash)
    except (InvalidHashError, ValueError):
        return True


def generate_session_token() -> tuple[str, str]:
    """Return ``(raw_token, sha256_hex)`` for a new session."""
    raw = secrets.token_urlsafe(32)
    return raw, hash_session_token(raw)


def hash_session_token(raw_token: str) -> str:
    """Return the SHA-256 hex digest stored for a session token."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
