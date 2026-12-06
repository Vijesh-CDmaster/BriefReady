"""Regression tests for brief generation status filtering."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy.orm import Session

from app.models import (
    Brief,
    ClientRequest,
    Project,
    Requirement,
    RequirementCategory,
    RequirementStatus,
    User,
    Workspace,
)
from app.models.analysis import AnalysisRun, AnalysisStatus, AnalysisEngine, RequirementEvidence
from app.models.enums import SourceType
from app.modules.briefs.service import generate_brief
from tests.factories import make_user, make_workspace, make_project, make_client_request


CONFIRMED_SECTIONS = [
    "confirmed_deliverables",
    "functional_requirements",
    "non_functional_requirements",
    "technical_requirements",
    "design_requirements",
    "content_requirements",
    "integrations",
    "client_responsibilities",
    "deadlines",
    "budget",
    "constraints",
    "exclusions",
    "acceptance_criteria",
]


def _make_requirement(
    db: Session,
    *,
    workspace: Workspace,
    project: Project,
    source: ClientRequest,
    run: AnalysisRun,
    status: str,
    category: str,
    statement: str,
) -> Requirement:
    req = Requirement(
        workspace_id=workspace.id,
        project_id=project.id,
        analysis_run_id=run.id,
        category=category,
        statement=statement,
        status=RequirementStatus.SUGGESTED.value
        if status == RequirementStatus.CONFIRMED.value
        else status,
        is_explicit=True,
    )
    db.add(req)
    db.flush()

    if status == RequirementStatus.CONFIRMED.value:
        db.add(
            RequirementEvidence(
                requirement_id=req.id,
                workspace_id=workspace.id,
                source_request_id=source.id,
                quote=source.raw_content[:20],
                char_start=0,
                char_end=min(20, len(source.raw_content)),
                verification_status="verified",
                match_kind="exact",
                source_sha256=source.content_sha256,
                verified_at=datetime.now(timezone.utc),
            )
        )
        db.flush()
        req.status = RequirementStatus.CONFIRMED.value
        db.flush()

    return req


def _setup(db: Session):
    user = make_user(db)
    workspace = make_workspace(db, user)
    project = make_project(db, workspace, user)
    source = make_client_request(db, workspace, user, project, content="We need a site by March.")
    run = AnalysisRun(
        workspace_id=workspace.id,
        project_id=project.id,
        source_request_id=source.id,
        engine=AnalysisEngine.RULE.value,
        status=AnalysisStatus.SUCCEEDED.value,
    )
    db.add(run)
    db.flush()
    return user, workspace, project, source, run


def test_confirmed_requirements_appear(db: Session) -> None:
    user, workspace, project, source, run = _setup(db)
    _make_requirement(
        db,
        workspace=workspace,
        project=project,
        source=source,
        run=run,
        status=RequirementStatus.CONFIRMED.value,
        category=RequirementCategory.DELIVERABLE.value,
        statement="Confirmed deliverable",
    )
    brief = generate_brief(db, project=project, analysis_run_id=run.id, source=source, user_id=user.id)
    assert "Confirmed deliverable" in (brief.confirmed_deliverables or [])


def test_unconfirmed_statuses_do_not_appear_as_confirmed(db: Session) -> None:
    user, workspace, project, source, run = _setup(db)
    statuses = [
        RequirementStatus.SUGGESTED.value,
        RequirementStatus.UNCLEAR.value,
        RequirementStatus.REJECTED.value,
        RequirementStatus.TO_BE_CONFIRMED.value,
    ]
    for idx, st in enumerate(statuses):
        _make_requirement(
            db,
            workspace=workspace,
            project=project,
            source=source,
            run=run,
            status=st,
            category=RequirementCategory.DELIVERABLE.value,
            statement=f"Unconfirmed item {idx}",
        )
    brief = generate_brief(db, project=project, analysis_run_id=run.id, source=source, user_id=user.id)
    for section in CONFIRMED_SECTIONS:
        items = getattr(brief, section) or []
        for item in items:
            assert not str(item).startswith("Unconfirmed item"), (section, item)


def test_mixed_statuses_only_confirmed_enter_confirmed_sections(db: Session) -> None:
    user, workspace, project, source, run = _setup(db)
    _make_requirement(
        db,
        workspace=workspace,
        project=project,
        source=source,
        run=run,
        status=RequirementStatus.CONFIRMED.value,
        category=RequirementCategory.FUNCTIONAL.value,
        statement="Confirmed functional",
    )
    _make_requirement(
        db,
        workspace=workspace,
        project=project,
        source=source,
        run=run,
        status=RequirementStatus.SUGGESTED.value,
        category=RequirementCategory.FUNCTIONAL.value,
        statement="Suggested functional",
    )
    _make_requirement(
        db,
        workspace=workspace,
        project=project,
        source=source,
        run=run,
        status=RequirementStatus.UNCLEAR.value,
        category=RequirementCategory.FUNCTIONAL.value,
        statement="Unclear functional",
    )
    brief = generate_brief(db, project=project, analysis_run_id=run.id, source=source, user_id=user.id)
    assert "Confirmed functional" in (brief.functional_requirements or [])
    assert "Suggested functional" not in (brief.functional_requirements or [])
    assert "Unclear functional" not in (brief.functional_requirements or [])


def test_no_confirmed_requirements_yields_no_false_confirmed(db: Session) -> None:
    user, workspace, project, source, run = _setup(db)
    _make_requirement(
        db,
        workspace=workspace,
        project=project,
        source=source,
        run=run,
        status=RequirementStatus.SUGGESTED.value,
        category=RequirementCategory.DELIVERABLE.value,
        statement="Only suggested",
    )
    brief = generate_brief(db, project=project, analysis_run_id=run.id, source=source, user_id=user.id)
    for section in CONFIRMED_SECTIONS:
        assert not (getattr(brief, section) or []), section


def test_unclear_items_preserved_in_unclear_section(db: Session) -> None:
    user, workspace, project, source, run = _setup(db)
    _make_requirement(
        db,
        workspace=workspace,
        project=project,
        source=source,
        run=run,
        status=RequirementStatus.UNCLEAR.value,
        category=RequirementCategory.DELIVERABLE.value,
        statement="Unclear deliverable",
    )
    brief = generate_brief(db, project=project, analysis_run_id=run.id, source=source, user_id=user.id)
    assert "Unclear deliverable" in (brief.unclear or [])


def test_regeneration_applies_status_rules(db: Session) -> None:
    user, workspace, project, source, run = _setup(db)
    _make_requirement(
        db,
        workspace=workspace,
        project=project,
        source=source,
        run=run,
        status=RequirementStatus.SUGGESTED.value,
        category=RequirementCategory.DELIVERABLE.value,
        statement="Suggested only",
    )
    b1 = generate_brief(db, project=project, analysis_run_id=run.id, source=source, user_id=user.id)
    b2 = generate_brief(db, project=project, analysis_run_id=run.id, source=source, user_id=user.id)
    assert (b1.confirmed_deliverables or []) == (b2.confirmed_deliverables or [])
    assert "Suggested only" not in (b2.confirmed_deliverables or [])
