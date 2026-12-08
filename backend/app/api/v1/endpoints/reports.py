"""C11 reporting and analytics endpoints."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import select

from app.api.v1.deps import CurrentUser, DbSession, require_project_permission
from app.models import Project
from app.modules.reporting import service as reporting_service
from app.modules.workspaces.permissions import Permission

router = APIRouter(tags=["reports"])


def _project(db: DbSession, project_id: uuid.UUID) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    return project


def _common_report(
    db: DbSession,
    project_id: uuid.UUID,
    user: CurrentUser,
    *,
    audience: str = "internal",
    report_type: str = "executive",
    date_from: str | None = None,
    date_to: str | None = None,
    category: str | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    project = _project(db, project_id)
    require_project_permission(db, project_id, user, Permission.PROJECT_READ)
    return reporting_service.build_report(
        db,
        project,
        audience=audience,
        report_type=report_type,
        date_from=date_from,
        date_to=date_to,
        category=category,
        status=status,
    )


@router.get("/projects/{project_id}/reports")
def get_reports(
    project_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    audience: str = Query(default="internal"),
    report_type: str = Query(default="executive", alias="report_type"),
    report: str | None = Query(default=None),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    category: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> dict[str, Any]:
    chosen_type = report or report_type
    return _common_report(
        db,
        project_id,
        user,
        audience=audience,
        report_type=chosen_type,
        date_from=date_from,
        date_to=date_to,
        category=category,
        status=status,
    )


@router.get("/projects/{project_id}/reports/analytics")
def get_reports_analytics(
    project_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    audience: str = Query(default="internal"),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    category: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> dict[str, Any]:
    return _common_report(
        db,
        project_id,
        user,
        audience=audience,
        report_type="executive",
        date_from=date_from,
        date_to=date_to,
        category=category,
        status=status,
    )


@router.get("/projects/{project_id}/reports/export")
def export_reports(
    project_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    format: str = Query(default="csv"),
    report_type: str = Query(default="executive", alias="report_type"),
    report: str | None = Query(default=None),
    audience: str = Query(default="internal"),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    category: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> Response:
    chosen_type = report or report_type
    report_data = _common_report(
        db,
        project_id,
        user,
        audience=audience,
        report_type=chosen_type,
        date_from=date_from,
        date_to=date_to,
        category=category,
        status=status,
    )
    fmt = format.lower()
    if fmt == "pdf":
        content = reporting_service.render_pdf(report_data)
        media = "application/pdf"
        ext = "pdf"
    elif fmt in {"xlsx", "excel"}:
        content = reporting_service.render_xlsx(report_data)
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ext = "xlsx"
    else:
        content = reporting_service.render_csv(report_data).encode("utf-8")
        media = "text/csv"
        ext = "csv"
    filename = f"project-report-{project_id}.{ext}"
    headers = {"Content-Disposition": f'attachment; filename="{filename}"'}
    return Response(content=content, media_type=media, headers=headers)


@router.get("/projects/{project_id}/reports/download")
def download_reports(
    project_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    format: str = Query(default="csv"),
    report_type: str = Query(default="executive", alias="report_type"),
    report: str | None = Query(default=None),
    audience: str = Query(default="internal"),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    category: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> Response:
    return export_reports(
        project_id=project_id,
        db=db,
        user=user,
        format=format,
        report_type=report_type,
        report=report,
        audience=audience,
        date_from=date_from,
        date_to=date_to,
        category=category,
        status=status,
    )


# Alias style used by some clients/tests.
@router.get("/projects/{project_id}/report")
def get_report_alias(
    project_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    audience: str = Query(default="internal"),
    report_type: str = Query(default="executive", alias="report_type"),
    report: str | None = Query(default=None),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    category: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> dict[str, Any]:
    chosen_type = report or report_type
    return _common_report(
        db,
        project_id,
        user,
        audience=audience,
        report_type=chosen_type,
        date_from=date_from,
        date_to=date_to,
        category=category,
        status=status,
    )
