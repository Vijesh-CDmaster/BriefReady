"""C9: risk scoring, lifecycle, related-risk intelligence and trends.

Scoring is deterministic and documented (``deterministic_v1``):

* likelihood and impact each map to 3 (high), 2 (medium) or 1 (low);
* ``score = likelihood x impact`` on a 1–9 scale;
* score 9 → critical, 6–8 → high, 3–5 → medium, 1–2 → low;
* an unknown factor leaves the score unset, the severity ``unknown`` and the
  priority ``unspecified``; the report states which data is missing instead of
  inventing a number.

Confidence describes how the inputs were obtained (explicit persisted state →
high, derived counts/validation → medium, missing or heuristic input → low).
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    AuditEvent,
    Brief,
    ChangeRecord,
    Project,
    Requirement,
    RequirementDependency,
    RiskRecord,
    User,
)
from app.models.risk import (
    RISK_SEVERITIES,
    RISK_STATUSES,
    RISK_TRANSITIONS,
    SCORING_METHOD,
)
from app.modules.audit.service import record_event
from app.modules.risks.detection import detect_candidates

ENTITY = "risk"
LEVEL = {"high": 3, "medium": 2, "low": 1}
SEMANTIC_THRESHOLD = 0.60
TOKEN_THRESHOLD = 0.34


# ---------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------


def score_inputs(
    *,
    likelihood: str,
    impact: str,
    confidence: str,
    confidence_reason: str | None,
    missing_data: list[str] | None,
) -> dict[str, Any]:
    """Apply the documented deterministic model and explain every factor."""
    missing = list(missing_data or [])
    factors = {
        "likelihood": likelihood,
        "likelihood_score": LEVEL.get(likelihood),
        "impact": impact,
        "impact_score": LEVEL.get(impact),
        "formula": "likelihood_score * impact_score (1-9)",
    }
    if likelihood not in LEVEL or impact not in LEVEL:
        for field in ("likelihood", "impact"):
            if factors[f"{field}_score"] is None and field not in missing:
                missing.append(field)
        return {
            "assessed": False,
            "score": None,
            "severity": "unknown",
            "priority": "unspecified",
            "likelihood": likelihood,
            "impact": impact,
            "confidence": confidence,
            "confidence_reason": confidence_reason,
            "factors": factors,
            "missing_data": missing,
            "note": (
                "There is not enough information to calculate a deterministic "
                "score; the risk is reported unranked until the missing data exists."
            ),
        }
    value = int(factors["likelihood_score"]) * int(factors["impact_score"])
    if value >= 9:
        severity = "critical"
    elif value >= 6:
        severity = "high"
    elif value >= 3:
        severity = "medium"
    else:
        severity = "low"
    return {
        "assessed": True,
        "score": value,
        "severity": severity,
        "priority": severity,
        "likelihood": likelihood,
        "impact": impact,
        "confidence": confidence,
        "confidence_reason": confidence_reason,
        "factors": factors,
        "missing_data": missing,
        "note": (
            "Deterministic score from persisted project facts; it is a "
            "prioritisation aid, not a probability prediction."
        ),
    }


# ---------------------------------------------------------------------------
# Detection persistence
# ---------------------------------------------------------------------------


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _audit(
    db: Session,
    risk: RiskRecord,
    *,
    action: str,
    actor_user_id: uuid.UUID | None,
    old_value: dict[str, Any] | None = None,
    new_value: dict[str, Any] | None = None,
    reason: str | None = None,
) -> None:
    record_event(
        db,
        workspace_id=risk.workspace_id,
        project_id=risk.project_id,
        action=action,
        entity_type=ENTITY,
        entity_id=risk.id,
        actor_user_id=actor_user_id,
        old_value=old_value,
        new_value=new_value,
        reason=reason,
    )


def detect(
    db: Session, project: Project, *, actor_user_id: uuid.UUID | None
) -> dict[str, Any]:
    """Run every rule, creating, refreshing or reopening risks idempotently."""
    candidates = detect_candidates(db, project)
    existing = {
        risk.source_key: risk
        for risk in db.scalars(
            select(RiskRecord).where(RiskRecord.project_id == project.id)
        ).all()
    }
    created = refreshed = reopened = accepted_kept = 0

    for candidate in candidates:
        scoring = score_inputs(
            likelihood=candidate["likelihood"],
            impact=candidate["impact"],
            confidence=candidate["confidence"],
            confidence_reason=candidate["confidence_reason"],
            missing_data=candidate["missing_data"],
        )
        risk = existing.get(candidate["source_key"])
        if risk is None:
            risk = RiskRecord(
                workspace_id=project.workspace_id,
                project_id=project.id,
                source_key=candidate["source_key"],
                source_kind=candidate["source_kind"],
                category=candidate["category"],
                title=candidate["title"],
                description=candidate["description"],
                explanation=candidate["explanation"],
                root_cause=candidate["root_cause"],
                requirement_id=candidate["requirement_id"],
                finding_id=candidate["finding_id"],
                clarification_id=candidate["clarification_id"],
                change_id=candidate["change_id"],
                brief_id=candidate["brief_id"],
                source_request_id=candidate["source_request_id"],
                affected_requirement_ids=candidate["affected_requirement_ids"],
                affected_deliverables=candidate["affected_deliverables"],
                evidence_refs=candidate["evidence_refs"],
                likelihood=scoring["likelihood"],
                impact=scoring["impact"],
                severity=scoring["severity"],
                priority=scoring["priority"],
                score=scoring["score"],
                confidence=scoring["confidence"],
                confidence_reason=scoring["confidence_reason"],
                scoring_method=SCORING_METHOD,
                scoring=scoring,
                recommendation=candidate["mitigation"],
                status="detected",
                detected_at=_now(),
                last_seen_at=_now(),
            )
            db.add(risk)
            db.flush()
            _audit(
                db,
                risk,
                action="risk_detected",
                actor_user_id=actor_user_id,
                new_value={
                    "source_kind": risk.source_kind,
                    "severity": risk.severity,
                    "score": risk.score,
                },
            )
            existing[risk.source_key] = risk
            created += 1
            continue

        risk.last_seen_at = _now()
        if risk.status == "resolved":
            old = risk.status
            risk.status = "reopened"
            risk.resolved_at = None
            _audit(
                db,
                risk,
                action="risk_reopened",
                actor_user_id=actor_user_id,
                old_value={"status": old},
                new_value={"status": risk.status},
                reason="The underlying condition was detected again.",
            )
            reopened += 1
        elif risk.status == "accepted":
            # An accepted risk stays accepted; only the observation time moves.
            accepted_kept += 1
        else:
            risk.title = candidate["title"]
            risk.description = candidate["description"]
            risk.explanation = candidate["explanation"]
            risk.root_cause = candidate["root_cause"]
            risk.affected_requirement_ids = candidate["affected_requirement_ids"]
            risk.affected_deliverables = candidate["affected_deliverables"]
            risk.evidence_refs = candidate["evidence_refs"]
            risk.recommendation = candidate["mitigation"]
            risk.likelihood = scoring["likelihood"]
            risk.impact = scoring["impact"]
            risk.severity = scoring["severity"]
            risk.priority = scoring["priority"]
            risk.score = scoring["score"]
            risk.confidence = scoring["confidence"]
            risk.confidence_reason = scoring["confidence_reason"]
            risk.scoring = scoring
            refreshed += 1
        db.flush()

    db.flush()
    return {
        "candidates": len(candidates),
        "created": created,
        "refreshed": refreshed,
        "reopened": reopened,
        "accepted": accepted_kept,
        "total": len(
            db.scalars(
                select(RiskRecord).where(RiskRecord.project_id == project.id)
            ).all()
        ),
    }


# ---------------------------------------------------------------------------
# Lifecycle
# ---------------------------------------------------------------------------


def _transition(risk: RiskRecord, target: str) -> None:
    if target not in RISK_TRANSITIONS.get(risk.status, set()):
        raise ValueError(f"Invalid risk transition: {risk.status} -> {target}")


def start_review(
    db: Session,
    risk: RiskRecord,
    *,
    actor_user_id: uuid.UUID | None,
    note: str | None = None,
) -> RiskRecord:
    _transition(risk, "under_review")
    old = risk.status
    risk.status = "under_review"
    if note is not None:
        risk.review_note = note.strip()[:2000] or None
    _audit(
        db,
        risk,
        action="risk_under_review",
        actor_user_id=actor_user_id,
        old_value={"status": old},
        new_value={"status": risk.status, "note": risk.review_note},
        reason=note,
    )
    db.flush()
    return risk


def assess(
    db: Session, risk: RiskRecord, *, actor_user_id: uuid.UUID | None
) -> RiskRecord:
    """Recompute the deterministic score and mark the risk assessed."""
    scoring = score_inputs(
        likelihood=risk.likelihood,
        impact=risk.impact,
        confidence=risk.confidence,
        confidence_reason=risk.confidence_reason,
        missing_data=list((risk.scoring or {}).get("missing_data") or []),
    )
    risk.scoring = scoring
    risk.severity = scoring["severity"]
    risk.priority = scoring["priority"]
    risk.score = scoring["score"]
    if risk.status in {"detected", "reopened"}:
        risk.status = "assessed"
    _audit(
        db,
        risk,
        action="risk_assessed",
        actor_user_id=actor_user_id,
        new_value={
            "status": risk.status,
            "score": risk.score,
            "severity": risk.severity,
        },
    )
    db.flush()
    return risk


def plan_mitigation(
    db: Session,
    risk: RiskRecord,
    *,
    plan: str,
    links: list[dict[str, Any]] | None,
    actor_user_id: uuid.UUID | None,
) -> RiskRecord:
    text = plan.strip()
    if len(text) < 10:
        raise ValueError("A mitigation plan must be at least 10 characters.")
    if risk.status in {"under_review", "assessed"}:
        if risk.status == "assessed":
            _transition(risk, "under_review")
            risk.status = "under_review"
        _transition(risk, "mitigation_planned")
        old = risk.status
        risk.status = "mitigation_planned"
    elif risk.status == "mitigation_planned":
        # Owners can refine the plan while the risk is already being mitigated.
        old = risk.status
    else:
        raise ValueError("Move the risk to review before planning mitigation.")
    risk.mitigation_plan = text[:4000]
    risk.mitigation_links = links or []
    risk.mitigation_planned_by_id = actor_user_id
    risk.mitigation_planned_at = _now()
    _audit(
        db,
        risk,
        action="risk_mitigation_planned",
        actor_user_id=actor_user_id,
        old_value={"status": old},
        new_value={"status": risk.status, "plan": risk.mitigation_plan},
    )
    db.flush()
    return risk


def start_monitoring(
    db: Session, risk: RiskRecord, *, actor_user_id: uuid.UUID | None
) -> RiskRecord:
    _transition(risk, "monitoring")
    old = risk.status
    risk.status = "monitoring"
    _audit(
        db,
        risk,
        action="risk_monitoring",
        actor_user_id=actor_user_id,
        old_value={"status": old},
        new_value={"status": risk.status},
    )
    db.flush()
    return risk


def _require_reason(reason: str) -> str:
    text = (reason or "").strip()
    if len(text) < 3:
        raise ValueError("A decision requires a reason of at least 3 characters.")
    return text[:2000]


def resolve(
    db: Session,
    risk: RiskRecord,
    *,
    reason: str,
    actor_user_id: uuid.UUID | None,
) -> RiskRecord:
    text = _require_reason(reason)
    if risk.status not in {"under_review", "mitigation_planned", "monitoring"}:
        raise ValueError("Only a risk in review, mitigation or monitoring can be resolved.")
    _transition(risk, "resolved")
    old = risk.status
    risk.status = "resolved"
    risk.decision_reason = text
    risk.decided_by_id = actor_user_id
    risk.decided_at = _now()
    risk.resolved_at = _now()
    _audit(
        db,
        risk,
        action="risk_resolved",
        actor_user_id=actor_user_id,
        old_value={"status": old},
        new_value={"status": risk.status},
        reason=text,
    )
    db.flush()
    return risk


def accept(
    db: Session,
    risk: RiskRecord,
    *,
    reason: str,
    actor_user_id: uuid.UUID | None,
) -> RiskRecord:
    """Accept the risk deliberately; never automatic and never without rationale."""
    text = _require_reason(reason)
    if risk.status not in {"under_review", "mitigation_planned", "monitoring"}:
        raise ValueError("Only a risk in review, mitigation or monitoring can be accepted.")
    _transition(risk, "accepted")
    old = risk.status
    risk.status = "accepted"
    risk.decision_reason = text
    risk.decided_by_id = actor_user_id
    risk.decided_at = _now()
    _audit(
        db,
        risk,
        action="risk_accepted",
        actor_user_id=actor_user_id,
        old_value={"status": old},
        new_value={"status": risk.status},
        reason=text,
    )
    db.flush()
    return risk


def reopen(
    db: Session,
    risk: RiskRecord,
    *,
    reason: str,
    actor_user_id: uuid.UUID | None,
) -> RiskRecord:
    text = _require_reason(reason)
    if risk.status not in {"resolved", "accepted", "monitoring"}:
        raise ValueError("Only a resolved, accepted or monitored risk can be reopened.")
    _transition(risk, "reopened")
    old = risk.status
    risk.status = "reopened"
    risk.resolved_at = None
    risk.decision_reason = text
    risk.decided_by_id = actor_user_id
    risk.decided_at = _now()
    _audit(
        db,
        risk,
        action="risk_reopened",
        actor_user_id=actor_user_id,
        old_value={"status": old},
        new_value={"status": risk.status},
        reason=text,
    )
    db.flush()
    return risk


def assign_owner(
    db: Session,
    risk: RiskRecord,
    *,
    owner_user_id: uuid.UUID | None,
    actor_user_id: uuid.UUID | None,
) -> RiskRecord:
    owner = db.get(User, owner_user_id) if owner_user_id else None
    if owner_user_id is not None and owner is None:
        raise ValueError("Owner not found.")
    old = str(risk.owner_user_id) if risk.owner_user_id else None
    risk.owner_user_id = owner.id if owner else None
    _audit(
        db,
        risk,
        action="risk_owner_assigned",
        actor_user_id=actor_user_id,
        old_value={"owner_user_id": old},
        new_value={"owner_user_id": str(owner.id) if owner else None},
    )
    db.flush()
    return risk


# ---------------------------------------------------------------------------
# Risk intelligence
# ---------------------------------------------------------------------------


def _tokens(text: str) -> set[str]:
    import re

    return {word for word in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(word) > 3}


def _similarity(left: str, right: str) -> float:
    a, b = _tokens(left), _tokens(right)
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _semantic_score(left: str, right: str) -> tuple[float, str]:
    """Best available similarity between two risk descriptions."""
    try:
        from app.modules.embeddings import service as embedding_module

        service = embedding_module.get_embedding_service()
        if service is not None and service.is_available():
            vectors = service.embed_texts([left, right])
            return (
                float(
                    embedding_module.EmbeddingService.cosine_similarity(
                        vectors[0], vectors[1]
                    )
                ),
                "embedding_similarity",
            )
    except Exception:
        pass
    return _similarity(left, right), "token_overlap"


def related_risks(db: Session, risk: RiskRecord) -> list[dict[str, Any]]:
    """Related risks through shared requirements or semantic similarity."""
    others = [
        row
        for row in db.scalars(
            select(RiskRecord).where(
                RiskRecord.project_id == risk.project_id,
                RiskRecord.id != risk.id,
            )
        ).all()
    ]
    own_requirements = set(risk.affected_requirement_ids or [])
    if risk.requirement_id:
        own_requirements.add(str(risk.requirement_id))
    relations: list[dict[str, Any]] = []
    for other in others:
        other_requirements = set(other.affected_requirement_ids or [])
        if other.requirement_id:
            other_requirements.add(str(other.requirement_id))
        shared = own_requirements & other_requirements
        if shared:
            relations.append(
                {
                    "id": str(other.id),
                    "title": other.title,
                    "severity": other.severity,
                    "status": other.status,
                    "relationship": "confirmed",
                    "confidence": 0.9,
                    "reason": "Both risks affect the same requirement.",
                    "method": "shared_requirement",
                }
            )
            continue
        if other.category == risk.category:
            score, method = _semantic_score(
                f"{risk.title} {risk.description}",
                f"{other.title} {other.description}",
            )
            threshold = SEMANTIC_THRESHOLD if method == "embedding_similarity" else TOKEN_THRESHOLD
            if score >= threshold:
                relations.append(
                    {
                        "id": str(other.id),
                        "title": other.title,
                        "severity": other.severity,
                        "status": other.status,
                        "relationship": "possible",
                        "confidence": round(float(score), 3),
                        "reason": (
                            "Similar wording in the same category; review whether the "
                            "root cause is shared."
                        ),
                        "method": method,
                    }
                )
    # Confirmed relations rank above semantic suggestions, then by confidence.
    relations.sort(
        key=lambda row: (row["relationship"] == "confirmed", row["confidence"]),
        reverse=True,
    )
    return relations[:8]


def propagation(db: Session, risk: RiskRecord) -> list[dict[str, Any]]:
    """Where the risk can spread along confirmed blocking dependencies."""
    requirement_ids = list(
        dict.fromkeys(
            str(item)
            for item in (risk.affected_requirement_ids or [])
            + ([str(risk.requirement_id)] if risk.requirement_id else [])
        )
    )
    if not requirement_ids:
        return []
    from app.modules.dependencies.service import downstream

    dependencies = db.scalars(
        select(RequirementDependency).where(
            RequirementDependency.project_id == risk.project_id
        )
    ).all()
    edge_by_pair = {
        (str(row.source_requirement_id), str(row.target_requirement_id)): row
        for row in dependencies
    }
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for requirement_id in requirement_ids:
        try:
            downstream_ids = downstream(
                db, risk.project_id, uuid.UUID(requirement_id)
            )
        except (ValueError, TypeError):
            continue
        for affected_id in downstream_ids:
            key = str(affected_id)
            if key in seen or key in requirement_ids:
                continue
            seen.add(key)
            requirement = db.get(Requirement, affected_id)
            if requirement is None:
                continue
            edge = edge_by_pair.get((requirement_id, key))
            out.append(
                {
                    "requirement_id": key,
                    "statement": requirement.statement,
                    "dependency_id": str(edge.id) if edge else None,
                    "reason": "Downstream requirement on a confirmed dependency path.",
                }
            )
            if len(out) >= 10:
                return out
    return out


def escalation(db: Session, risk: RiskRecord) -> list[str]:
    """Escalation advice derived from severity and project state."""
    messages: list[str] = []
    if risk.score is not None and risk.score >= 9:
        messages.append(
            "Critical score: escalate to the project owner and block brief approval until resolved."
        )
    elif risk.severity == "high" and risk.status in {"detected", "assessed"}:
        messages.append("High severity: assign an owner and review it in the next project meeting.")
    if risk.source_kind == "circular_dependency":
        messages.append("A dependency cycle needs an owner decision before scheduling work.")
    if risk.status == "accepted":
        messages.append("This risk is accepted; re-open it if the project conditions change.")
    if not messages:
        messages.append("No escalation is required; keep it under review.")
    return messages


def trend(db: Session, project_id: uuid.UUID) -> dict[str, Any]:
    risks = list(
        db.scalars(
            select(RiskRecord).where(RiskRecord.project_id == project_id)
        ).all()
    )
    cutoff = _now() - timedelta(days=30)
    opened_recent = sum(
        1 for risk in risks if (_aware(risk.created_at) or cutoff) >= cutoff
    )
    resolved_recent = sum(
        1
        for risk in risks
        if risk.resolved_at is not None and (_aware(risk.resolved_at) or cutoff) >= cutoff
    )
    if opened_recent > resolved_recent:
        direction = "worsening"
    elif resolved_recent > opened_recent:
        direction = "improving"
    else:
        direction = "stable"
    active = [risk for risk in risks if risk.status not in {"resolved", "accepted"}]
    return {
        "window_days": 30,
        "opened_last_window": opened_recent,
        "resolved_last_window": resolved_recent,
        "direction": direction,
        "active_total": len(active),
        "resolved_total": sum(1 for risk in risks if risk.status == "resolved"),
        "accepted_total": sum(1 for risk in risks if risk.status == "accepted"),
    }


def summary(db: Session, project_id: uuid.UUID) -> dict[str, Any]:
    risks = list(
        db.scalars(
            select(RiskRecord).where(RiskRecord.project_id == project_id)
        ).all()
    )
    active = [risk for risk in risks if risk.status not in {"resolved", "accepted"}]
    by_severity = {severity: 0 for severity in RISK_SEVERITIES}
    by_status = {status: 0 for status in RISK_STATUSES}
    by_category: dict[str, int] = {}
    for risk in risks:
        by_severity[risk.severity] = by_severity.get(risk.severity, 0) + 1
        by_status[risk.status] = by_status.get(risk.status, 0) + 1
        by_category[risk.category] = by_category.get(risk.category, 0) + 1
    ordering = {"critical": 0, "high": 1, "medium": 2, "low": 3, "unknown": 4}
    priority_list = sorted(
        active,
        key=lambda risk: (
            ordering.get(risk.severity, 5),
            -(risk.score or 0),
            str(risk.id),
        ),
    )
    return {
        "total": len(risks),
        "active_total": len(active),
        "by_severity": by_severity,
        "by_status": by_status,
        "by_category": by_category,
        "trend": trend(db, project_id),
        "priority_risk_ids": [str(risk.id) for risk in priority_list[:10]],
    }


# ---------------------------------------------------------------------------
# Serialization
# ---------------------------------------------------------------------------


def _user_name(db: Session, user_id: uuid.UUID | None) -> str | None:
    if user_id is None:
        return None
    user = db.get(User, user_id)
    if user is None:
        return None
    return user.display_name or user.email


def history(db: Session, risk: RiskRecord) -> list[dict[str, Any]]:
    events = db.scalars(
        select(AuditEvent)
        .where(AuditEvent.entity_id == risk.id)
        .order_by(AuditEvent.created_at)
    ).all()
    return [
        {
            "id": str(event.id),
            "action": event.action,
            "actor_user_id": str(event.actor_user_id) if event.actor_user_id else None,
            "reason": event.reason,
            "created_at": event.created_at.isoformat() if event.created_at else None,
        }
        for event in events
    ]


def serialize(
    db: Session, risk: RiskRecord, *, with_intelligence: bool = True
) -> dict[str, Any]:
    requirement_ids = list(risk.affected_requirement_ids or [])
    if risk.requirement_id and str(risk.requirement_id) not in requirement_ids:
        requirement_ids.insert(0, str(risk.requirement_id))
    requirements = []
    for item in requirement_ids:
        try:
            requirement = db.get(Requirement, uuid.UUID(item))
        except (ValueError, TypeError):
            continue
        if requirement is not None:
            requirements.append(
                {
                    "id": str(requirement.id),
                    "statement": requirement.statement,
                    "status": requirement.status,
                    "category": requirement.category,
                }
            )
    return {
        "id": str(risk.id),
        "project_id": str(risk.project_id),
        "source_key": risk.source_key,
        "source_kind": risk.source_kind,
        "category": risk.category,
        "title": risk.title,
        "description": risk.description,
        "explanation": risk.explanation,
        "root_cause": risk.root_cause,
        "status": risk.status,
        "severity": risk.severity,
        "likelihood": risk.likelihood,
        "impact": risk.impact,
        "priority": risk.priority,
        "score": risk.score,
        "confidence": risk.confidence,
        "confidence_reason": risk.confidence_reason,
        "scoring_method": risk.scoring_method,
        "scoring": risk.scoring,
        "owner": {
            "user_id": str(risk.owner_user_id) if risk.owner_user_id else None,
            "name": _user_name(db, risk.owner_user_id),
        },
        "requirement_id": str(risk.requirement_id) if risk.requirement_id else None,
        "finding_id": str(risk.finding_id) if risk.finding_id else None,
        "clarification_id": (
            str(risk.clarification_id) if risk.clarification_id else None
        ),
        "change_id": str(risk.change_id) if risk.change_id else None,
        "brief_id": str(risk.brief_id) if risk.brief_id else None,
        "affected_requirements": requirements,
        "affected_requirement_ids": requirement_ids,
        "affected_deliverables": risk.affected_deliverables or [],
        "evidence_refs": risk.evidence_refs or [],
        "sources": {
            "requirement_id": str(risk.requirement_id) if risk.requirement_id else None,
            "finding_id": str(risk.finding_id) if risk.finding_id else None,
            "clarification_id": (
                str(risk.clarification_id) if risk.clarification_id else None
            ),
            "change_id": str(risk.change_id) if risk.change_id else None,
            "brief_id": str(risk.brief_id) if risk.brief_id else None,
            "source_request_id": (
                str(risk.source_request_id) if risk.source_request_id else None
            ),
        },
        "recommendation": risk.recommendation,
        "mitigation": {
            "plan": risk.mitigation_plan,
            "links": risk.mitigation_links or [],
            "planned_by": _user_name(db, risk.mitigation_planned_by_id),
            "planned_at": (
                risk.mitigation_planned_at.isoformat()
                if risk.mitigation_planned_at
                else None
            ),
        },
        "decision": {
            "reason": risk.decision_reason,
            "decided_by": _user_name(db, risk.decided_by_id),
            "decided_at": risk.decided_at.isoformat() if risk.decided_at else None,
        },
        "review_note": risk.review_note,
        "resolved_at": risk.resolved_at.isoformat() if risk.resolved_at else None,
        "detected_at": risk.detected_at.isoformat() if risk.detected_at else None,
        "last_seen_at": risk.last_seen_at.isoformat() if risk.last_seen_at else None,
        "created_at": risk.created_at.isoformat() if risk.created_at else None,
        "updated_at": risk.updated_at.isoformat() if risk.updated_at else None,
        "related_risks": related_risks(db, risk) if with_intelligence else [],
        "propagation": propagation(db, risk) if with_intelligence else [],
        "escalation": escalation(db, risk) if with_intelligence else [],
        "history": history(db, risk) if with_intelligence else [],
    }


__all__ = [
    "ENTITY",
    "accept",
    "assess",
    "assign_owner",
    "detect",
    "escalation",
    "history",
    "plan_mitigation",
    "propagation",
    "reopen",
    "related_risks",
    "resolve",
    "score_inputs",
    "serialize",
    "start_monitoring",
    "start_review",
    "summary",
    "trend",
]
