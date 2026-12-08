"""C11: intelligent reporting and analytics."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.csrf import CSRF_COOKIE_NAME, CSRF_HEADER_NAME
from tests.test_risk_intelligence import _register, _csrf, _setup


def _bare_project(client: TestClient) -> dict:
    payload = _register(client)
    workspace_id = payload["workspace"]["id"]
    headers = _csrf(client, payload["csrf_token"])
    project = client.post(
        f"/api/v1/workspaces/{workspace_id}/projects",
        json={"name": "Bare", "project_type": "website"},
        headers=headers,
    )
    assert project.status_code == 201, project.text
    return {
        "user_id": payload["user"]["id"],
        "workspace_id": workspace_id,
        "project_id": project.json()["id"],
        "headers": headers,
    }


def test_report_generation_and_aggregations(api_client: TestClient, db: Session) -> None:
    ctx = _setup(api_client, db)
    report = api_client.get(
        f"/api/v1/projects/{ctx['project_id']}/reports", headers=ctx["headers"]
    )
    assert report.status_code == 200, report.text
    body = report.json()
    assert body["project_id"] == ctx["project_id"]
    assert body["generated_at"]
    assert "executive_summary" in body
    assert "requirement_analytics" in body
    assert body["requirement_analytics"]["total"] >= 1
    assert "by_status" in body["requirement_analytics"]
    assert "evidence_traceability" in body


def test_empty_project_report(api_client: TestClient, db: Session) -> None:
    ctx = _bare_project(api_client)
    report = api_client.get(
        f"/api/v1/projects/{ctx['project_id']}/reports", headers=ctx["headers"]
    )
    assert report.status_code == 200, report.text
    body = report.json()
    assert body["requirement_analytics"]["total"] == 0
    assert body["risk_analytics"]["total"] == 0
    assert body["change_analytics"]["total"] == 0
    assert body["clarification_analytics"]["total"] == 0
    assert body["evidence_traceability"] == []


def test_date_range_filters(api_client: TestClient, db: Session) -> None:
    ctx = _setup(api_client, db)
    report = api_client.get(
        f"/api/v1/projects/{ctx['project_id']}/reports",
        params={"date_from": "2099-01-01T00:00:00Z", "date_to": "2099-12-31T00:00:00Z"},
        headers=ctx["headers"],
    )
    assert report.status_code == 200, report.text
    body = report.json()
    assert body["requirement_analytics"]["total"] == 0


def test_client_report_excludes_internal_details(api_client: TestClient, db: Session) -> None:
    ctx = _setup(api_client, db)
    internal = api_client.get(
        f"/api/v1/projects/{ctx['project_id']}/reports",
        params={"audience": "internal"},
        headers=ctx["headers"],
    ).json()
    client = api_client.get(
        f"/api/v1/projects/{ctx['project_id']}/reports",
        params={"audience": "client"},
        headers=ctx["headers"],
    ).json()
    assert "monitoring_activity" not in (client.get("health_analytics") or {})
    assert "statement_classification" not in (client.get("executive_summary") or {})


def test_exports(api_client: TestClient, db: Session) -> None:
    ctx = _setup(api_client, db)
    for fmt, media in (
        ("csv", "text/csv"),
        ("xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        ("pdf", "application/pdf"),
    ):
        response = api_client.get(
            f"/api/v1/projects/{ctx['project_id']}/reports/export",
            params={"format": fmt},
            headers=ctx["headers"],
        )
        assert response.status_code == 200, response.text
        assert media in response.headers.get("content-type", "")
        assert "attachment" in response.headers.get("content-disposition", "")


def test_permissions(api_client: TestClient, db: Session) -> None:
    ctx = _setup(api_client, db)
    api_client.cookies.clear()
    other = _register(api_client)
    other_headers = _csrf(api_client, other["csrf_token"])
    assert api_client.get(
        f"/api/v1/projects/{ctx['project_id']}/reports", headers=other_headers
    ).status_code in {403, 404}
    assert api_client.get(
        f"/api/v1/projects/{ctx['project_id']}/reports/export",
        params={"format": "csv"},
        headers=other_headers,
    ).status_code in {403, 404}
