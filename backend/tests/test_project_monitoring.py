"""C10: project monitoring, health and alerts."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.csrf import CSRF_COOKIE_NAME, CSRF_HEADER_NAME
from app.models import (
    AnalysisRun,
    AuditEvent,
    Brief,
    MonitoringAlert,
    ProjectHealthSnapshot,
)
from app.models.risk import RiskRecord
from tests.test_risk_intelligence import _register, _csrf, _setup, _requirement, _detect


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
        "db": None,
    }


def _evaluate(client: TestClient, ctx: dict, trigger: str = "manual") -> dict:
    response = client.post(
        f"/api/v1/projects/{ctx['project_id']}/monitoring/evaluate",
        json={"trigger": trigger},
        headers=ctx["headers"],
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_on_demand_evaluation_creates_snapshot(
    api_client: TestClient, db: Session
) -> None:
    ctx = _setup(api_client, db)
    ctx["db"] = db
    overview = _evaluate(api_client, ctx)
    snapshot = overview["snapshot"]
    assert snapshot is not None
    assert snapshot["overall_status"] in {"healthy", "attention_required", "critical"}
    assert snapshot["data_freshness"] == "fresh"
    assert snapshot["trigger"] == "manual"
    assert snapshot["evaluated_at"]
    assert len(snapshot["dimensions"]) >= 8
    assert overview["active_alert_count"] == snapshot["alert_count"]

    stored = db.scalars(
        select(ProjectHealthSnapshot).where(
            ProjectHealthSnapshot.project_id == uuid.UUID(str(ctx["project_id"]))
        )
    ).all()
    assert len(stored) == 1


def test_missing_data_is_reported(api_client: TestClient, db: Session) -> None:
    ctx = _bare_project(api_client)
    ctx["db"] = db
    overview = _evaluate(api_client, ctx)
    snapshot = overview["snapshot"]
    assert snapshot is not None
    keys = {item["key"] for item in snapshot["dimensions"]}
    assert "requirements" in keys
    assert "brief" in keys
    assert "evidence" in keys
    assert any("No requirements" in " ".join(item["reasons"]) for item in snapshot["dimensions"])
    assert any("No brief" in " ".join(item["reasons"]) for item in snapshot["dimensions"])


def test_health_dimensions_and_score(api_client: TestClient, db: Session) -> None:
    ctx = _setup(api_client, db)
    ctx["db"] = db
    overview = _evaluate(api_client, ctx)
    snapshot = overview["snapshot"]
    assert snapshot is not None
    assert snapshot["score"] is None or 0 <= snapshot["score"] <= 100
    for dimension in snapshot["dimensions"]:
        assert dimension["label"]
        assert dimension["weight"] > 0
        assert isinstance(dimension["reasons"], list)
        if dimension["score"] is not None:
            assert 0 <= dimension["score"] <= 100


def test_alert_generation_for_risk(api_client: TestClient, db: Session) -> None:
    ctx = _setup(api_client, db)
    ctx["db"] = db
    _requirement(ctx, statement="Make it modern", status="unclear")
    _detect(api_client, ctx)
    overview = _evaluate(api_client, ctx)
    assert overview["active_alert_count"] >= 1
    alert_types = {item["alert_type"] for item in overview["alerts"]}
    assert "risk_exposure" in alert_types or "requirement_quality" in alert_types
    assert all(item["title"] and item["description"] and item["severity"] for item in overview["alerts"])
    assert all(item["reason"] and item["recommended_action"] and item["created_at"] for item in overview["alerts"])


def test_alert_deduplication(api_client: TestClient, db: Session) -> None:
    ctx = _setup(api_client, db)
    ctx["db"] = db
    _requirement(ctx, statement="Make it modern", status="unclear")
    _detect(api_client, ctx)
    first = _evaluate(api_client, ctx)
    first_keys = {item["alert_key"] for item in first["alerts"]}
    second = _evaluate(api_client, ctx)
    second_keys = {item["alert_key"] for item in second["alerts"]}
    assert first_keys == second_keys
    stored = db.scalars(
        select(MonitoringAlert).where(
            MonitoringAlert.project_id == uuid.UUID(str(ctx["project_id"]))
        )
    ).all()
    assert len({item.alert_key for item in stored}) == len(stored)


def test_alert_acknowledge_resolve_reopen(api_client: TestClient, db: Session) -> None:
    ctx = _setup(api_client, db)
    ctx["db"] = db
    _requirement(ctx, statement="Make it modern", status="unclear")
    _detect(api_client, ctx)
    overview = _evaluate(api_client, ctx)
    alert_id = overview["alerts"][0]["id"]

    ack = api_client.post(
        f"/api/v1/monitoring/alerts/{alert_id}/acknowledge", headers=ctx["headers"]
    )
    assert ack.status_code == 200, ack.text
    assert ack.json()["status"] == "acknowledged"

    resolved = api_client.post(
        f"/api/v1/monitoring/alerts/{alert_id}/resolve",
        json={"reason": "Reviewed and accepted for now."},
        headers=ctx["headers"],
    )
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["status"] == "resolved"

    reopened = api_client.post(
        f"/api/v1/monitoring/alerts/{alert_id}/reopen",
        json={"reason": "The issue has returned."},
        headers=ctx["headers"],
    )
    assert reopened.status_code == 200, reopened.text
    assert reopened.json()["status"] == "reopened"

    invalid = api_client.post(
        f"/api/v1/monitoring/alerts/{alert_id}/acknowledge", headers=ctx["headers"]
    )
    assert invalid.status_code == 409


def test_alert_resolution_requires_reason(api_client: TestClient, db: Session) -> None:
    ctx = _setup(api_client, db)
    ctx["db"] = db
    _requirement(ctx, statement="Make it modern", status="unclear")
    _detect(api_client, ctx)
    overview = _evaluate(api_client, ctx)
    alert_id = overview["alerts"][0]["id"]
    response = api_client.post(
        f"/api/v1/monitoring/alerts/{alert_id}/resolve",
        json={"reason": ""},
        headers=ctx["headers"],
    )
    assert response.status_code == 422


def test_event_triggered_evaluation(api_client: TestClient, db: Session) -> None:
    ctx = _setup(api_client, db)
    ctx["db"] = db
    first = _evaluate(api_client, ctx, trigger="event")
    assert first["snapshot"]["trigger"] == "event"
    _requirement(ctx, statement="Another unclear item", status="unclear")
    second = _evaluate(api_client, ctx, trigger="event")
    assert second["snapshot"]["trigger"] == "event"
    assert len(second["history"]) >= len(first["history"])


def test_history_and_trend_accuracy(api_client: TestClient, db: Session) -> None:
    ctx = _setup(api_client, db)
    ctx["db"] = db
    _evaluate(api_client, ctx)
    _requirement(ctx, statement="Make it modern", status="unclear")
    _evaluate(api_client, ctx)
    history = api_client.get(
        f"/api/v1/projects/{ctx['project_id']}/monitoring/history", headers=ctx["headers"]
    )
    assert history.status_code == 200
    assert len(history.json()["items"]) == 2
    overview = api_client.get(
        f"/api/v1/projects/{ctx['project_id']}/monitoring", headers=ctx["headers"]
    )
    assert overview.status_code == 200
    assert len(overview.json()["trend"]) == 2
    assert len(overview.json()["activity"]) >= 1


def test_permissions_and_isolation(api_client: TestClient, db: Session) -> None:
    ctx = _setup(api_client, db)
    ctx["db"] = db
    _evaluate(api_client, ctx)
    alert_id = None
    overview = _evaluate(api_client, ctx)
    if overview["alerts"]:
        alert_id = overview["alerts"][0]["id"]

    other_project = api_client.post(
        f"/api/v1/workspaces/{ctx['workspace_id']}/projects",
        json={"name": "Other", "project_type": "website"},
        headers=ctx["headers"],
    )
    assert other_project.status_code == 201

    api_client.cookies.clear()
    other = _register(api_client)
    other_headers = _csrf(api_client, other["csrf_token"])
    assert api_client.get(
        f"/api/v1/projects/{ctx['project_id']}/monitoring", headers=other_headers
    ).status_code in {403, 404}
    assert api_client.post(
        f"/api/v1/projects/{ctx['project_id']}/monitoring/evaluate",
        json={"trigger": "manual"},
        headers=other_headers,
    ).status_code in {403, 404}
    if alert_id:
        assert api_client.post(
            f"/api/v1/monitoring/alerts/{alert_id}/acknowledge", headers=other_headers
        ).status_code in {403, 404}


def test_audit_events_recorded(api_client: TestClient, db: Session) -> None:
    ctx = _setup(api_client, db)
    ctx["db"] = db
    _evaluate(api_client, ctx)
    actions = {
        event.action
        for event in db.scalars(
            select(AuditEvent).where(
                AuditEvent.project_id == uuid.UUID(str(ctx["project_id"]))
            )
        ).all()
    }
    assert "monitoring_evaluated" in actions


def test_c10_leaves_c5_c9_working(api_client: TestClient, db: Session) -> None:
    ctx = _setup(api_client, db)
    ctx["db"] = db
    validated = api_client.post(
        f"/api/v1/briefs/{ctx['brief_id']}/validate", headers=ctx["headers"]
    )
    assert validated.status_code == 200
    changes = api_client.get(
        f"/api/v1/projects/{ctx['project_id']}/changes", headers=ctx["headers"]
    )
    assert changes.status_code == 200
    questions = api_client.post(
        f"/api/v1/projects/{ctx['project_id']}/clarifications/generate",
        headers=ctx["headers"],
    )
    assert questions.status_code == 201
    risks = api_client.post(
        f"/api/v1/projects/{ctx['project_id']}/risks/detect", headers=ctx["headers"]
    )
    assert risks.status_code == 200
    monitoring = api_client.get(
        f"/api/v1/projects/{ctx['project_id']}/monitoring", headers=ctx["headers"]
    )
    assert monitoring.status_code == 200
