"""Build and persist a structured brief from an analysis run."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.models import Brief, ClientRequest, Project, Requirement
from app.models.enums import RequirementStatus
from app.models.scope import ScopeFinding


def _rows(db: Session, project_id: uuid.UUID) -> list[Requirement]:
    return list(
        db.scalars(
            __import__("sqlalchemy").select(Requirement).where(Requirement.project_id == project_id)
        ).all()
    )


def _group(requirements: list[Requirement]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for req in requirements:
        # Only confirmed requirements may populate the confirmed sections of a
        # brief; every other status stays in its review/unresolved section.
        if req.status != RequirementStatus.CONFIRMED.value:
            continue
        out.setdefault(req.category, []).append(req.statement)
    return out


def generate_brief(
    db: Session,
    *,
    project: Project,
    analysis_run_id: uuid.UUID | None,
    source: ClientRequest,
    user_id: uuid.UUID | None,
) -> Brief:
    requirements = _rows(db, project.id)
    grouped = _group(requirements)
    findings = list(
        db.scalars(
            __import__("sqlalchemy").select(ScopeFinding).where(ScopeFinding.project_id == project.id)
        ).all()
    )

    def _cat(name: str) -> list[str]:
        return grouped.get(name, [])

    brief = Brief(
        workspace_id=project.workspace_id,
        project_id=project.id,
        analysis_run_id=analysis_run_id,
        title=f"{project.name} — Brief",
        overview=source.raw_content[:500] if source.raw_content else None,
        business_objective="\n".join(_cat("objective")),
        target_users=None,
        confirmed_deliverables=_cat("deliverable"),
        functional_requirements=_cat("functional") + _cat("feature"),
        non_functional_requirements=_cat("non_functional"),
        technical_requirements=_cat("tech_constraint") + _cat("integration"),
        design_requirements=_cat("design_preference"),
        content_requirements=_cat("content_asset"),
        integrations=_cat("integration"),
        client_responsibilities=_cat("responsibility"),
        developer_responsibilities=[],
        deadlines=_cat("deadline"),
        budget=_cat("budget"),
        constraints=_cat("tech_constraint"),
        exclusions=_cat("exclusion"),
        unclear=[r.statement for r in requirements if r.status == "unclear"],
        missing=[r.statement for r in requirements if r.status == "missing"],
        conflicts=[r.statement for r in requirements if r.status == "conflicting"],
        acceptance_criteria=_cat("acceptance_criteria"),
        definition_of_done=[],
        pending_approvals=[f.title for f in findings if f.status == "open"],
        deliverables_checklist=[{"title": s, "done": False} for s in _cat("deliverable")],
        readiness_score=_readiness(requirements, findings),
        status="draft",
        created_by_id=user_id,
    )
    db.add(brief)
    db.flush()
    return brief


def _readiness(requirements, findings) -> int:
    total = len(requirements) or 1
    confirmed = sum(1 for r in requirements if r.status in {"confirmed", "approved"})
    open_findings = sum(1 for f in findings if f.status == "open")
    score = int(100 * confirmed / total) - (open_findings * 5)
    return max(0, min(100, score))


def render_markdown(brief: Brief) -> str:
    def _section(title: str, body) -> str:
        if not body:
            return ""
        if isinstance(body, list):
            items = "\n".join(f"- {x}" for x in body)
        else:
            items = str(body)
        return f"## {title}\n\n{items}\n\n"

    parts = [f"# {brief.title}\n\n"]
    parts.append(_section("Overview", brief.overview))
    parts.append(_section("Business objective", brief.business_objective))
    parts.append(_section("Target users", brief.target_users))
    parts.append(_section("Confirmed deliverables", brief.confirmed_deliverables))
    parts.append(_section("Functional requirements", brief.functional_requirements))
    parts.append(_section("Non-functional requirements", brief.non_functional_requirements))
    parts.append(_section("Technical requirements", brief.technical_requirements))
    parts.append(_section("Design requirements", brief.design_requirements))
    parts.append(_section("Content requirements", brief.content_requirements))
    parts.append(_section("Integrations", brief.integrations))
    parts.append(_section("Client responsibilities", brief.client_responsibilities))
    parts.append(_section("Developer responsibilities", brief.developer_responsibilities))
    parts.append(_section("Deadlines", brief.deadlines))
    parts.append(_section("Budget", brief.budget))
    parts.append(_section("Constraints", brief.constraints))
    parts.append(_section("Exclusions", brief.exclusions))
    parts.append(_section("Unclear", brief.unclear))
    parts.append(_section("Missing", brief.missing))
    parts.append(_section("Conflicts", brief.conflicts))
    parts.append(_section("Acceptance criteria", brief.acceptance_criteria))
    parts.append(_section("Definition of done", brief.definition_of_done))
    parts.append(_section("Pending approvals", brief.pending_approvals))
    if brief.deliverables_checklist:
        parts.append("## Deliverables checklist\n\n")
        for item in brief.deliverables_checklist:
            mark = "x" if item.get("done") else " "
            parts.append(f"- [{mark}] {item.get('title')}\n")
        parts.append("\n")
    parts.append(f"**Readiness score:** {brief.readiness_score or 0}/100\n")
    return "".join(parts)


def render_csv(brief: Brief) -> str:
    import csv
    import io

    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["section", "item"])
    sections = [
        ("confirmed_deliverables", brief.confirmed_deliverables),
        ("functional_requirements", brief.functional_requirements),
        ("non_functional_requirements", brief.non_functional_requirements),
        ("technical_requirements", brief.technical_requirements),
        ("design_requirements", brief.design_requirements),
        ("content_requirements", brief.content_requirements),
        ("integrations", brief.integrations),
        ("client_responsibilities", brief.client_responsibilities),
        ("developer_responsibilities", brief.developer_responsibilities),
        ("deadlines", brief.deadlines),
        ("budget", brief.budget),
        ("constraints", brief.constraints),
        ("exclusions", brief.exclusions),
        ("unclear", brief.unclear),
        ("missing", brief.missing),
        ("conflicts", brief.conflicts),
        ("acceptance_criteria", brief.acceptance_criteria),
        ("definition_of_done", brief.definition_of_done),
        ("pending_approvals", brief.pending_approvals),
    ]
    for name, items in sections:
        if items:
            for item in items:
                w.writerow([name, item])
    return buf.getvalue()
