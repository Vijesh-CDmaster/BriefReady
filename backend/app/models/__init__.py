"""Import all ORM models so ``Base.metadata`` is complete for Alembic."""

from app.models.analysis import (
    AnalysisRun,
    COMMITTING_STATUSES,
    Requirement,
    RequirementDecision,
    RequirementEvidence,
    RequirementSource,
    UnverifiedRequirementError,
)
from app.models.audit_event import AuditEvent, AuditEventImmutableError
from app.models.dependency import RequirementDependency
from app.models.dependency import RequirementDependency
from app.models.auth_session import AuthSession
from app.models.brief import (
    Brief,
    BriefDecision,
    BriefVersion,
    ClarificationQuestion,
)
from app.models.client_request import (
    ClientRequest,
    EvidenceImmutableError,
    IMMUTABLE_EVIDENCE_FIELDS,
    IMMUTABLE_TENANT_FIELDS,
)
from app.models.enums import (
    AnalysisEngine,
    AnalysisStatus,
    EvidenceMatch,
    EvidenceStatus,
    MembershipRole,
    ModeSource,
    ProjectMode,
    ProjectStatus,
    ProjectType,
    RequirementCategory,
    RequirementProvenance,
    RequirementStatus,
    SourceType,
    mode_for_type,
)
from app.models.membership import WorkspaceMember
from app.models.password_reset import PasswordResetToken
from app.models.project import Project
from app.models.scope import ScopeFinding
from app.models.user import User
from app.models.workspace import Workspace

__all__ = [
    "AnalysisEngine",
    "AnalysisRun",
    "AnalysisStatus",
    "AuditEvent",
    "AuditEventImmutableError",
    "AuthSession",
    "Brief",
    "BriefDecision",
    "BriefVersion",
    "ClarificationQuestion",
    "ClientRequest",
    "RequirementDependency",
    "RequirementDependency",
    "COMMITTING_STATUSES",
    "EvidenceImmutableError",
    "EvidenceMatch",
    "EvidenceStatus",
    "IMMUTABLE_EVIDENCE_FIELDS",
    "IMMUTABLE_TENANT_FIELDS",
    "MembershipRole",
    "ModeSource",
    "PasswordResetToken",
    "Project",
    "ProjectMode",
    "ScopeFinding",
    "ProjectStatus",
    "ProjectType",
    "Requirement",
    "RequirementDecision",
    "RequirementCategory",
    "RequirementEvidence",
    "RequirementProvenance",
    "RequirementSource",
    "RequirementStatus",
    "SourceType",
    "UnverifiedRequirementError",
    "User",
    "Workspace",
    "WorkspaceMember",
    "mode_for_type",
]
