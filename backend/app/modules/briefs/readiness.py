"""Deterministic, explainable brief readiness scoring.

Each dimension is a ratio in [0, 1]. The final score is the weighted sum of
the dimensions, scaled to 0-100 and rounded. Empty dimensions (no data) score
1.0 so they do not penalise projects that have nothing to resolve in that
area; a project with no requirements scores 0 overall.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Brief, ClarificationQuestion, Requirement
from app.models.dependency import RequirementDependency as Dependency
from app.models.scope import ScopeFinding

# Explicit weights (must sum to 1.0).
WEIGHTS: dict[str, float] = {
    "requirement_coverage": 0.20,
    "evidence_verification": 0.15,
    "ambiguity_resolution": 0.12,
    "conflict_resolution": 0.12,
    "dependency_completion": 0.10,
    "clarification_progress": 0.10,
    "approval_progress": 0.11,
    "critical_blockers": 0.10,
}


def _ratio(numerator: int, denominator: int) -> float:
    if denominator <= 0:
        return 1.0
    return max(0.0, min(1.0, numerator / denominator))


def compute_readiness(
    db: Session, project_id: uuid.UUID, requirements: list[Requirement], findings: list[ScopeFinding]
) -> tuple[int, dict[str, Any]]:
    deductions: list[str] = []

    total_reqs = len(requirements)
    confirmed = sum(1 for r in requirements if r.status in {"confirmed", "approved"})
    req_cov = _ratio(confirmed, total_reqs) if total_reqs else 0.0
    if total_reqs and confirmed < total_reqs:
        deductions.append(f"{total_reqs - confirmed} of {total_reqs} requirements not confirmed.")

    # evidence verification
    from app.models.analysis import RequirementEvidence

    ev_rows = (
        list(
            db.scalars(
                select(RequirementEvidence).where(
                    RequirementEvidence.requirement_id.in_([r.id for r in requirements])
                )
            ).all()
        )
        if requirements
        else []
    )
    reqs_with_evidence = len(ev_rows)
    verified = sum(1 for ev in ev_rows if ev.verification_status == "verified")
    if reqs_with_evidence:
        ev_cov = verified / reqs_with_evidence
    else:
        ev_cov = 1.0 if total_reqs == 0 else 0.0
    if reqs_with_evidence and verified < reqs_with_evidence:
        deductions.append(f"{reqs_with_evidence - verified} of {reqs_with_evidence} evidence quotes unverified.")

    # ambiguity resolution: resolved ambiguities / total ambiguities
    amb_findings = [f for f in findings if f.kind == "ambiguity"]
    amb_resolved = sum(1 for f in amb_findings if f.status in {"resolved", "dismissed", "not_applicable"})
    amb_ratio = _ratio(amb_resolved, len(amb_findings))
    if amb_findings and amb_resolved < len(amb_findings):
        deductions.append(f"{len(amb_findings) - amb_resolved} ambiguities unresolved.")

    # conflict resolution
    conf_findings = [f for f in findings if f.kind == "conflict"]
    conf_resolved = sum(1 for f in conf_findings if f.status in {"resolved", "dismissed", "not_applicable"})
    conf_ratio = _ratio(conf_resolved, len(conf_findings))
    if conf_findings and conf_resolved < len(conf_findings):
        deductions.append(f"{len(conf_findings) - conf_resolved} conflicts unresolved.")

    # dependency completion
    deps = list(
        db.scalars(select(Dependency).where(Dependency.project_id == project_id)).all()
    )
    total_deps = len(deps)
    completed_deps = sum(1 for d in deps if d.status == "completed")
    dep_ratio = _ratio(completed_deps, total_deps)
    if total_deps and completed_deps < total_deps:
        deductions.append(f"{total_deps - completed_deps} of {total_deps} dependencies incomplete.")

    # clarification progress
    questions = list(db.scalars(select(ClarificationQuestion).where(ClarificationQuestion.project_id == project_id)).all())
    answered = sum(1 for q in questions if q.status == "answered")
    clar_ratio = _ratio(answered, len(questions))
    if questions and answered < len(questions):
        deductions.append(f"{len(questions) - answered} clarification questions unanswered.")

    # approval progress
    briefs = list(db.scalars(select(Brief).where(Brief.project_id == project_id)).all())
    approved = sum(1 for b in briefs if b.status == "approved")
    appr_ratio = 1.0 if (briefs and approved > 0) else (1.0 if not briefs else 0.0)
    if briefs and approved == 0:
        deductions.append("No approved brief version yet.")

    # critical blockers
    open_blockers = sum(1 for f in findings if f.priority == "blocker" and f.status == "open")
    blocker_ratio = max(0.0, 1.0 - (open_blockers / 5.0)) if open_blockers else 1.0
    if open_blockers:
        deductions.append(f"{open_blockers} critical blocker(s) open.")

    dimensions = {
        "requirement_coverage": round(req_cov, 4),
        "evidence_verification": round(ev_cov, 4),
        "ambiguity_resolution": round(amb_ratio, 4),
        "conflict_resolution": round(conf_ratio, 4),
        "dependency_completion": round(dep_ratio, 4),
        "clarification_progress": round(clar_ratio, 4),
        "approval_progress": round(appr_ratio, 4),
        "critical_blockers": round(blocker_ratio, 4),
    }

    if total_reqs == 0:
        score = 0
    else:
        score = int(round(100 * sum(WEIGHTS[k] * dimensions[k] for k in WEIGHTS)))

    breakdown = {
        "weights": WEIGHTS,
        "dimensions": dimensions,
        "deductions": deductions,
        "score": score,
    }
    return max(0, min(100, score)), breakdown
