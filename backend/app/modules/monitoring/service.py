"""C10 project monitoring service."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Brief,
    ChangeImpact,
    ChangeRecord,
    ClarificationQuestion,
    MonitoringAlert,
    Project,
    ProjectHealthSnapshot,
    Requirement,
    RequirementDependency,
    RequirementEvidence,
    RiskRecord,
    ScopeFinding,
    User,
)
from app.models.audit_event import AuditEvent
from app.modules.audit.service import record_event
from app.modules.risks.detection import _cycles

HEALTHY_THRESHOLD = 75
ATTENTION_THRESHOLD = 45
RECENT_DAYS = 30
CACHE_MINUTES = 5

UNRESOLVED_REQUIREMENT_STATUSES = {"unclear", "missing", "assumption", "conflicting", "to_be_confirmed"}
COMMITTED_REQUIREMENT_STATUSES = {"confirmed", "approved"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _workspace_id(db: Session, project: Project) -> Any:
    return project.workspace_id


def _latest_snapshot(db: Session, project_id) -> ProjectHealthSnapshot | None:
    return db.scalar(
        select(ProjectHealthSnapshot)
        .where(ProjectHealthSnapshot.project_id == project_id)
        .order_by(ProjectHealthSnapshot.evaluated_at.desc())
    )


def _fingerprint(db: Session, project: Project) -> tuple[str, dict[str, Any]]:
    project_id = project.id
    requirements = list(
        db.scalars(select(Requirement).where(Requirement.project_id == project_id)).all()
    )
    findings = list(
        db.scalars(select(ScopeFinding).where(ScopeFinding.project_id == project_id)).all()
    )
    risks = list(
        db.scalars(select(RiskRecord).where(RiskRecord.project_id == project_id)).all()
    )
    changes = list(
        db.scalars(select(ChangeRecord).where(ChangeRecord.project_id == project_id)).all()
    )
    impacts = list(
        db.scalars(select(ChangeImpact).where(ChangeImpact.project_id == project_id)).all()
    )
    questions = list(
        db.scalars(
            select(ClarificationQuestion).where(ClarificationQuestion.project_id == project_id)
        ).all()
    )
    dependencies = list(
        db.scalars(
            select(RequirementDependency).where(RequirementDependency.project_id == project_id)
        ).all()
    )
    brief = db.scalar(
        select(Brief).where(Brief.project_id == project_id).order_by(Brief.created_at.desc())
    )
    evidence_total = 0
    evidence_verified = 0
    for requirement in requirements:
        rows = list(
            db.scalars(
                select(RequirementEvidence).where(
                    RequirementEvidence.requirement_id == requirement.id
                )
            ).all()
        )
        evidence_total += len(rows)
        evidence_verified += sum(1 for row in rows if row.verification_status == "verified")

    summary = {
        "requirements": len(requirements),
        "requirement_statuses": {},
        "open_findings": sum(1 for item in findings if item.status == "open"),
        "findings_by_severity": {},
        "risks": len(risks),
        "active_risks": sum(1 for item in risks if item.status not in {"resolved", "accepted"}),
        "risks_by_severity": {},
        "changes": len(changes),
        "recent_changes": 0,
        "open_impacts": sum(
            1 for item in impacts if item.status in {"detected", "analysed", "under_review", "changes_requested"}
        ),
        "clarifications": len(questions),
        "pending_clarifications": sum(
            1 for item in questions if item.status in {"pending_client", "further_clarification", "under_review"}
        ),
        "dependencies": len(dependencies),
        "active_blocking_dependencies": sum(
            1
            for item in dependencies
            if item.status == "active" and item.dependency_type in {"blocks", "depends_on", "prerequisite"}
        ),
        "brief_id": str(brief.id) if brief else None,
        "brief_status": brief.status if brief else None,
        "brief_completeness": brief.completeness_score if brief else None,
        "evidence_total": evidence_total,
        "evidence_verified": evidence_verified,
    }
    for requirement in requirements:
        summary["requirement_statuses"][requirement.status] = (
            summary["requirement_statuses"].get(requirement.status, 0) + 1
        )
    for finding in findings:
        if finding.status == "open":
            severity = finding.severity or "medium"
            summary["findings_by_severity"][severity] = (
                summary["findings_by_severity"].get(severity, 0) + 1
            )
    for risk in risks:
        if risk.status not in {"resolved", "accepted"}:
            summary["risks_by_severity"][risk.severity] = (
                summary["risks_by_severity"].get(risk.severity, 0) + 1
            )
    cutoff = _now() - timedelta(days=RECENT_DAYS)
    summary["recent_changes"] = sum(
        1 for item in changes if item.created_at and item.created_at >= cutoff
    )

    payload = json.dumps(summary, sort_keys=True, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest(), summary


def _gather(db: Session, project: Project) -> dict[str, Any]:
    project_id = project.id
    requirements = list(
        db.scalars(select(Requirement).where(Requirement.project_id == project_id)).all()
    )
    findings = list(
        db.scalars(select(ScopeFinding).where(ScopeFinding.project_id == project_id)).all()
    )
    risks = list(
        db.scalars(select(RiskRecord).where(RiskRecord.project_id == project_id)).all()
    )
    changes = list(
        db.scalars(select(ChangeRecord).where(ChangeRecord.project_id == project_id)).all()
    )
    impacts = list(
        db.scalars(select(ChangeImpact).where(ChangeImpact.project_id == project_id)).all()
    )
    questions = list(
        db.scalars(
            select(ClarificationQuestion).where(ClarificationQuestion.project_id == project_id)
        ).all()
    )
    dependencies = list(
        db.scalars(
            select(RequirementDependency).where(RequirementDependency.project_id == project_id)
        ).all()
    )
    brief = db.scalar(
        select(Brief).where(Brief.project_id == project_id).order_by(Brief.created_at.desc())
    )

    evidence_total = 0
    evidence_verified = 0
    invalidated_evidence = 0
    for requirement in requirements:
        rows = list(
            db.scalars(
                select(RequirementEvidence).where(
                    RequirementEvidence.requirement_id == requirement.id
                )
            ).all()
        )
        evidence_total += len(rows)
        evidence_verified += sum(1 for row in rows if row.verification_status == "verified")
        invalidated_evidence += sum(
            1 for row in rows if row.verification_status in {"failed", "invalidated"}
        )

    active_risks = [item for item in risks if item.status not in {"resolved", "accepted"}]
    pending_questions = [
        item
        for item in questions
        if item.status in {"pending_client", "further_clarification", "under_review"}
    ]
    blocking_dependencies = [
        item
        for item in dependencies
        if item.status == "active"
        and item.dependency_type in {"blocks", "depends_on", "prerequisite"}
    ]
    cycles = _cycles(blocking_dependencies)
    recent_cutoff = _now() - timedelta(days=RECENT_DAYS)
    recent_changes = [
        item for item in changes if item.created_at and item.created_at >= recent_cutoff
    ]
    open_impacts = [
        item
        for item in impacts
        if item.status in {"detected", "analysed", "under_review", "changes_requested"}
    ]
    accepted_approved_changes = [
        item
        for item in impacts
        if item.status == "accepted"
        and isinstance(item.report, dict)
        and isinstance(item.report.get("brief"), dict)
        and item.report["brief"].get("brief_status") == "approved"
    ]

    committed = sum(1 for item in requirements if item.status in COMMITTED_REQUIREMENT_STATUSES)
    unresolved = sum(1 for item in requirements if item.status in UNRESOLVED_REQUIREMENT_STATUSES)
    open_findings = [item for item in findings if item.status == "open"]

    return {
        "requirements": requirements,
        "findings": findings,
        "open_findings": open_findings,
        "risks": risks,
        "active_risks": active_risks,
        "changes": changes,
        "recent_changes": recent_changes,
        "impacts": impacts,
        "open_impacts": open_impacts,
        "accepted_approved_changes": accepted_approved_changes,
        "questions": questions,
        "pending_questions": pending_questions,
        "dependencies": dependencies,
        "blocking_dependencies": blocking_dependencies,
        "cycles": cycles,
        "brief": brief,
        "evidence_total": evidence_total,
        "evidence_verified": evidence_verified,
        "invalidated_evidence": invalidated_evidence,
        "committed": committed,
        "unresolved": unresolved,
        "total_requirements": len(requirements),
    }


def _dim(key: str, label: str, weight: float, score: int | None, reasons: list[str], data_available: bool) -> dict[str, Any]:
    if score is None:
        status = "unknown"
    elif score >= HEALTHY_THRESHOLD:
        status = "healthy"
    elif score >= ATTENTION_THRESHOLD:
        status = "attention_required"
    else:
        status = "critical"
    return {
        "key": key,
        "label": label,
        "score": score,
        "status": status,
        "weight": weight,
        "reasons": reasons,
        "data_available": data_available,
    }


def _calculate_health(gathered: dict[str, Any]) -> tuple[str, int | None, list[dict[str, Any]], list[str], list[str]]:
    requirements = gathered["requirements"]
    total_requirements = gathered["total_requirements"]
    committed = gathered["committed"]
    unresolved = gathered["unresolved"]
    open_findings = gathered["open_findings"]
    active_risks = gathered["active_risks"]
    recent_changes = gathered["recent_changes"]
    open_impacts = gathered["open_impacts"]
    accepted_approved_changes = gathered["accepted_approved_changes"]
    pending_questions = gathered["pending_questions"]
    blocking_dependencies = gathered["blocking_dependencies"]
    cycles = gathered["cycles"]
    brief = gathered["brief"]
    evidence_total = gathered["evidence_total"]
    evidence_verified = gathered["evidence_verified"]
    invalidated_evidence = gathered["invalidated_evidence"]

    dimensions: list[dict[str, Any]] = []
    reasons: list[str] = []

    # Requirements completion.
    if total_requirements == 0:
        dimensions.append(_dim("requirements", "Requirement completion", 0.18, None, ["No requirements recorded yet."], False))
    else:
        score = round(100 * committed / total_requirements)
        dim_reasons = []
        if unresolved:
            dim_reasons.append(f"{unresolved} requirement(s) are unresolved.")
        if committed < total_requirements:
            dim_reasons.append(f"{total_requirements - committed} requirement(s) are not confirmed or approved.")
        if not dim_reasons:
            dim_reasons.append("All requirements are confirmed or approved.")
        dimensions.append(_dim("requirements", "Requirement completion", 0.18, score, dim_reasons, True))
        if unresolved:
            reasons.append(f"{unresolved} requirement(s) remain unresolved.")

    # Requirement quality.
    if total_requirements == 0:
        dimensions.append(_dim("requirement_quality", "Requirement quality", 0.14, None, ["No requirements to assess."], False))
    else:
        penalty = 0
        for finding in open_findings:
            severity = finding.severity or "medium"
            priority = finding.priority
            if severity == "critical" or priority == "blocker":
                penalty += 20
            elif severity == "high" or priority == "high":
                penalty += 12
            elif severity == "medium":
                penalty += 5
            else:
                penalty += 2
        score = max(0, min(100, 100 - penalty))
        dim_reasons = []
        if open_findings:
            dim_reasons.append(f"{len(open_findings)} open finding(s) affect requirement quality.")
        else:
            dim_reasons.append("No open requirement-quality findings.")
        dimensions.append(_dim("requirement_quality", "Requirement quality", 0.14, score, dim_reasons, True))
        if open_findings:
            reasons.append(f"{len(open_findings)} open finding(s) affect requirement quality.")

    # Scope stability.
    penalty = min(100, len(recent_changes) * 8 + len(open_impacts) * 12 + len(accepted_approved_changes) * 15)
    score = max(0, 100 - penalty)
    dim_reasons = []
    if recent_changes:
        dim_reasons.append(f"{len(recent_changes)} change(s) recorded in the last {RECENT_DAYS} days.")
    if open_impacts:
        dim_reasons.append(f"{len(open_impacts)} change impact(s) still need review.")
    if accepted_approved_changes:
        dim_reasons.append(f"{len(accepted_approved_changes)} accepted change(s) affect approved work.")
    if not dim_reasons:
        dim_reasons.append("No recent scope changes or open impacts.")
    dimensions.append(_dim("scope_stability", "Scope stability", 0.12, score, dim_reasons, True))
    if open_impacts:
        reasons.append(f"{len(open_impacts)} change impact(s) are still open.")
    if accepted_approved_changes:
        reasons.append(f"{len(accepted_approved_changes)} accepted change(s) affect approved work.")

    # Clarifications.
    if not gathered["questions"]:
        dimensions.append(_dim("clarifications", "Clarifications", 0.12, 100, ["No clarification questions recorded."], True))
    else:
        penalty = 0
        blocker_pending = sum(1 for item in pending_questions if item.priority == "blocker")
        high_pending = sum(1 for item in pending_questions if item.priority == "high")
        penalty += len(pending_questions) * 10
        penalty += sum(1 for item in pending_questions if item.status == "further_clarification") * 5
        penalty += blocker_pending * 15
        penalty += high_pending * 8
        score = max(0, min(100, 100 - penalty))
        dim_reasons = []
        if pending_questions:
            dim_reasons.append(f"{len(pending_questions)} clarification(s) are pending or under review.")
        if blocker_pending:
            dim_reasons.append(f"{blocker_pending} blocker clarification(s) are unanswered.")
        if not dim_reasons:
            dim_reasons.append("All clarification questions are resolved.")
        dimensions.append(_dim("clarifications", "Clarifications", 0.12, score, dim_reasons, True))
        if pending_questions:
            reasons.append(f"{len(pending_questions)} clarification(s) are pending.")
        if blocker_pending:
            reasons.append(f"{blocker_pending} blocker clarification(s) are unanswered.")

    # Risks.
    if not gathered["risks"]:
        dimensions.append(_dim("risks", "Risk exposure", 0.16, 100, ["No risk records."], True))
    else:
        penalty = 0
        for risk in active_risks:
            if risk.severity == "critical":
                penalty += 30
            elif risk.severity == "high":
                penalty += 15
            elif risk.severity == "medium":
                penalty += 5
            else:
                penalty += 2
        score = max(0, min(100, 100 - penalty))
        dim_reasons = []
        if active_risks:
            dim_reasons.append(f"{len(active_risks)} active risk(s), including {sum(1 for item in active_risks if item.severity == 'critical')} critical.")
        else:
            dim_reasons.append("No active risks.")
        dimensions.append(_dim("risks", "Risk exposure", 0.16, score, dim_reasons, True))
        if any(item.severity == "critical" for item in active_risks):
            reasons.append("Critical project risk(s) are active.")

    # Dependencies.
    penalty = min(100, len(blocking_dependencies) * 20 + sum(1 for item in gathered["dependencies"] if item.status == "suggested") * 5 + len(cycles) * 30)
    score = max(0, 100 - penalty)
    dim_reasons = []
    if blocking_dependencies:
        dim_reasons.append(f"{len(blocking_dependencies)} active blocking dependency edge(s).")
    if cycles:
        dim_reasons.append(f"{len(cycles)} dependency cycle(s) detected.")
    if not dim_reasons:
        dim_reasons.append("No blocking dependencies or cycles.")
    dimensions.append(_dim("dependencies", "Dependencies", 0.08, score, dim_reasons, True))
    if blocking_dependencies:
        reasons.append(f"{len(blocking_dependencies)} blocking dependency edge(s) remain.")
    if cycles:
        reasons.append(f"{len(cycles)} dependency cycle(s) detected.")

    # Evidence.
    if total_requirements == 0:
        dimensions.append(_dim("evidence", "Evidence completeness", 0.08, None, ["No requirements to assess evidence for."], False))
    elif evidence_total == 0:
        dimensions.append(_dim("evidence", "Evidence completeness", 0.08, 0, ["No evidence records for requirements."], True))
        reasons.append("Requirements have no verified evidence.")
    else:
        score = round(100 * evidence_verified / evidence_total) if evidence_total else 0
        dim_reasons = [f"{evidence_verified} of {evidence_total} evidence record(s) verified."]
        if invalidated_evidence:
            dim_reasons.append(f"{invalidated_evidence} evidence record(s) are invalidated.")
            reasons.append(f"{invalidated_evidence} evidence record(s) are invalidated.")
        dimensions.append(_dim("evidence", "Evidence completeness", 0.08, score, dim_reasons, True))

    # Brief.
    if brief is None:
        dimensions.append(_dim("brief", "Brief completeness", 0.08, None, ["No brief generated yet."], False))
    else:
        base = brief.completeness_score if brief.completeness_score is not None else 0
        warning_count = 0
        if isinstance(brief.validation, dict):
            warnings = brief.validation.get("warnings")
            if isinstance(warnings, list):
                warning_count = len(warnings)
        score = max(0, min(100, base - warning_count * 5))
        dim_reasons = [f"Brief status is {brief.status}; completeness {base}."]
        if warning_count:
            dim_reasons.append(f"{warning_count} validation warning(s).")
        if brief.status != "approved":
            dim_reasons.append("Brief is not approved.")
        dimensions.append(_dim("brief", "Brief completeness", 0.08, score, dim_reasons, True))
        if brief.status != "approved":
            reasons.append("Brief is not approved.")
        if warning_count:
            reasons.append(f"Brief validation has {warning_count} warning(s).")

    # Approvals.
    pending_approvals_count = 0
    if brief is not None and isinstance(getattr(brief, "pending_approvals", None), list):
        pending_approvals_count = len(brief.pending_approvals)
    under_review_changes = sum(1 for item in open_impacts if item.status == "under_review")
    under_review_clarifications = sum(1 for item in gathered["questions"] if item.status == "under_review")
    penalty = pending_approvals_count * 10 + under_review_changes * 10 + under_review_clarifications * 5
    score = max(0, min(100, 100 - penalty))
    dim_reasons = []
    if pending_approvals_count:
        dim_reasons.append(f"{pending_approvals_count} pending approval(s).")
    if under_review_changes:
        dim_reasons.append(f"{under_review_changes} change impact(s) under review.")
    if under_review_clarifications:
        dim_reasons.append(f"{under_review_clarifications} clarification(s) under review.")
    if not dim_reasons:
        dim_reasons.append("No pending approvals or reviews.")
    dimensions.append(_dim("approvals", "Pending approvals", 0.04, score, dim_reasons, True))
    if pending_approvals_count:
        reasons.append(f"{pending_approvals_count} approval(s) are pending.")

    # Overall score: weighted average of available dimensions.
    available = [item for item in dimensions if item["data_available"] and item["score"] is not None]
    if available:
        total_weight = sum(item["weight"] for item in available)
        if total_weight > 0:
            score = round(sum(item["score"] * item["weight"] for item in available) / total_weight)
        else:
            score = None
    else:
        score = None

    active_critical_risks = sum(1 for item in active_risks if item.severity == "critical")
    blocker_pending = sum(1 for item in pending_questions if item.priority == "blocker")

    if score is None:
        status = "attention_required"
    elif active_critical_risks or blocker_pending or cycles:
        status = "critical"
    elif score >= HEALTHY_THRESHOLD:
        status = "healthy"
    elif score >= ATTENTION_THRESHOLD:
        status = "attention_required"
    else:
        status = "critical"

    if not reasons:
        reasons.append("No major monitoring issues detected.")

    recommended_actions = _recommended_actions(gathered, active_risks, pending_questions, open_impacts, cycles, brief, invalidated_evidence, unresolved)
    return status, score, dimensions, reasons, recommended_actions


def _recommended_actions(gathered, active_risks, pending_questions, open_impacts, cycles, brief, invalidated_evidence, unresolved) -> list[str]:
    actions: list[str] = []
    if any(item.severity == "critical" for item in active_risks):
        actions.append("Review and mitigate critical project risks.")
    blocker_pending = [item for item in pending_questions if item.priority == "blocker"]
    if blocker_pending:
        actions.append("Answer blocker clarification questions.")
    if open_impacts:
        actions.append("Review open change impacts.")
    if cycles:
        actions.append("Resolve circular dependencies.")
    if invalidated_evidence:
        actions.append("Repair or replace invalidated evidence.")
    if unresolved:
        actions.append("Resolve unclear or conflicting requirements.")
    if brief is not None and brief.status != "approved":
        actions.append("Review and approve the project brief.")
    if not actions:
        actions.append("Continue monitoring project health.")
    # Deduplicate while preserving order.
    seen: set[str] = set()
    result: list[str] = []
    for action in actions:
        if action not in seen:
            seen.add(action)
            result.append(action)
    return result[:8]


def _alert_list(gathered: dict[str, Any]) -> list[dict[str, Any]]:
    alerts: list[dict[str, Any]] = []
    requirements_by_id = {item.id: item for item in gathered["requirements"]}
    active_risks = gathered["active_risks"]
    for risk in active_risks:
        if risk.severity in {"critical", "high"}:
            alerts.append(
                {
                    "alert_key": f"risk:{risk.severity}:{risk.id}",
                    "alert_type": "risk_exposure",
                    "title": f"{risk.severity.title()} risk: {risk.title}",
                    "description": risk.description,
                    "severity": risk.severity,
                    "reason": "An active project risk requires attention.",
                    "recommended_action": (
                        risk.recommendation.get("summary")
                        if isinstance(risk.recommendation, dict)
                        else "Review and mitigate this risk."
                    ),
                    "related_refs": [{"type": "risk", "id": str(risk.id), "title": risk.title}],
                }
            )

    for question in gathered["pending_questions"]:
        if question.priority in {"blocker", "high"}:
            alerts.append(
                {
                    "alert_key": f"clarification:unanswered:{question.id}",
                    "alert_type": "unanswered_clarification",
                    "title": f"Unanswered {question.priority} clarification",
                    "description": question.question,
                    "severity": "critical" if question.priority == "blocker" else "high",
                    "reason": "A high-priority clarification remains unanswered.",
                    "recommended_action": "Send the clarification to the client or record the answer.",
                    "related_refs": [{"type": "clarification", "id": str(question.id)}],
                }
            )

    for dependency in gathered["blocking_dependencies"]:
        target = requirements_by_id.get(dependency.target_requirement_id)
        alerts.append(
            {
                "alert_key": f"dependency:blocking:{dependency.id}",
                "alert_type": "blocking_dependency",
                "title": "Blocking dependency",
                "description": dependency.explanation,
                "severity": "high" if target is not None and target.status in UNRESOLVED_REQUIREMENT_STATUSES else "medium",
                "reason": "An active dependency blocks project progress.",
                "recommended_action": "Review or complete the blocking requirement.",
                "related_refs": [
                    {"type": "dependency", "id": str(dependency.id)},
                    {"type": "requirement", "id": str(dependency.source_requirement_id)},
                    {"type": "requirement", "id": str(dependency.target_requirement_id)},
                ],
            }
        )

    for impact in gathered["open_impacts"]:
        if impact.status in {"under_review", "changes_requested"}:
            alerts.append(
                {
                    "alert_key": f"change:review:{impact.id}",
                    "alert_type": "scope_change_review",
                    "title": "Scope change needs review",
                    "description": "A change impact report is waiting for a decision.",
                    "severity": "medium",
                    "reason": "An open change impact has not been decided.",
                    "recommended_action": "Review the change impact and accept, reject or request changes.",
                    "related_refs": [{"type": "change_impact", "id": str(impact.id)}],
                }
            )
    for impact in gathered["accepted_approved_changes"]:
        alerts.append(
            {
                "alert_key": f"change:approved-work:{impact.id}",
                "alert_type": "approved_work_change",
                "title": "Accepted change affects approved work",
                "description": "An accepted change affects already approved project work.",
                "severity": "high",
                "reason": "Approved work was changed and may need re-approval.",
                "recommended_action": "Review the affected requirements and brief sections.",
                "related_refs": [{"type": "change_impact", "id": str(impact.id)}],
            }
        )

    brief = gathered["brief"]
    if brief is not None:
        base = brief.completeness_score if brief.completeness_score is not None else 0
        warning_count = 0
        if isinstance(brief.validation, dict) and isinstance(brief.validation.get("warnings"), list):
            warning_count = len(brief.validation["warnings"])
        if base < 60 or warning_count > 0 or brief.status != "approved":
            alerts.append(
                {
                    "alert_key": f"brief:validation:{brief.id}",
                    "alert_type": "brief_validation",
                    "title": "Brief validation needs attention",
                    "description": "The project brief has validation warnings or is not approved.",
                    "severity": "high" if base < 40 else "medium",
                    "reason": "Brief completeness or approval is below the expected level.",
                    "recommended_action": "Review brief validation warnings and approval status.",
                    "related_refs": [{"type": "brief", "id": str(brief.id)}],
                }
            )

    for requirement in gathered["requirements"]:
        if requirement.status in UNRESOLVED_REQUIREMENT_STATUSES:
            alerts.append(
                {
                    "alert_key": f"requirement:unclear:{requirement.id}",
                    "alert_type": "requirement_quality",
                    "title": f"Requirement needs clarification: {requirement.statement[:80]}",
                    "description": requirement.statement,
                    "severity": "high" if requirement.status == "conflicting" else "medium",
                    "reason": f"Requirement status is {requirement.status}.",
                    "recommended_action": "Clarify and confirm this requirement.",
                    "related_refs": [{"type": "requirement", "id": str(requirement.id)}],
                }
            )

    for finding in gathered["open_findings"]:
        if finding.kind == "ambiguity" and finding.ambiguity_category == "missing_acceptance_criteria":
            alerts.append(
                {
                    "alert_key": f"finding:acceptance:{finding.id}",
                    "alert_type": "missing_acceptance_criteria",
                    "title": "Missing acceptance criteria",
                    "description": finding.detail,
                    "severity": "medium",
                    "reason": "A requirement lacks testable acceptance criteria.",
                    "recommended_action": "Add acceptance criteria to the affected requirement.",
                    "related_refs": [
                        {"type": "finding", "id": str(finding.id)},
                        {"type": "requirement", "id": str(finding.requirement_id)} if finding.requirement_id else None,
                    ],
                }
            )

    # Pending approvals aggregate.
    pending_approvals_count = 0
    if isinstance(brief.pending_approvals, list) if brief is not None else False:
        pending_approvals_count = len(brief.pending_approvals)
    under_review_changes = len(gathered["open_impacts"]) and sum(
        1 for item in gathered["open_impacts"] if item.status == "under_review"
    )
    under_review_clarifications = sum(
        1 for item in gathered["questions"] if item.status == "under_review"
    )
    if pending_approvals_count or under_review_changes or under_review_clarifications:
        alerts.append(
            {
                "alert_key": "approvals:pending",
                "alert_type": "pending_approval",
                "title": "Approvals require attention",
                "description": "Pending approvals or reviews are waiting for a decision.",
                "severity": "medium",
                "reason": "Project decisions are pending.",
                "recommended_action": "Review pending approvals and open change impacts.",
                "related_refs": [],
            }
        )

    # Clean None refs.
    for alert in alerts:
        alert["related_refs"] = [ref for ref in alert["related_refs"] if ref]
    return alerts


def _evidence_rows(gathered, requirement_id):
    # Placeholder; evidence alerts handled in evaluate with db access.
    return []


def evaluate(db: Session, project: Project, *, actor_user_id=None, trigger: str = "manual", force: bool = False) -> ProjectHealthSnapshot:
    trigger = trigger if trigger in {"manual", "event", "scheduled"} else "manual"
    fingerprint, summary = _fingerprint(db, project)
    now = _now()

    latest = _latest_snapshot(db, project.id)
    if trigger in {"event", "scheduled"} and not force and latest is not None and latest.fingerprint == fingerprint:
        if latest.evaluated_at and (now - latest.evaluated_at) < timedelta(minutes=CACHE_MINUTES):
            return latest

    gathered = _gather(db, project)
    status, score, dimensions, reasons, recommended_actions = _calculate_health(gathered)

    # Evidence alerts need db; build them here.
    alerts = _alert_list(gathered)
    # Add evidence alerts with db queries.
    for requirement in gathered["requirements"]:
        rows = list(
            db.scalars(
                select(RequirementEvidence).where(RequirementEvidence.requirement_id == requirement.id)
            ).all()
        )
        verified = sum(1 for row in rows if row.verification_status == "verified")
        failed = [row for row in rows if row.verification_status in {"failed", "invalidated"}]
        if requirement.status in COMMITTED_REQUIREMENT_STATUSES and not verified:
            alerts.append(
                {
                    "alert_key": f"evidence:missing:{requirement.id}",
                    "alert_type": "missing_evidence",
                    "title": "Missing verified evidence",
                    "description": requirement.statement,
                    "severity": "high",
                    "reason": "A committed requirement has no verified evidence.",
                    "recommended_action": "Attach and verify evidence for this requirement.",
                    "related_refs": [{"type": "requirement", "id": str(requirement.id)}],
                }
            )
        for row in failed:
            alerts.append(
                {
                    "alert_key": f"evidence:invalidated:{requirement.id}",
                    "alert_type": "invalidated_evidence",
                    "title": "Invalidated evidence",
                    "description": requirement.statement,
                    "severity": "high",
                    "reason": "Evidence for a requirement failed verification.",
                    "recommended_action": "Replace or repair the invalidated evidence.",
                    "related_refs": [
                        {"type": "requirement", "id": str(requirement.id)},
                        {"type": "evidence", "id": str(row.id)},
                    ],
                }
            )

    # Upsert alerts.
    active_keys = {alert["alert_key"] for alert in alerts}
    existing_alerts = list(
        db.scalars(select(MonitoringAlert).where(MonitoringAlert.project_id == project.id)).all()
    )
    existing_by_key = {item.alert_key: item for item in existing_alerts}

    for alert_data in alerts:
        existing = existing_by_key.get(alert_data["alert_key"])
        if existing is None:
            alert = MonitoringAlert(
                workspace_id=project.workspace_id,
                project_id=project.id,
                alert_key=alert_data["alert_key"],
                alert_type=alert_data["alert_type"],
                title=alert_data["title"],
                description=alert_data["description"],
                severity=alert_data["severity"],
                status="open",
                reason=alert_data["reason"],
                recommended_action=alert_data["recommended_action"],
                related_refs=alert_data["related_refs"],
                last_seen_at=now,
            )
            db.add(alert)
            db.flush()
            record_event(
                db,
                workspace_id=project.workspace_id,
                project_id=project.id,
                action="monitoring_alert_created",
                entity_type="monitoring_alert",
                entity_id=alert.id,
                actor_user_id=actor_user_id,
                new_value={"alert_key": alert.alert_key, "severity": alert.severity},
                reason=alert.reason,
            )
        else:
            existing.title = alert_data["title"]
            existing.description = alert_data["description"]
            existing.severity = alert_data["severity"]
            existing.reason = alert_data["reason"]
            existing.recommended_action = alert_data["recommended_action"]
            existing.related_refs = alert_data["related_refs"]
            existing.last_seen_at = now
            if existing.status == "resolved":
                existing.status = "reopened"
                existing.reopened_at = now
                record_event(
                    db,
                    workspace_id=project.workspace_id,
                    project_id=project.id,
                    action="monitoring_alert_reopened",
                    entity_type="monitoring_alert",
                    entity_id=existing.id,
                    actor_user_id=actor_user_id,
                    reason="Condition detected again after resolution.",
                )
            elif existing.status == "reopened":
                pass

    # Auto-resolve alerts whose conditions are gone.
    for existing in existing_alerts:
        if existing.alert_key not in active_keys and existing.status in {"open", "acknowledged", "reopened"}:
            existing.status = "resolved"
            existing.resolved_at = now
            existing.resolved_by_id = None
            existing.resolution_reason = "Condition no longer detected during monitoring evaluation."
            record_event(
                db,
                workspace_id=project.workspace_id,
                project_id=project.id,
                action="monitoring_alert_auto_resolved",
                entity_type="monitoring_alert",
                entity_id=existing.id,
                actor_user_id=actor_user_id,
                reason=existing.resolution_reason,
            )

    # Persist snapshot.
    snapshot = ProjectHealthSnapshot(
        workspace_id=project.workspace_id,
        project_id=project.id,
        overall_status=status,
        score=score,
        dimensions=dimensions,
        reasons=reasons,
        alert_count=len(active_keys),
        evaluated_at=now,
        evaluated_by_id=actor_user_id,
        trigger=trigger,
        data_freshness="fresh",
        fingerprint=fingerprint,
        source_summary=summary,
        recommended_actions=recommended_actions,
    )
    db.add(snapshot)
    record_event(
        db,
        workspace_id=project.workspace_id,
        project_id=project.id,
        action="monitoring_evaluated",
        entity_type="project_health",
        entity_id=project.id,
        actor_user_id=actor_user_id,
        new_value={"status": status, "score": score, "alert_count": len(active_keys)},
        reason="Project health evaluated.",
    )
    return snapshot


def get_overview(db: Session, project_id) -> dict[str, Any]:
    snapshot = _latest_snapshot(db, project_id)
    alerts = list(
        db.scalars(
            select(MonitoringAlert)
            .where(MonitoringAlert.project_id == project_id)
            .order_by(MonitoringAlert.created_at.desc())
        ).all()
    )
    return {
        "snapshot": serialize_snapshot(db, snapshot) if snapshot else None,
        "alerts": [serialize_alert(db, item) for item in alerts],
        "active_alert_count": sum(1 for item in alerts if item.status in {"open", "reopened"}),
        "history": history(db, project_id, limit=20),
        "trend": trend(db, project_id),
        "activity": activity(db, project_id, limit=20),
    }


def history(db: Session, project_id, *, limit: int = 20) -> list[dict[str, Any]]:
    rows = list(
        db.scalars(
            select(ProjectHealthSnapshot)
            .where(ProjectHealthSnapshot.project_id == project_id)
            .order_by(ProjectHealthSnapshot.evaluated_at.desc())
            .limit(limit)
        ).all()
    )
    return [serialize_snapshot(db, item) for item in rows]


def trend(db: Session, project_id) -> list[dict[str, Any]]:
    rows = list(
        db.scalars(
            select(ProjectHealthSnapshot)
            .where(ProjectHealthSnapshot.project_id == project_id)
            .order_by(ProjectHealthSnapshot.evaluated_at.asc())
            .limit(30)
        ).all()
    )
    return [
        {
            "evaluated_at": item.evaluated_at,
            "score": item.score,
            "status": item.overall_status,
            "alert_count": item.alert_count,
        }
        for item in rows
    ]


def activity(db: Session, project_id, *, limit: int = 20) -> list[dict[str, Any]]:
    rows = list(
        db.scalars(
            select(AuditEvent)
            .where(AuditEvent.project_id == project_id)
            .order_by(AuditEvent.created_at.desc())
            .limit(limit)
        ).all()
    )
    result = []
    for item in rows:
        actor_name = None
        if item.actor_user_id:
            user = db.get(User, item.actor_user_id)
            actor_name = user.display_name if user else None
        result.append(
            {
                "id": str(item.id),
                "action": item.action,
                "entity_type": item.entity_type,
                "entity_id": str(item.entity_id),
                "actor_user_id": str(item.actor_user_id) if item.actor_user_id else None,
                "actor_name": actor_name,
                "reason": item.reason,
                "created_at": item.created_at,
            }
        )
    return result


def acknowledge_alert(db: Session, alert: MonitoringAlert, *, actor_user_id) -> MonitoringAlert:
    if alert.status != "open":
        raise ValueError("Only open alerts can be acknowledged.")
    alert.status = "acknowledged"
    alert.acknowledged_by_id = actor_user_id
    alert.acknowledged_at = _now()
    record_event(
        db,
        workspace_id=alert.workspace_id,
        project_id=alert.project_id,
        action="monitoring_alert_acknowledged",
        entity_type="monitoring_alert",
        entity_id=alert.id,
        actor_user_id=actor_user_id,
        reason="Alert acknowledged.",
    )
    return alert


def resolve_alert(db: Session, alert: MonitoringAlert, *, actor_user_id, reason: str) -> MonitoringAlert:
    if len(reason.strip()) < 3:
        raise ValueError("A resolution reason is required.")
    alert.status = "resolved"
    alert.resolved_by_id = actor_user_id
    alert.resolved_at = _now()
    alert.resolution_reason = reason.strip()
    record_event(
        db,
        workspace_id=alert.workspace_id,
        project_id=alert.project_id,
        action="monitoring_alert_resolved",
        entity_type="monitoring_alert",
        entity_id=alert.id,
        actor_user_id=actor_user_id,
        reason=reason.strip(),
    )
    return alert


def reopen_alert(db: Session, alert: MonitoringAlert, *, actor_user_id, reason: str) -> MonitoringAlert:
    if len(reason.strip()) < 3:
        raise ValueError("A reopen reason is required.")
    if alert.status not in {"resolved", "acknowledged"}:
        raise ValueError("Only resolved or acknowledged alerts can be reopened.")
    alert.status = "reopened"
    alert.reopened_at = _now()
    alert.resolution_reason = reason.strip()
    record_event(
        db,
        workspace_id=alert.workspace_id,
        project_id=alert.project_id,
        action="monitoring_alert_reopened",
        entity_type="monitoring_alert",
        entity_id=alert.id,
        actor_user_id=actor_user_id,
        reason=reason.strip(),
    )
    return alert


def serialize_snapshot(db: Session, snapshot: ProjectHealthSnapshot | None) -> dict[str, Any] | None:
    if snapshot is None:
        return None
    evaluated_by_name = None
    if snapshot.evaluated_by_id:
        user = db.get(User, snapshot.evaluated_by_id)
        evaluated_by_name = user.display_name if user else None
    return {
        "id": str(snapshot.id),
        "project_id": str(snapshot.project_id),
        "overall_status": snapshot.overall_status,
        "score": snapshot.score,
        "dimensions": snapshot.dimensions or [],
        "reasons": snapshot.reasons or [],
        "alert_count": snapshot.alert_count,
        "evaluated_at": snapshot.evaluated_at,
        "evaluated_by": {"user_id": str(snapshot.evaluated_by_id) if snapshot.evaluated_by_id else None, "name": evaluated_by_name},
        "trigger": snapshot.trigger,
        "data_freshness": snapshot.data_freshness,
        "fingerprint": snapshot.fingerprint,
        "source_summary": snapshot.source_summary or {},
        "recommended_actions": snapshot.recommended_actions or [],
        "created_at": snapshot.created_at,
    }


def serialize_alert(db: Session, alert: MonitoringAlert) -> dict[str, Any]:
    acknowledged_by_name = None
    if alert.acknowledged_by_id:
        user = db.get(User, alert.acknowledged_by_id)
        acknowledged_by_name = user.display_name if user else None
    resolved_by_name = None
    if alert.resolved_by_id:
        user = db.get(User, alert.resolved_by_id)
        resolved_by_name = user.display_name if user else None
    return {
        "id": str(alert.id),
        "project_id": str(alert.project_id),
        "alert_key": alert.alert_key,
        "alert_type": alert.alert_type,
        "title": alert.title,
        "description": alert.description,
        "severity": alert.severity,
        "status": alert.status,
        "reason": alert.reason,
        "recommended_action": alert.recommended_action,
        "related_refs": alert.related_refs or [],
        "created_at": alert.created_at,
        "updated_at": alert.updated_at,
        "last_seen_at": alert.last_seen_at,
        "acknowledged_by": {"user_id": str(alert.acknowledged_by_id) if alert.acknowledged_by_id else None, "name": acknowledged_by_name},
        "acknowledged_at": alert.acknowledged_at,
        "resolved_by": {"user_id": str(alert.resolved_by_id) if alert.resolved_by_id else None, "name": resolved_by_name},
        "resolved_at": alert.resolved_at,
        "resolution_reason": alert.resolution_reason,
        "reopened_at": alert.reopened_at,
    }
