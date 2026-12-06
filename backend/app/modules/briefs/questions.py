"""Generate client clarification questions from findings and unclear requirements."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.models import ClarificationQuestion, Project, Requirement
from app.models.scope import ScopeFinding


def generate_questions(
    db: Session,
    *,
    project: Project,
    analysis_run_id: uuid.UUID | None,
) -> list[ClarificationQuestion]:
    requirements = list(
        db.scalars(
            __import__("sqlalchemy").select(Requirement).where(Requirement.project_id == project.id)
        ).all()
    )
    findings = list(
        db.scalars(
            __import__("sqlalchemy").select(ScopeFinding).where(ScopeFinding.project_id == project.id)
        ).all()
    )

    created: list[ClarificationQuestion] = []
    # unclear requirements → questions
    for req in requirements:
        if req.status in {"unclear", "missing", "conflicting", "to_be_confirmed"}:
            q = ClarificationQuestion(
                workspace_id=project.workspace_id,
                project_id=project.id,
                analysis_run_id=analysis_run_id,
                question=f"Please clarify: {req.statement}",
                priority="high" if req.status == "conflicting" else "medium",
                answer_options=["Yes", "No", "Partially", "Not applicable"],
                status="open",
            )
            db.add(q)
            created.append(q)

    # findings → questions
    for f in findings:
        if f.status == "open":
            q = ClarificationQuestion(
                workspace_id=project.workspace_id,
                project_id=project.id,
                analysis_run_id=analysis_run_id,
                finding_id=f.id,
                question=f"{f.title}: {f.detail}",
                priority=f.priority if f.priority in {"blocker", "high", "medium", "low"} else "medium",
                answer_options=["Confirm", "Reject", "Needs more detail"],
                status="open",
            )
            db.add(q)
            created.append(q)

    db.flush()
    return created
