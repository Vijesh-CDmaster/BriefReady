"""Closed vocabularies shared by ORM models, constraints and services."""

from collections.abc import Iterable
from enum import StrEnum


class ProjectStatus(StrEnum):
    """Lifecycle states for a project (Product Spec §24.5)."""

    DRAFT = "draft"
    ANALYZING = "analyzing"
    IN_REVIEW = "in_review"
    AWAITING_CLIENT = "awaiting_client"
    APPROVED = "approved"
    ARCHIVED = "archived"


class ProjectMode(StrEnum):
    """Mode family that drives mode-specific analysis (Spec §6, §24.5)."""

    GENERAL = "general"
    SOFTWARE = "software"
    BOOK = "book"
    BRAND = "brand"
    AI_ML = "ai_ml"
    OTHER = "other"


class ProjectType(StrEnum):
    """User-facing project type (Spec §4.2)."""

    GENERAL = "general"
    WEBSITE = "website"
    MOBILE_APP = "mobile_app"
    SAAS = "saas"
    ECOMMERCE = "ecommerce"
    API = "api"
    AUTOMATION = "automation"
    BOOK = "book"
    BRAND = "brand"
    AI_ML = "ai_ml"


class ModeSource(StrEnum):
    """Whether the project type came from detection or the user."""

    AUTO_DETECTED = "auto_detected"
    USER_SELECTED = "user_selected"


class SourceType(StrEnum):
    """Origin of an evidence source (Spec §24.6)."""

    ORIGINAL_REQUEST = "original_request"
    CLIENT_REPLY = "client_reply"
    UPLOADED_DOCUMENT = "uploaded_document"
    MANUAL_NOTE = "manual_note"


#: Project type → mode family. The mode selects mode-specific decision schemas.
MODE_BY_TYPE: dict[ProjectType, ProjectMode] = {
    ProjectType.GENERAL: ProjectMode.GENERAL,
    ProjectType.WEBSITE: ProjectMode.SOFTWARE,
    ProjectType.MOBILE_APP: ProjectMode.SOFTWARE,
    ProjectType.SAAS: ProjectMode.SOFTWARE,
    ProjectType.ECOMMERCE: ProjectMode.SOFTWARE,
    ProjectType.API: ProjectMode.SOFTWARE,
    ProjectType.AUTOMATION: ProjectMode.SOFTWARE,
    ProjectType.BOOK: ProjectMode.BOOK,
    ProjectType.BRAND: ProjectMode.BRAND,
    ProjectType.AI_ML: ProjectMode.AI_ML,
}


def mode_for_type(project_type: ProjectType | str) -> ProjectMode:
    """Return the mode family for a project type."""
    return MODE_BY_TYPE[ProjectType(project_type)]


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
