"""Bounded, offset-based pagination helper for list endpoints."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Generic, TypeVar

from sqlalchemy import Select
from sqlalchemy.orm import Session

DEFAULT_LIMIT = 50
MAX_LIMIT = 100

T = TypeVar("T")


@dataclass(frozen=True)
class Page(Generic[T]):
    """One page of results plus a cheap has-more signal."""

    items: list[T]
    limit: int
    offset: int
    has_more: bool


def clamp_pagination(limit: int = DEFAULT_LIMIT, offset: int = 0) -> tuple[int, int]:
    """Bound user-supplied pagination values."""
    return max(1, min(limit, MAX_LIMIT)), max(0, offset)


def paginate(
    db: Session,
    statement: Select[Any],
    *,
    limit: int = DEFAULT_LIMIT,
    offset: int = 0,
) -> Page[Any]:
    """Execute ``statement`` for one page, fetching one extra row for has_more."""
    safe_limit, safe_offset = clamp_pagination(limit, offset)
    rows = (
        db.execute(statement.limit(safe_limit + 1).offset(safe_offset))
        .unique()
        .scalars()
        .all()
    )
    return Page(
        items=list(rows[:safe_limit]),
        limit=safe_limit,
        offset=safe_offset,
        has_more=len(rows) > safe_limit,
    )
