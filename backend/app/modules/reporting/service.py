"""C11 intelligent reporting and analytics.

All figures are derived from persisted project records.  Nothing is
estimated, interpolated or fabricated: unavailable values are reported as
``None``/``"unavailable"`` rather than zero.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import zipfile
from datetime import datetime, timezone
from typing import Any
from xml.sax.saxutils import escape as xml_escape

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    AnalysisRun,
    AuditEvent,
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
from app.modules.monitoring import service as monitoring_service


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).isoformat()
    return str(value)


def _parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    text = value.strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _in_range(value: Any, date_from: datetime | None, date_to: datetime | None) -> bool:
    if date_from is None and date_to is None:
        return True
    if not isinstance(value, datetime):
        return True
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    if date_from is not None and value < date_from:
        return False
    if date_to is not None and value > date_to:
        return False
    return True


def _user_name(db: Session, user_id: Any) -> str | None:
    if not user_id:
        return None
    user = db.get(User, user_id)
    return user.display_name if user else None


def _gather(db: Session, project: Project, *, date_from=None, date_to=None, category=None, status=None) -> dict[str, Any]:
    project_id = project.id

    requirements = [
        item for item in db.scalars(select(Requirement).where(Requirement.project_id == project_id)).all()
        if _in_range(item.created_at, date_from, date_to)
    ]
    if category:
        requirements = [item for item in requirements if item.category == category]
    if status:
        requirements = [item for item in requirements if item.status == status]

    findings = [
        item for item in db.scalars(select(ScopeFinding).where(ScopeFinding.project_id == project_id)).all()
        if _in_range(item.created_at if hasattr(item, "created_at") else item.detected_at, date_from, date_to)
    ]

    risks = [
        item for item in db.scalars(select(RiskRecord).where(RiskRecord.project_id == project_id)).all()
        if _in_range(item.created_at, date_from, date_to)
    ]

    changes = [
        item for item in db.scalars(select(ChangeRecord).where(ChangeRecord.project_id == project_id)).all()
        if _in_range(item.created_at, date_from, date_to)
    ]
    impacts = [
        item for item in db.scalars(select(ChangeImpact).where(ChangeImpact.project_id == project_id)).all()
        if _in_range(item.created_at, date_from, date_to)
    ]

    questions = [
        item for item in db.scalars(select(ClarificationQuestion).where(ClarificationQuestion.project_id == project_id)).all()
        if _in_range(item.created_at, date_from, date_to)
    ]

    dependencies = [
        item for item in db.scalars(select(RequirementDependency).where(RequirementDependency.project_id == project_id)).all()
        if _in_range(item.created_at, date_from, date_to)
    ]

    brief = db.scalar(select(Brief).where(Brief.project_id == project_id).order_by(Brief.created_at.desc()))
    if brief is not None and not _in_range(brief.created_at, date_from, date_to):
        brief = None

    snapshots = [
        item for item in db.scalars(
            select(ProjectHealthSnapshot).where(ProjectHealthSnapshot.project_id == project_id).order_by(ProjectHealthSnapshot.evaluated_at.desc())
        ).all()
        if _in_range(item.evaluated_at, date_from, date_to)
    ]

    alerts = [
        item for item in db.scalars(
            select(MonitoringAlert).where(MonitoringAlert.project_id == project_id).order_by(MonitoringAlert.created_at.desc())
        ).all()
        if _in_range(item.created_at, date_from, date_to)
    ]

    audit_events = [
        item for item in db.scalars(
            select(AuditEvent).where(AuditEvent.project_id == project_id).order_by(AuditEvent.created_at.desc())
        ).all()
        if _in_range(item.created_at, date_from, date_to)
    ]

    evidence_rows: list[dict[str, Any]] = []
    evidence_total = 0
    evidence_verified = 0
    evidence_failed = 0
    for requirement in requirements:
        rows = list(db.scalars(select(RequirementEvidence).where(RequirementEvidence.requirement_id == requirement.id)).all())
        evidence_total += len(rows)
        evidence_verified += sum(1 for row in rows if row.verification_status == "verified")
        evidence_failed += sum(1 for row in rows if row.verification_status in {"failed", "invalidated", "rejected"})
        for row in rows:
            evidence_rows.append(
                {
                    "evidence_id": str(row.id),
                    "requirement_id": str(requirement.id),
                    "requirement_statement": requirement.statement,
                    "source_id": str(row.source_request_id) if row.source_request_id else None,
                    "quote": row.quote,
                    "verification_status": row.verification_status,
                    "match_kind": row.match_kind,
                    "char_start": row.char_start,
                    "char_end": row.char_end,
                    "verified_at": _iso(row.verified_at),
                    "created_at": _iso(row.created_at),
                }
            )

    return {
        "requirements": requirements,
        "findings": findings,
        "risks": risks,
        "changes": changes,
        "impacts": impacts,
        "questions": questions,
        "dependencies": dependencies,
        "brief": brief,
        "snapshots": snapshots,
        "alerts": alerts,
        "audit_events": audit_events,
        "evidence_rows": evidence_rows,
        "evidence_total": evidence_total,
        "evidence_verified": evidence_verified,
        "evidence_failed": evidence_failed,
    }


def _requirement_analytics(gathered: dict[str, Any]) -> dict[str, Any]:
    requirements = gathered["requirements"]
    by_status: dict[str, int] = {}
    by_category: dict[str, int] = {}
    for item in requirements:
        by_status[item.status] = by_status.get(item.status, 0) + 1
        by_category[item.category] = by_category.get(item.category, 0) + 1

    unverified = [item for item in requirements if item.status in {"unclear", "missing", "assumption", "conflicting", "to_be_confirmed"}]
    missing_acceptance = []
    for finding in gathered["findings"]:
        if finding.kind == "ambiguity" and finding.ambiguity_category == "missing_acceptance_criteria":
            missing_acceptance.append(
                {
                    "finding_id": str(finding.id),
                    "requirement_id": str(finding.requirement_id) if finding.requirement_id else None,
                    "title": finding.title,
                    "detail": finding.detail,
                    "status": finding.status,
                }
            )

    changes_over_time: list[dict[str, Any]] = []
    buckets: dict[str, int] = {}
    for item in requirements:
        if item.created_at:
            key = item.created_at.date().isoformat()
            buckets[key] = buckets.get(key, 0) + 1
    for key in sorted(buckets):
        changes_over_time.append({"date": key, "count": buckets[key]})

    unverified_requirements = [
        {
            "id": str(item.id),
            "statement": item.statement,
            "status": item.status,
            "category": item.category,
            "created_at": _iso(item.created_at),
            "evidence_count": len(item.evidence) if hasattr(item, "evidence") else 0,
        }
        for item in unverified
    ]

    return {
        "total": len(requirements),
        "by_status": by_status,
        "by_category": by_category,
        "quality_classifications": by_status,
        "unverified_count": len(unverified),
        "unverified_requirements": unverified_requirements,
        "missing_acceptance_criteria": missing_acceptance,
        "missing_acceptance_count": len(missing_acceptance),
        "changes_over_time": changes_over_time,
        "evidence_coverage": {
            "total_evidence": gathered["evidence_total"],
            "verified": gathered["evidence_verified"],
            "failed_or_invalidated": gathered["evidence_failed"],
            "coverage_percent": (
                round(100 * gathered["evidence_verified"] / gathered["evidence_total"], 1)
                if gathered["evidence_total"]
                else None
            ),
            "requirements_with_verified_evidence": len(
                {row["requirement_id"] for row in gathered["evidence_rows"] if row["verification_status"] == "verified"}
            ),
        },
        "items": [
            {
                "id": str(item.id),
                "statement": item.statement,
                "category": item.category,
                "status": item.status,
                "confidence": float(item.confidence) if item.confidence is not None else None,
                "provenance": item.provenance,
                "created_at": _iso(item.created_at),
                "archived": item.is_archived,
            }
            for item in requirements
        ],
    }


def _risk_analytics(gathered: dict[str, Any]) -> dict[str, Any]:
    risks = gathered["risks"]
    by_severity: dict[str, int] = {}
    by_status: dict[str, int] = {}
    by_category: dict[str, int] = {}
    for item in risks:
        by_severity[item.severity] = by_severity.get(item.severity, 0) + 1
        by_status[item.status] = by_status.get(item.status, 0) + 1
        by_category[item.category] = by_category.get(item.category, 0) + 1

    active = [item for item in risks if item.status not in {"resolved", "accepted"}]
    resolved = [item for item in risks if item.status in {"resolved", "accepted"}]

    # Trend by creation date.
    trend_buckets: dict[str, dict[str, int]] = {}
    for item in risks:
        if item.created_at:
            key = item.created_at.date().isoformat()
            bucket = trend_buckets.setdefault(key, {"opened": 0, "resolved": 0})
            bucket["opened"] += 1
    for item in resolved:
        if item.resolved_at:
            key = item.resolved_at.date().isoformat()
            bucket = trend_buckets.setdefault(key, {"opened": 0, "resolved": 0})
            bucket["resolved"] += 1
    trend = [{"date": key, **value} for key, value in sorted(trend_buckets.items())]

    change_types: dict[str, int] = {}
    change_statuses: dict[str, int] = {}
    for item in gathered["changes"]:
        change_types[item.change_type] = change_types.get(item.change_type, 0) + 1
    for item in gathered["impacts"]:
        change_statuses[item.status] = change_statuses.get(item.status, 0) + 1

    accepted = sum(1 for item in gathered["impacts"] if item.status == "accepted")
    rejected = sum(1 for item in gathered["impacts"] if item.status == "rejected")
    requested = sum(1 for item in gathered["impacts"] if item.status == "changes_requested")

    affected_requirements = set()
    unquantified = []
    for item in gathered["impacts"]:
        report = item.report if isinstance(item.report, dict) else {}
        for requirement_id in report.get("affected_requirement_ids", []) or []:
            affected_requirements.add(str(requirement_id))
        estimation = report.get("estimation") if isinstance(report.get("estimation"), dict) else {}
        if estimation and not estimation.get("quantified", False):
            unquantified.append(
                {
                    "change_impact_id": str(item.id),
                    "change_id": str(item.change_id),
                    "missing_data": estimation.get("missing_data") or [],
                    "note": estimation.get("note"),
                }
            )

    return {
        "risk": {
            "total": len(risks),
            "active": len(active),
            "resolved_or_accepted": len(resolved),
            "by_severity": by_severity,
            "by_status": by_status,
            "by_category": by_category,
            "trend": trend,
            "items": [
                {
                    "id": str(item.id),
                    "title": item.title,
                    "category": item.category,
                    "severity": item.severity,
                    "status": item.status,
                    "likelihood": item.likelihood,
                    "impact": item.impact,
                    "score": item.score,
                    "requirement_id": str(item.requirement_id) if item.requirement_id else None,
                    "detected_at": _iso(item.detected_at),
                    "resolved_at": _iso(item.resolved_at),
                }
                for item in risks
            ],
        },
        "changes": {
            "total": len(gathered["changes"]),
            "by_type": change_types,
            "volume": len(gathered["changes"]),
            "impact_statuses": change_statuses,
            "accepted": accepted,
            "rejected": rejected,
            "changes_requested": requested,
            "affected_requirement_count": len(affected_requirements),
            "affected_requirements": sorted(affected_requirements),
            "unquantified_impacts": unquantified,
            "unquantified_count": len(unquantified),
            "items": [
                {
                    "id": str(item.id),
                    "change_type": item.change_type,
                    "entity_type": item.entity_type,
                    "entity_id": str(item.entity_id) if item.entity_id else None,
                    "requirement_id": str(item.requirement_id) if item.requirement_id else None,
                    "field_name": item.field_name,
                    "reason": item.reason,
                    "created_at": _iso(item.created_at),
                    "status": next((impact.status for impact in gathered["impacts"] if impact.change_id == item.id), None),
                }
                for item in gathered["changes"]
            ],
        },
    }


def _clarification_analytics(gathered: dict[str, Any]) -> dict[str, Any]:
    questions = gathered["questions"]
    by_priority: dict[str, int] = {}
    by_status: dict[str, int] = {}
    for item in questions:
        by_priority[item.priority] = by_priority.get(item.priority, 0) + 1
        by_status[item.status] = by_status.get(item.status, 0) + 1

    answered_statuses = {"answered", "accepted", "under_review", "closed"}
    answered = [item for item in questions if item.status in answered_statuses or item.replied_at is not None]
    unanswered = [item for item in questions if item not in answered]

    response_times: list[float] = []
    for item in questions:
        if item.submitted_at and item.replied_at:
            delta = (item.replied_at - item.submitted_at).total_seconds()
            if delta >= 0:
                response_times.append(delta)
        elif item.created_at and item.replied_at:
            delta = (item.replied_at - item.created_at).total_seconds()
            if delta >= 0:
                response_times.append(delta)

    average_response_seconds = (
        round(sum(response_times) / len(response_times), 2) if response_times else None
    )

    pending_approvals = []
    brief = gathered["brief"]
    if brief is not None and isinstance(brief.pending_approvals, list):
        pending_approvals = brief.pending_approvals

    approval_history = []
    if brief is not None:
        # BriefDecision history is separate; keep unavailable rather than fabricating.
        approval_history = []

    bottlenecks = []
    if unanswered and len(unanswered) >= 3:
        bottlenecks.append("Multiple clarification questions remain unanswered.")
    under_review = [item for item in questions if item.status == "under_review"]
    if under_review:
        bottlenecks.append(f"{len(under_review)} clarification(s) are under review.")

    return {
        "total": len(questions),
        "answered": len(answered),
        "unanswered": len(unanswered),
        "by_priority": by_priority,
        "by_status": by_status,
        "average_response_time_seconds": average_response_seconds,
        "average_response_time_available": bool(response_times),
        "response_time_sample_size": len(response_times),
        "pending_approvals": pending_approvals,
        "pending_approval_count": len(pending_approvals),
        "approval_history": approval_history,
        "review_bottlenecks": bottlenecks,
        "items": [
            {
                "id": str(item.id),
                "question": item.question,
                "priority": item.priority,
                "status": item.status,
                "requirement_id": str(item.requirement_id) if item.requirement_id else None,
                "created_at": _iso(item.created_at),
                "submitted_at": _iso(item.submitted_at),
                "replied_at": _iso(item.replied_at),
                "decided_at": _iso(item.decided_at),
            }
            for item in questions
        ],
    }


def _health_analytics(gathered: dict[str, Any]) -> dict[str, Any]:
    snapshots = gathered["snapshots"]
    latest = snapshots[0] if snapshots else None
    trend = [
        {
            "evaluated_at": _iso(item.evaluated_at),
            "score": item.score,
            "status": item.overall_status,
            "alert_count": item.alert_count,
        }
        for item in reversed(snapshots)
    ]
    dimensions = latest.dimensions if latest is not None else []
    dimension_scores = []
    if isinstance(dimensions, list):
        for item in dimensions:
            if isinstance(item, dict):
                dimension_scores.append(
                    {
                        "key": item.get("key"),
                        "label": item.get("label"),
                        "score": item.get("score"),
                        "status": item.get("status"),
                        "weight": item.get("weight"),
                        "data_available": item.get("data_available"),
                        "reasons": item.get("reasons") or [],
                    }
                )

    alert_history = [
        {
            "id": str(item.id),
            "alert_key": item.alert_key,
            "alert_type": item.alert_type,
            "title": item.title,
            "severity": item.severity,
            "status": item.status,
            "reason": item.reason,
            "recommended_action": item.recommended_action,
            "created_at": _iso(item.created_at),
            "resolved_at": _iso(item.resolved_at),
        }
        for item in gathered["alerts"]
    ]

    return {
        "current": (
            {
                "id": str(latest.id),
                "overall_status": latest.overall_status,
                "score": latest.score,
                "alert_count": latest.alert_count,
                "evaluated_at": _iso(latest.evaluated_at),
                "trigger": latest.trigger,
                "reasons": latest.reasons or [],
                "recommended_actions": latest.recommended_actions or [],
            }
            if latest is not None
            else None
        ),
        "history": [
            {
                "id": str(item.id),
                "overall_status": item.overall_status,
                "score": item.score,
                "alert_count": item.alert_count,
                "evaluated_at": _iso(item.evaluated_at),
                "trigger": item.trigger,
            }
            for item in snapshots
        ],
        "dimension_scores": dimension_scores,
        "alert_history": alert_history,
        "monitoring_activity": [
            {
                "id": str(item.id),
                "action": item.action,
                "entity_type": item.entity_type,
                "entity_id": str(item.entity_id) if item.entity_id else None,
                "reason": item.reason,
                "created_at": _iso(item.created_at),
            }
            for item in gathered["audit_events"]
            if item.action.startswith("monitoring")
        ],
        "trend": trend,
    }


def _executive_summary(project: Project, gathered: dict[str, Any], health: dict[str, Any], requirements: dict[str, Any], risks: dict[str, Any], clarifications: dict[str, Any]) -> dict[str, Any]:
    brief = gathered["brief"]
    active_risks = risks["risk"]["active"]
    pending_questions = clarifications["unanswered"]
    open_changes = risks["changes"]["accepted"] + risks["changes"]["changes_requested"]
    critical_alerts = [item for item in gathered["alerts"] if item.severity == "critical" and item.status in {"open", "reopened"}]

    verified_facts = []
    assumptions = []
    suggestions = []
    client_statements = []
    for item in gathered["requirements"]:
        if item.status in {"confirmed", "approved"}:
            verified_facts.append({"type": "requirement", "id": str(item.id), "text": item.statement})
        elif item.status == "assumption":
            assumptions.append({"type": "requirement", "id": str(item.id), "text": item.statement})
        elif item.status == "suggested":
            suggestions.append({"type": "requirement", "id": str(item.id), "text": item.statement})
        else:
            client_statements.append({"type": "requirement", "id": str(item.id), "text": item.statement})

    recommended_actions = []
    if active_risks:
        recommended_actions.append("Review active project risks.")
    if pending_questions:
        recommended_actions.append("Resolve unanswered clarification questions.")
    if risks["changes"]["unquantified_count"]:
        recommended_actions.append("Quantify unestimated change impacts.")
    if brief is not None and brief.status != "approved":
        recommended_actions.append("Review and approve the project brief.")
    if not recommended_actions:
        recommended_actions.append("Continue monitoring project health.")

    return {
        "project_overview": {
            "id": str(project.id),
            "name": project.name,
            "client_label": project.client_label,
            "description": project.description,
            "project_type": project.project_type,
            "status": project.status,
            "created_at": _iso(project.created_at),
        },
        "current_health": health["current"],
        "last_evaluation_time": health["current"]["evaluated_at"] if health["current"] else None,
        "requirement_summary": {
            "total": requirements["total"],
            "unverified": requirements["unverified_count"],
            "by_status": requirements["by_status"],
        },
        "scope_and_deliverables": {
            "confirmed_deliverables": (brief.confirmed_deliverables if brief else None) or [],
            "deliverables_checklist": (brief.deliverables_checklist if brief else None) or [],
        },
        "brief_completeness": {
            "status": brief.status if brief else None,
            "completeness_score": brief.completeness_score if brief else None,
            "validation_status": (brief.validation.get("status") if isinstance(brief.validation, dict) else None) if brief else None,
        },
        "active_risks": active_risks,
        "unresolved_clarifications": pending_questions,
        "recent_changes": risks["changes"]["total"],
        "critical_alerts": [
            {
                "id": str(item.id),
                "title": item.title,
                "severity": item.severity,
                "status": item.status,
                "reason": item.reason,
                "recommended_action": item.recommended_action,
                "created_at": _iso(item.created_at),
            }
            for item in critical_alerts
        ],
        "pending_approvals": clarifications["pending_approval_count"],
        "recommended_actions": recommended_actions,
        "statement_classification": {
            "verified_facts": verified_facts,
            "client_statements": client_statements,
            "assumptions": assumptions,
            "suggestions": suggestions,
        },
    }


def build_report(
    db: Session,
    project: Project,
    *,
    audience: str = "internal",
    report_type: str = "executive",
    date_from: str | None = None,
    date_to: str | None = None,
    category: str | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    parsed_from = _parse_date(date_from)
    parsed_to = _parse_date(date_to)
    gathered = _gather(db, project, date_from=parsed_from, date_to=parsed_to, category=category, status=status)

    requirements = _requirement_analytics(gathered)
    risk_change = _risk_analytics(gathered)
    clarifications = _clarification_analytics(gathered)
    health = _health_analytics(gathered)

    risks = risk_change["risk"]
    changes = risk_change["changes"]

    executive = _executive_summary(project, gathered, health, requirements, risk_change, clarifications)

    report: dict[str, Any] = {
        "project_id": str(project.id),
        "project_name": project.name,
        "generated_at": _iso(_now()),
        "reporting_period": {
            "from": _iso(parsed_from) if parsed_from else None,
            "to": _iso(parsed_to) if parsed_to else None,
        },
        "audience": audience,
        "report_type": report_type,
        "filters": {"category": category, "status": status},
        "executive_summary": executive,
        "requirement_analytics": requirements,
        "risk_analytics": risks,
        "change_analytics": changes,
        "clarification_analytics": clarifications,
        "approval_analytics": {
            "pending_approvals": clarifications["pending_approvals"],
            "pending_approval_count": clarifications["pending_approval_count"],
            "approval_history": clarifications["approval_history"],
            "review_bottlenecks": clarifications["review_bottlenecks"],
        },
        "health_analytics": health,
        "evidence_traceability": gathered["evidence_rows"],
    }

    if audience == "client":
        # Remove internal-only details from client-facing reports.
        report.pop("health_analytics", None)
        report["health_analytics"] = {
            "current": health["current"],
            "trend": health["trend"],
        }
        report.pop("monitoring_activity", None)
        if isinstance(report.get("risk_analytics"), dict):
            report["risk_analytics"].pop("items", None)
        report["executive_summary"].pop("statement_classification", None)

    if report_type == "executive":
        # Keep full payload; frontend selects sections.
        pass
    elif report_type == "requirements":
        report = {
            "project_id": report["project_id"],
            "project_name": report["project_name"],
            "generated_at": report["generated_at"],
            "reporting_period": report["reporting_period"],
            "audience": audience,
            "report_type": report_type,
            "requirement_analytics": requirements,
            "evidence_traceability": gathered["evidence_rows"],
        }
    elif report_type in {"risks", "changes", "risk_change"}:
        report = {
            "project_id": report["project_id"],
            "project_name": report["project_name"],
            "generated_at": report["generated_at"],
            "reporting_period": report["reporting_period"],
            "audience": audience,
            "report_type": report_type,
            "risk_analytics": risks,
            "change_analytics": changes,
        }
    elif report_type == "health":
        report = {
            "project_id": report["project_id"],
            "project_name": report["project_name"],
            "generated_at": report["generated_at"],
            "reporting_period": report["reporting_period"],
            "audience": audience,
            "report_type": report_type,
            "health_analytics": report["health_analytics"],
        }
    elif report_type == "evidence":
        report = {
            "project_id": report["project_id"],
            "project_name": report["project_name"],
            "generated_at": report["generated_at"],
            "reporting_period": report["reporting_period"],
            "audience": audience,
            "report_type": report_type,
            "evidence_traceability": gathered["evidence_rows"],
        }

    return report


# ---------------------------------------------------------------------------
# Export rendering
# ---------------------------------------------------------------------------


def _flatten_report(report: dict[str, Any]) -> list[tuple[str, str]]:
    """Produce label/value rows for CSV/XLSX/PDF."""
    rows: list[tuple[str, str]] = []
    generated_at = report.get("generated_at")
    rows.append(("Generated at", str(generated_at)))
    project_name = report.get("project_name") or report.get("project_id")
    rows.append(("Project", str(project_name)))

    def add_section(title: str, payload: Any) -> None:
        rows.append(("", ""))
        rows.append((title, ""))
        if isinstance(payload, dict):
            for key, value in payload.items():
                if isinstance(value, (dict, list)):
                    rows.append((f"{title}.{key}", json.dumps(value, default=str)))
                else:
                    rows.append((f"{title}.{key}", "" if value is None else str(value)))
        elif isinstance(payload, list):
            rows.append((f"{title}.count", str(len(payload))))
        else:
            rows.append((f"{title}", "" if payload is None else str(payload)))

    for key in ("executive_summary", "requirement_analytics", "risk_analytics", "change_analytics", "clarification_analytics", "approval_analytics", "health_analytics"):
        if key in report:
            add_section(key, report[key])
    if "evidence_traceability" in report:
        rows.append(("", ""))
        rows.append(("evidence_traceability.count", str(len(report["evidence_traceability"]))))
        for item in report["evidence_traceability"]:
            rows.append(("evidence", json.dumps(item, default=str)))
    return rows


def render_csv(report: dict[str, Any]) -> str:
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["field", "value"])
    for label, value in _flatten_report(report):
        writer.writerow([label, value])
    return output.getvalue()


def render_xlsx(report: dict[str, Any]) -> bytes:
    """Minimal XLSX writer without external dependencies."""
    rows = _flatten_report(report)
    sheet_rows = []
    for idx, (label, value) in enumerate(rows, start=1):
        sheet_rows.append(
            f'<row r="{idx}"><c r="A{idx}" t="inlineStr"><is><t>{_xlsx_escape(label)}</t></is></c>'
            f'<c r="B{idx}" t="inlineStr"><is><t>{_xlsx_escape(value)}</t></is></c></row>'
        )
    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetData>' + "".join(sheet_rows) + '</sheetData></worksheet>'
    )
    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="Report" sheetId="1" r:id="rId1"/></sheets></workbook>'
    )
    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        '</Relationships>'
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '</Types>'
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        '</Relationships>'
    )

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", root_rels)
        archive.writestr("xl/workbook.xml", workbook_xml)
        archive.writestr("xl/_rels/workbook.xml.rels", rels_xml)
        archive.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return buffer.getvalue()


def _xlsx_escape(value: str) -> str:
    return xml_escape(str(value))


def render_pdf(report: dict[str, Any]) -> bytes:
    """Minimal text-only PDF generator."""
    lines = ["Intelligent Project Report", f"Generated: {report.get('generated_at')}", f"Project: {report.get('project_name') or report.get('project_id')}", ""]
    for label, value in _flatten_report(report):
        text = f"{label}: {value}" if label else value
        # Wrap long lines.
        while len(text) > 110:
            lines.append(text[:110])
            text = text[110:]
        lines.append(text)

    # Build PDF content stream.
    content_lines = ["BT", "/F1 10 Tf", "50 780 Td", "14 TL"]
    for line in lines:
        safe = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        content_lines.append(f"({safe}) Tj")
        content_lines.append("T*")
    content_lines.append("ET")
    stream = "\n".join(content_lines).encode("latin-1", errors="replace")

    objects = []
    objects.append(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    objects.append(b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n")
    objects.append(
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>\nendobj\n"
    )
    objects.append(b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n")
    objects.append(
        f"5 0 obj\n<< /Length {len(stream)} >>\nstream\n".encode("latin-1")
        + stream
        + b"\nendstream\nendobj\n"
    )

    pdf = b"%PDF-1.4\n"
    offsets = []
    for obj in objects:
        offsets.append(len(pdf))
        pdf += obj
    xref_offset = len(pdf)
    pdf += f"xref\n0 {len(objects) + 1}\n".encode("latin-1")
    pdf += b"0000000000 65535 f \n"
    for offset in offsets:
        pdf += f"{offset:010d} 00000 n \n".encode("latin-1")
    pdf += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n"
    ).encode("latin-1")
    return pdf
