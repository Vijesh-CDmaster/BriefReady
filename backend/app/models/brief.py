"""Briefs, clarification questions, versions and approval decisions."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy import JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin
from app.models.enums import sql_in_clause


class Brief(Base, TimestampMixin):
    __tablename__ = "briefs"
    __table_args__ = (
        Index("ix_briefs_project_id", "project_id"),
        Index("ix_briefs_parent_brief_id", "parent_brief_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="RESTRICT"), nullable=False)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    analysis_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("analysis_runs.id", ondelete="SET NULL"), nullable=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False, default="Project brief")
    overview: Mapped[str | None] = mapped_column(Text, nullable=True)
    business_objective: Mapped[str | None] = mapped_column(Text, nullable=True)
    target_users: Mapped[str | None] = mapped_column(Text, nullable=True)
    confirmed_deliverables: Mapped[list | None] = mapped_column(JSON, nullable=True)
    functional_requirements: Mapped[list | None] = mapped_column(JSON, nullable=True)
    non_functional_requirements: Mapped[list | None] = mapped_column(JSON, nullable=True)
    technical_requirements: Mapped[list | None] = mapped_column(JSON, nullable=True)
    design_requirements: Mapped[list | None] = mapped_column(JSON, nullable=True)
    content_requirements: Mapped[list | None] = mapped_column(JSON, nullable=True)
    integrations: Mapped[list | None] = mapped_column(JSON, nullable=True)
    client_responsibilities: Mapped[list | None] = mapped_column(JSON, nullable=True)
    developer_responsibilities: Mapped[list | None] = mapped_column(JSON, nullable=True)
    deadlines: Mapped[list | None] = mapped_column(JSON, nullable=True)
    budget: Mapped[list | None] = mapped_column(JSON, nullable=True)
    constraints: Mapped[list | None] = mapped_column(JSON, nullable=True)
    exclusions: Mapped[list | None] = mapped_column(JSON, nullable=True)
    unclear: Mapped[list | None] = mapped_column(JSON, nullable=True)
    missing: Mapped[list | None] = mapped_column(JSON, nullable=True)
    conflicts: Mapped[list | None] = mapped_column(JSON, nullable=True)
    acceptance_criteria: Mapped[list | None] = mapped_column(JSON, nullable=True)
    definition_of_done: Mapped[list | None] = mapped_column(JSON, nullable=True)
    pending_approvals: Mapped[list | None] = mapped_column(JSON, nullable=True)
    deliverables_checklist: Mapped[list | None] = mapped_column(JSON, nullable=True)
    #: C6 intelligent-brief composition: the 13 evidence-backed sections.
    sections: Mapped[list | None] = mapped_column(JSON, nullable=True)
    #: C6 quality report (coverage, warnings, acknowledgements).
    validation: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    #: C6 completeness score (0-100) derived from the quality report.
    completeness_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    #: How the brief was generated (engine, embedding availability, counts).
    generation_meta: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    readiness_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    readiness_breakdown: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft", server_default="draft")
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    parent_brief_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("briefs.id", ondelete="SET NULL"), nullable=True)


#: C7 clarification lifecycle. ``open`` is the legacy pre-C7 state and behaves
#: like ``draft``; a question never confirms anything by itself.
CLARIFICATION_STATUSES: tuple[str, ...] = (
    "draft",
    "open",
    "pending_client",
    "answered",
    "under_review",
    "accepted",
    "rejected",
    "further_clarification",
    "closed",
)

#: Allowed transitions (C7 workflow).
CLARIFICATION_TRANSITIONS: dict[str, set[str]] = {
    "draft": {"pending_client", "closed"},
    "open": {"pending_client", "closed"},
    "pending_client": {"answered", "closed"},
    "answered": {"under_review", "accepted", "rejected", "further_clarification", "closed"},
    "under_review": {"accepted", "rejected", "further_clarification", "closed"},
    "further_clarification": {"pending_client", "answered", "closed"},
    "accepted": {"closed"},
    "rejected": {"closed"},
    "closed": set(),
}


class ClarificationQuestion(Base, TimestampMixin):
    __tablename__ = "clarification_questions"
    __table_args__ = (
        Index("ix_clarification_questions_project_id", "project_id"),
        Index("ix_clarification_questions_project_status", "project_id", "status"),
        Index("ix_clarification_questions_requirement_id", "requirement_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="RESTRICT"), nullable=False)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    analysis_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("analysis_runs.id", ondelete="SET NULL"), nullable=True)
    finding_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("scope_findings.id", ondelete="SET NULL"), nullable=True)
    requirement_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("requirements.id", ondelete="SET NULL"), nullable=True)
    reply_source_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("client_requests.id", ondelete="SET NULL"), nullable=True)
    replied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    replied_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[str] = mapped_column(String(10), nullable=False, default="medium")
    answer_options: Mapped[list | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="draft", server_default="draft")
    # -- C7 client review workflow -----------------------------------------
    #: Why the question is necessary (what decision it unblocks).
    why_clarification: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: What happens to the project if the question is never answered.
    impact_if_unanswered: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: Suggested answer format, e.g. "one of: iOS, Android, both".
    suggested_format: Mapped[str | None] = mapped_column(String(200), nullable=True)
    #: The preserved source the question was derived from, when there is one.
    source_request_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("client_requests.id", ondelete="SET NULL"), nullable=True
    )
    #: Stable generation key so re-running detection does not duplicate a question.
    source_key: Mapped[str | None] = mapped_column(String(160), nullable=True)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    submitted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    submitted_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    #: answered | unknown — how the client responded (never a verification).
    response_state: Mapped[str | None] = mapped_column(String(20), nullable=True)
    decided_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    decided_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    decision_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: C7 impact analysis of the accepted response (affected requirements,
    #: dependencies, findings, brief sections and proposed, unapplied changes).
    impact: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class ClarificationResponse(Base):
    """One client response to a clarification question.

    The text itself lives in an immutable ``ClientRequest`` source; this row
    records which question it answers, by whom and in which state, so every
    round of clarification stays traceable.
    """

    __tablename__ = "clarification_responses"
    __table_args__ = (
        Index("ix_clarification_responses_question_id", "question_id"),
        UniqueConstraint(
            "source_request_id", name="uq_clarification_responses_source"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT"), nullable=False
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    question_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("clarification_questions.id", ondelete="CASCADE"), nullable=False
    )
    source_request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("client_requests.id", ondelete="RESTRICT"), nullable=False
    )
    answered_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    response_state: Mapped[str] = mapped_column(
        String(20), nullable=False, default="answered", server_default="answered"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class BriefVersion(Base):
    __tablename__ = "brief_versions"
    __table_args__ = (
        Index("ix_brief_versions_brief_id", "brief_id"),
        Index("ix_brief_versions_parent_version_id", "parent_version_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    brief_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("briefs.id", ondelete="CASCADE"), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft", server_default="draft")
    label: Mapped[str | None] = mapped_column(Text, nullable=True)
    parent_version_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("brief_versions.id", ondelete="SET NULL"), nullable=True)
    snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class BriefDecision(Base):
    __tablename__ = "brief_decisions"
    __table_args__ = (
        Index("ix_brief_decisions_brief_id", "brief_id"),
        Index("ix_brief_decisions_version_id", "version_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    brief_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("briefs.id", ondelete="CASCADE"), nullable=False)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    version_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("brief_versions.id", ondelete="SET NULL"), nullable=True)
    version_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    from_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    to_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    action: Mapped[str] = mapped_column(String(40), nullable=False)
    entity_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    entity_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
