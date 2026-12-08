"""Scope diff between a brief and a client reply."""

from __future__ import annotations

import hashlib
import uuid

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.deps import CurrentUser, DbSession, require_project_permission
from app.models.enums import RequirementStatus
from app.modules.workspaces.permissions import Permission
from app.models import Brief, ClientRequest, Requirement, AnalysisRun
from app.models.scope_change import ScopeChange
from app.modules.workspaces.permissions import Permission
from app.modules.briefs.service import _group

router = APIRouter(tags=["scope-diff"])


def _latest_two_runs(db: Session, project_id: uuid.UUID) -> list[AnalysisRun]:
    return list(db.scalars(select(AnalysisRun).where(AnalysisRun.project_id == project_id).order_by(AnalysisRun.created_at.desc()).limit(2)).all())


def _normalize(s: str) -> str:
    return " ".join(s.lower().split())


def _evidence_for(req: Requirement, db: Session) -> str | None:
    from app.models.analysis import RequirementEvidence

    ev = db.scalars(select(RequirementEvidence).where(RequirementEvidence.requirement_id == req.id).limit(1)).first()
    return ev.quote if ev else None


@router.post("/projects/{project_id}/scope-diff/detect", status_code=201)
def detect_scope_diff(project_id: uuid.UUID, db: DbSession, user: CurrentUser) -> dict:
    project = require_project_permission(db, project_id, user, Permission.PROJECT_UPDATE)
    runs = _latest_two_runs(db, project_id)
    if len(runs) < 2:
        raise HTTPException(status_code=400, detail="Need at least two analysis runs to compare.")
    new_run, old_run = runs[0], runs[1]

    previous_brief = db.scalars(select(Brief).where(Brief.project_id == project_id).order_by(Brief.created_at.desc())).first()
    # previous brief before reply: second latest brief
    briefs = list(db.scalars(select(Brief).where(Brief.project_id == project_id).order_by(Brief.created_at.desc())).all())
    prev_brief = briefs[1] if len(briefs) > 1 else (briefs[0] if briefs else None)

    old_reqs = list(db.scalars(select(Requirement).where(Requirement.analysis_run_id == old_run.id)).all())
    new_reqs = list(db.scalars(select(Requirement).where(Requirement.analysis_run_id == new_run.id)).all())

    old_norm = {_normalize(r.statement): r for r in old_reqs}
    new_norm = {_normalize(r.statement): r for r in new_reqs}

    # matched (possibly modified)
    matched_old: set[str] = set()
    matched_new: set[str] = set()
    changes: list[ScopeChange] = []

    def _add(category, prev_val, new_val, req_id, evidence, conf=0.9):
        fp = hashlib.sha256(f"{project_id}:{prev_brief.id if prev_brief else ''}:{new_run.source_request_id}:{category}:{req_id}:{prev_val}:{new_val}".encode()).hexdigest()[:60]
        existing = db.scalar(select(ScopeChange).where(ScopeChange.project_id == project_id, ScopeChange.fingerprint == fp))
        if existing:
            return
        sc = ScopeChange(
            workspace_id=project.workspace_id,
            project_id=project.id,
            previous_brief_id=prev_brief.id if prev_brief else None,
            new_source_id=new_run.source_request_id,
            requirement_id=req_id,
            change_category=category,
            previous_value=prev_val,
            new_value=new_val,
            evidence=evidence,
            confidence=conf,
            fingerprint=fp,
        )
        db.add(sc)
        changes.append(sc)

    # unchanged
    for key, r in new_norm.items():
        if key in old_norm:
            if _normalize(old_norm[key].statement) == key:
                _add("unchanged", old_norm[key].statement, r.statement, r.id, _evidence_for(r, db), 1.0)

    # added
    for key, r in new_norm.items():
        if key not in old_norm:
            # modified? try fuzzy prefix match
            modified_match = None
            best_ratio = 0.0
            for ok, or_ in old_norm.items():
                if ok in matched_old:
                    continue
                import difflib
                ratio = difflib.SequenceMatcher(None, ok, key).ratio()
                if ratio > best_ratio and ratio >= 0.45 and ok != key:
                    best_ratio = ratio
                    modified_match = (ok, or_)
            if modified_match:
                ok, or_ = modified_match
                matched_old.add(ok)
                matched_new.add(key)
                # classify
                old_tokens = set(or_.statement.lower().split())
                new_tokens = set(r.statement.lower().split())
                cat = "modified"
                if new_tokens >= old_tokens and len(new_tokens) > len(old_tokens):
                    cat = "more_specific"
                elif old_tokens >= new_tokens and len(old_tokens) > len(new_tokens):
                    cat = "relaxed"
                if "not" in new_tokens.symmetric_difference(old_tokens) or "never" in new_tokens.symmetric_difference(old_tokens):
                    cat = "contradictory"
                _add(cat, or_.statement, r.statement, or_.id, _evidence_for(r, db), round(best_ratio, 3) if best_ratio else 0.8)
            else:
                _add("added", None, r.statement, r.id, _evidence_for(r, db), 0.9)

    # removed
    for key, r in old_norm.items():
        if key not in new_norm and key not in matched_old:
            _add("removed", r.statement, None, None, _evidence_for(r, db), 0.9)

    # category-level changes: deadlines, budget, features, technology, responsibilities
    if prev_brief:
        # group new requirements
        new_grouped = _group(new_reqs)
        mapping = {
            "deadline": ("deadlines", "deadline"),
            "budget": ("budget", "budget"),
            "feature": ("functional_requirements", "feature"),
            "tech_constraint": ("technical_requirements", "technology"),
            "responsibility": ("client_responsibilities", "responsibility"),
        }
        for cat, (brief_field, change_cat) in mapping.items():
            old_vals = getattr(prev_brief, brief_field) or []
            new_vals = new_grouped.get(cat, []) + (new_grouped.get("feature", []) if cat == "feature" else [])
            # compare sets
            old_set = set(old_vals)
            new_set = set(new_vals)
            if old_set != new_set:
                _add(change_cat + "_change", ", ".join(sorted(old_set)) or None, ", ".join(sorted(new_set)) or None, None, None, 0.7)

    db.commit()
    return {"created": len(changes)}


@router.get("/projects/{project_id}/scope-diff")
def list_scope_diff(project_id: uuid.UUID, db: DbSession, user: CurrentUser, status: str | None = Query(default=None)) -> dict:
    require_project_permission(db, project_id, user, Permission.PROJECT_READ)
    stmt = select(ScopeChange).where(ScopeChange.project_id == project_id)
    if status:
        stmt = stmt.where(ScopeChange.review_status == status)
    stmt = stmt.order_by(ScopeChange.detected_at.desc())
    items = list(db.scalars(stmt).all())
    return {"items": [
        {
            "id": str(c.id),
            "change_category": c.change_category,
            "previous_value": c.previous_value,
            "new_value": c.new_value,
            "evidence": c.evidence,
            "confidence": c.confidence,
            "review_status": c.review_status,
            "decided_by_id": str(c.decided_by_id) if c.decided_by_id else None,
            "decided_at": c.decided_at.isoformat() if c.decided_at else None,
            "decision_reason": c.decision_reason,
            "requirement_id": str(c.requirement_id) if c.requirement_id else None,
            "detected_at": c.detected_at.isoformat(),
        } for c in items
    ], "total": len(items)}


@router.post("/scope-changes/{change_id}/decide")
def decide_scope_change(change_id: uuid.UUID, payload: dict, db: DbSession, user: CurrentUser) -> dict:
    change = db.scalar(
        select(ScopeChange)
        .where(ScopeChange.id == change_id)
        .with_for_update()
    )
    if change is None:
        raise HTTPException(status_code=404, detail="Change not found.")
    require_project_permission(db, change.project_id, user, Permission.PROJECT_UPDATE)

    action = payload.get("action", "review")
    reason = payload.get("reason")
    if change.review_status in {"accepted", "rejected"}:
        raise HTTPException(
            status_code=409,
            detail=f"This scope change has already been {change.review_status}.",
        )

    project = require_project_permission(db, change.project_id, user, Permission.PROJECT_UPDATE)

    if action == "accept":
        # Validate evidence presence for modifications
        try:
            if change.change_category in {"modified", "added", "removed"} and not change.new_value and not change.previous_value:
                raise HTTPException(status_code=422, detail="Insufficient evidence for this change.")
            # Identify affected requirement
            req = db.get(Requirement, change.requirement_id) if change.requirement_id else None

            # Apply change
            if change.change_category == "added":
                source = db.get(ClientRequest, change.new_source_id) if change.new_source_id else None
                if source is None:
                    raise HTTPException(status_code=422, detail="New source missing.")
                # Duplicate requirement guard
                existing = db.scalar(select(Requirement).where(Requirement.project_id == project.id, Requirement.statement == (change.new_value or "")[:4000]))
                if existing is None and change.new_value:
                    from app.modules.analysis.service import create_requirement
                    new_req = create_requirement(
                        db,
                        project=project,
                        source=source,
                        user=user,
                        statement=change.new_value,
                        category="functional",
                        status=RequirementStatus.UNCLEAR.value,
                    )
                    change.requirement_id = new_req.id
            elif change.change_category == "removed":
                if req is not None:
                    from app.modules.analysis.service import archive_requirement
                    archive_requirement(db, requirement=req, user=user)
            elif change.change_category in {
                "modified",
                "more_specific",
                "relaxed",
                "contradictory",
                "deadline_change",
                "budget_change",
                "feature_change",
                "technology_change",
                "responsibility_change",
            }:
                if req is not None and change.new_value:
                    from app.modules.analysis.service import update_requirement
                    update_requirement(db, requirement=req, user=user, statement=change.new_value, note=reason)

            # Update dependencies: archive deps pointing to removed reqs
            if change.change_category == "removed" and change.requirement_id:
                from app.models.dependency import RequirementDependency
                deps = list(db.scalars(select(RequirementDependency).where(
                    (RequirementDependency.source_requirement_id == change.requirement_id) |
                    (RequirementDependency.target_requirement_id == change.requirement_id)
                )).all())
                for d in deps:
                    d.status = "archived"
                db.flush()

            # Generate new draft brief version from latest brief
            latest_brief = db.scalars(select(Brief).where(Brief.project_id == project.id).order_by(Brief.created_at.desc())).first()
            if latest_brief is not None:
                from app.modules.briefs.service import clone_brief_as_draft, refresh_validation
                draft = clone_brief_as_draft(db, latest_brief, user.id, reason=reason or "Accepted scope change")
                # Recalculate readiness on draft
                from app.modules.briefs.readiness import compute_readiness
                reqs = list(db.scalars(select(Requirement).where(Requirement.project_id == project.id, Requirement.archived_at.is_(None))).all())
                from app.models.scope import ScopeFinding
                findings = list(db.scalars(select(ScopeFinding).where(ScopeFinding.project_id == project.id)).all())
                score, breakdown = compute_readiness(db, project.id, reqs, findings)
                draft.readiness_score = score
                draft.readiness_breakdown = breakdown
                db.flush()
                from app.modules.briefs.service import record_readiness_history
                record_readiness_history(
                    db,
                    project=project,
                    brief=draft,
                    previous_score=latest_brief.readiness_score if latest_brief is not None else None,
                    previous_breakdown=latest_brief.readiness_breakdown if latest_brief is not None else None,
                    new_score=score,
                    new_breakdown=breakdown,
                    trigger="scope_change_accepted",
                    actor_user_id=user.id,
                    system_generated=False,
                    scope_change_id=change.id,
                    explanation="Scope change accepted; draft brief regenerated.",
                )

            # Audit event
            from app.modules.audit.service import record_event
            record_event(
                db,
                workspace_id=project.workspace_id,
                project_id=project.id,
                action="scope_change_accepted",
                entity_type="scope_change",
                entity_id=change.id,
                actor_user_id=user.id,
                new_value={"change_category": change.change_category, "requirement_id": str(change.requirement_id) if change.requirement_id else None},
                reason=reason,
            )

        except Exception:
            db.rollback()
            raise

        change.review_status = "accepted"
    elif action == "reject":
        change.review_status = "rejected"
    else:
        change.review_status = "review"

    change.decided_by_id = user.id
    from datetime import datetime, timezone
    change.decided_at = datetime.now(timezone.utc)
    change.decision_reason = reason
    db.commit()
    db.refresh(change)
    return {"id": str(change.id), "review_status": change.review_status}
