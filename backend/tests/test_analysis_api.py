"""End-to-end analysis flow: extract, verify, classify, persist."""

from __future__ import annotations

from dataclasses import dataclass

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.csrf import CSRF_HEADER_NAME
from app.models import (
    AnalysisRun,
    AuditEvent,
    Requirement,
    RequirementEvidence,
    UnverifiedRequirementError,
)
from app.models.enums import RequirementStatus

RAW_TEXT = (
    "Hi, we need a modern bakery website with online payment. "
    "Delivery by March."
)


@dataclass
class Fixture:
    workspace_id: str
    project_id: str
    source_id: str
    csrf: str

    def headers(self) -> dict[str, str]:
        return {CSRF_HEADER_NAME: self.csrf}


def _project_with_source(client: TestClient) -> Fixture:
    registered = client.post(
        "/api/v1/auth/register",
        json={
            "email": "owner@example.com",
            "password": "correct horse battery",
            "display_name": "Vijesh",
        },
    )
    assert registered.status_code == 201, registered.text
    payload = registered.json()
    token = payload["csrf_token"]

    project = client.post(
        f"/api/v1/workspaces/{payload['workspace']['id']}/projects",
        json={"name": "Bakery website", "project_type": "website"},
        headers={CSRF_HEADER_NAME: token},
    )
    assert project.status_code == 201, project.text
    project_id = project.json()["id"]

    source = client.post(
        f"/api/v1/projects/{project_id}/sources",
        json={"raw_text": RAW_TEXT},
        headers={CSRF_HEADER_NAME: token},
    )
    assert source.status_code == 201, source.text
    return Fixture(payload["workspace"]["id"], project_id, source.json()["id"], token)


def _analyse(client: TestClient, fixture: Fixture) -> dict:
    response = client.post(
        f"/api/v1/projects/{fixture.project_id}/analysis",
        json={"source_id": fixture.source_id},
        headers=fixture.headers(),
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_analysis_returns_requirements_with_verified_quotes(
    api_client: TestClient,
) -> None:
    fixture = _project_with_source(api_client)

    payload = _analyse(api_client, fixture)

    assert payload["engine"] == "rule"
    assert payload["ai_available"] is False
    assert payload["status"] == "succeeded"
    assert payload["notice"] == "Limited analysis mode: AI extraction unavailable."
    assert payload["requirements"], "the explicit request must be extracted"
    assert payload["requirement_count"] == len(payload["requirements"])

    for requirement in payload["requirements"]:
        assert requirement["status"] in {s.value for s in RequirementStatus}
        evidence = requirement["evidence"]
        if not evidence:
            assert requirement["status"] != RequirementStatus.CONFIRMED.value
            continue
        entry = evidence[0]
        assert entry["source_id"] == fixture.source_id
        if entry["verification_status"] == "verified":
            assert RAW_TEXT[entry["char_start"] : entry["char_end"]] == entry["quote"]
        if requirement["status"] == RequirementStatus.CONFIRMED.value:
            assert entry["verification_status"] == "verified"


def test_analysis_persists_and_is_listed_and_readable(
    api_client: TestClient, db: Session
) -> None:
    fixture = _project_with_source(api_client)
    payload = _analyse(api_client, fixture)

    listed = api_client.get(f"/api/v1/projects/{fixture.project_id}/analysis")
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["id"] == payload["id"]

    detail = api_client.get(f"/api/v1/analysis/{payload['id']}")
    assert detail.status_code == 200
    assert len(detail.json()["requirements"]) == len(payload["requirements"])

    assert db.scalar(select(func.count()).select_from(Requirement)) > 0
    assert db.scalar(select(func.count()).select_from(RequirementEvidence)) > 0
    audited = db.scalar(
        select(func.count())
        .select_from(AuditEvent)
        .where(AuditEvent.entity_type == "analysis_run")
    )
    assert audited == 1

    run = db.scalar(select(AnalysisRun))
    assert run is not None and run.engine == "rule"


def test_reverify_keeps_verified_evidence(api_client: TestClient) -> None:
    fixture = _project_with_source(api_client)
    payload = _analyse(api_client, fixture)
    requirement_id = payload["requirements"][0]["id"]
    requirement_version = payload["requirements"][0]["version"]

    verified = api_client.post(
        f"/api/v1/requirements/{requirement_id}/verify?version={requirement_version}",
        headers=fixture.headers(),
    )
    assert verified.status_code == 200, verified.text
    body = verified.json()
    assert body["evidence"], "evidence must still be attached"
    assert body["evidence"][0]["verification_status"] in {"verified", "interpretive"}


def test_confirmed_is_impossible_without_verified_evidence(
    api_client: TestClient, db: Session
) -> None:
    fixture = _project_with_source(api_client)
    _analyse(api_client, fixture)

    requirement = db.scalar(select(Requirement).limit(1))
    assert requirement is not None
    for evidence in db.scalars(
        select(RequirementEvidence).where(
            RequirementEvidence.requirement_id == requirement.id
        )
    ).all():
        db.delete(evidence)
    db.flush()

    requirement.status = RequirementStatus.CONFIRMED.value
    with pytest.raises(UnverifiedRequirementError):
        db.flush()
    db.rollback()


def test_foreign_analysis_is_not_readable(api_client: TestClient) -> None:
    fixture = _project_with_source(api_client)
    analysis_id = _analyse(api_client, fixture)["id"]

    assert api_client.get(f"/api/v1/analysis/{analysis_id}").status_code == 200

    other = TestClient(api_client.app)  # type: ignore[attr-defined]
    registered = other.post(
        "/api/v1/auth/register",
        json={
            "email": "other@example.com",
            "password": "correct horse battery",
            "display_name": "Other",
        },
    )
    assert registered.status_code == 201, registered.text

    response = other.get(f"/api/v1/analysis/{analysis_id}")
    assert response.status_code in {403, 404}
