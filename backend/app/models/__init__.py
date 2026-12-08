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
from app.models.change import ChangeImpact, ChangeRecord
from app.models.dependency import RequirementDependency
from app.models.dependency import RequirementDependency
from app.models.auth_session import AuthSession
from app.models.brief import (
    Brief,
    BriefDecision,
    BriefVersion,
    ClarificationQuestion,
    ClarificationResponse,
)
from app.models.client_request import (
    ClientRequest,
    EvidenceImmutableError,
    IMMUTABLE_EVIDENCE_FIELDS,
    IMMUTABLE_TENANT_FIELDS,
)
from app.models.client_invitation import ClientInvitation
from app.models.readiness_history import ReadinessHistory
from app.models.scope_change import ScopeChange
from app.models.advanced import (
    AcceptanceCriterion,
    Comment,
    Milestone,
    MilestoneRequirement,
    ProjectTemplate,
    Proposal,
    RequirementLibraryItem,
    Risk,
    RiskRequirement,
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
from app.models.monitoring import MonitoringAlert, ProjectHealthSnapshot
from app.models.password_reset import PasswordResetToken
from app.models.project import Project
from app.models.risk import RISK_STATUSES, RISK_TRANSITIONS, RiskRecord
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
    "ChangeImpact",
    "ChangeRecord",
    "ClarificationQuestion",
    "ClarificationResponse",
    "ClientRequest",
    "ClientInvitation",
    "RequirementDependency",
    "RequirementDependency",
    "COMMITTING_STATUSES",
    "EvidenceImmutableError",
    "EvidenceMatch",
    "EvidenceStatus",
    "IMMUTABLE_EVIDENCE_FIELDS",
    "IMMUTABLE_TENANT_FIELDS",
    "MembershipRole",
    "MonitoringAlert",
    "ModeSource",
    "PasswordResetToken",
    "Project",
    "ProjectMode",
    "ScopeFinding",
    "ProjectHealthSnapshot",
    "ProjectStatus",
    "ProjectType",
    "Requirement",
    "RequirementDecision",
    "RequirementCategory",
    "RequirementEvidence",
    "RequirementProvenance",
    "RequirementSource",
    "RequirementStatus",
    "RISK_STATUSES",
    "RISK_TRANSITIONS",
    "RiskRecord",
    "SourceType",
    "UnverifiedRequirementError",
    "User",
    "Workspace",
    "WorkspaceMember",
    "mode_for_type",
]
