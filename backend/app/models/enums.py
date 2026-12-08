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
    AI = "ai"
    ML = "ml"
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
    AI = "ai"
    ML = "ml"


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
    ProjectType.AI: ProjectMode.AI,
    ProjectType.ML: ProjectMode.ML,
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


class RequirementStatus(StrEnum):
    """Evidence-backed requirement states (Product Spec §24.9)."""

    CONFIRMED = "confirmed"
    UNCLEAR = "unclear"
    MISSING = "missing"
    SUGGESTED = "suggested"
    ASSUMPTION = "assumption"
    CONFLICTING = "conflicting"
    APPROVED = "approved"
    REJECTED = "rejected"
    TO_BE_CONFIRMED = "to_be_confirmed"


class RequirementCategory(StrEnum):
    """What kind of commitment a requirement describes (Spec §24.9)."""

    OBJECTIVE = "objective"
    DELIVERABLE = "deliverable"
    FEATURE = "feature"
    FUNCTIONAL = "functional"
    NON_FUNCTIONAL = "non_functional"
    TECH_CONSTRAINT = "tech_constraint"
    INTEGRATION = "integration"
    ROLE = "role"
    WORKFLOW = "workflow"
    DEADLINE = "deadline"
    BUDGET = "budget"
    RESPONSIBILITY = "responsibility"
    CONTENT_ASSET = "content_asset"
    ACCEPTANCE_CRITERIA = "acceptance_criteria"
    EXCLUSION = "exclusion"
    DESIGN_PREFERENCE = "design_preference"
    OUTPUT_FORMAT = "output_format"


class RequirementProvenance(StrEnum):
    """Who proposed a requirement: the model, the rules or a human."""

    AI = "ai"
    RULE = "rule"
    HUMAN = "human"


class EvidenceStatus(StrEnum):
    """Result of deterministic quote verification (Spec Module 7)."""

    VERIFIED = "verified"
    INTERPRETIVE = "interpretive"
    UNVERIFIED = "unverified"
    REJECTED = "rejected"


class EvidenceMatch(StrEnum):
    """How the quotation was located inside the source text."""

    EXACT = "exact"
    NORMALIZED = "normalized"
    NONE = "none"


class AnalysisEngine(StrEnum):
    """Who produced an analysis run's candidates."""

    AI = "ai"
    RULE = "rule"
    HYBRID = "hybrid"


class AnalysisStatus(StrEnum):
    """Lifecycle of one analysis run."""

    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


def sql_in_clause(column: str, values: Iterable[str]) -> str:
    """Render a portable ``column IN ('a', 'b')`` CHECK expression."""
    rendered = ", ".join(f"'{value}'" for value in values)
    return f"{column} IN ({rendered})"
