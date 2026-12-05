"""Closed vocabularies shared by ORM models, constraints and services."""

from collections.abc import Iterable
from enum import StrEnum


class ProjectStatus(StrEnum):
    """Lifecycle states allowed for a project."""

    DRAFT = "draft"
    ACTIVE = "active"
    ON_HOLD = "on_hold"
    COMPLETED = "completed"
    ARCHIVED = "archived"


class MembershipRole(StrEnum):
    """Roles allowed for a workspace member, from most to least privileged."""

    OWNER = "owner"
    ADMIN = "admin"
    MEMBER = "member"
    VIEWER = "viewer"


def sql_in_clause(column: str, values: Iterable[str]) -> str:
    """Render a portable ``column IN ('a', 'b')`` CHECK expression."""
    rendered = ", ".join(f"'{value}'" for value in values)
    return f"{column} IN ({rendered})"
