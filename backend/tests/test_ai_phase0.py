"""Phase 0 foundation tests.

Phase 0 is rules-only. These tests pin the guarantees that matter for later
phases: ML is unavailable, rules classification still works, the endpoint
authorises through project membership, and the route writes nothing.

They reuse the ``api_client``/``db`` fixtures from ``conftest.py`` without
modifying it, and the real auth endpoints for sign-in.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.ai import CLASSIFIER_UNAVAILABLE_REASON, ML_CLASSIFIER_AVAILABLE
from app.ai.classifier import classify_with_rules
from app.core.csrf import CSRF_HEADER_NAME
from app.core.security import hash_password
from app.models.enums import ProjectType
from app.models.project import Project
from app.modules.projects.detection import detect_project_type
from app.schemas.classification import ClassificationResponse
from tests.factories import (
    add_member,
    make_client_request,
    make_project,
    make_user,
    make_workspace,
)

PASSWORD = "correct-horse-battery-1"


def _sign_up(client: TestClient, email: str) -> dict:
    """Register a user (auto-creates a workspace and signs them in)."""
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": PASSWORD, "display_name": "Phase0"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _login(client: TestClient, email: str) -> dict:
    """Sign in an existing user created via ``make_user``."""
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_ai_flags_are_constant() -> None:
    """The ML classifier is unavailable while rules classification still works."""
    assert ML_CLASSIFIER_AVAILABLE is False
    assert CLASSIFIER_UNAVAILABLE_REASON == "No trained classification model is configured"


def test_classify_with_rules_matches_detector_exactly() -> None:
    """The Phase 0 wrapper must not duplicate or alter detector logic."""
    text = "We need a landing page with a contact form and a blog."
    direct = detect_project_type(text)
    wrapped = classify_with_rules(text)

    assert wrapped.project_type == direct.project_type
    assert wrapped.project_mode == direct.project_mode
    assert wrapped.confidence == direct.confidence
    assert wrapped.matched_signals == direct.matched_signals
    assert wrapped.runner_up == direct.runner_up
    assert wrapped.runner_up_score == direct.runner_up_score
    assert wrapped.requires_approval is True


def test_classify_with_rules_falls_back_to_general() -> None:
    """Unclassifiable text still returns the documented general fallback."""
    result = classify_with_rules("zzz qqq xyzzy")
    assert result.project_type == ProjectType.GENERAL
    assert result.confidence == 0.0
    assert result.runner_up is None
    assert result.runner_up_score == 0.0


def test_analysis_response_shape() -> None:
    """The response separates rules success from ML availability."""
    result = classify_with_rules("Build a booking API for a clinic.")
    payload = ClassificationResponse(status="rules_only", ml_available=False, result=result)
    assert payload.status == "rules_only"
    assert payload.ml_available is False
    assert payload.requires_approval is True


def test_analysis_endpoint_denies_foreign_project(api_client: TestClient, db: Session) -> None:
    """A member of another workspace gets 404, not the rules result."""
    owner = make_user(db, email="owner-two@example.com")
    other = make_workspace(db, owner, name="Other", slug="other")
    foreign = make_project(db, other, owner, name="Foreign")
    db.commit()

    api_client.cookies.clear()
    payload = _sign_up(api_client, "outsider@example.com")
    response = api_client.post(
        f"/api/v1/projects/{foreign.id}/classification",
        json={"text": "Anything at all."},
        headers={CSRF_HEADER_NAME: payload["csrf_token"]},
    )

    assert response.status_code == 404
    assert response.json()["code"] == "PROJECT_NOT_FOUND"


def test_analysis_endpoint_allows_project_member_and_returns_rules(
    api_client: TestClient, db: Session
) -> None:
    """A workspace owner receives a 200 rules answer identical to the detector."""
    owner = make_user(db, email="owner-three@example.com")
    owner.password_hash = hash_password(PASSWORD)
    workspace = make_workspace(db, owner)
    project = make_project(db, workspace, owner, project_type=ProjectType.WEBSITE)
    add_member(db, workspace, owner, role="owner")
    db.commit()

    api_client.cookies.clear()
    payload = _login(api_client, "owner-three@example.com")

    text = "A brochure website for a bakery."
    response = api_client.post(
        f"/api/v1/projects/{project.id}/classification",
        json={"text": text},
        headers={CSRF_HEADER_NAME: payload["csrf_token"]},
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["status"] == "rules_only"
    assert payload["ml_available"] is False
    assert payload["requires_approval"] is True

    expected = detect_project_type(text)
    assert payload["result"]["project_type"] == expected.project_type.value
    assert payload["result"]["confidence"] == expected.confidence
    assert payload["result"]["project_mode"] == expected.project_mode
    assert payload["result"]["matched_signals"] == list(expected.matched_signals)


def test_analysis_endpoint_is_read_only(api_client: TestClient, db: Session) -> None:
    """The route must not create, update or delete any row."""
    owner = make_user(db, email="owner-readonly@example.com")
    owner.password_hash = hash_password(PASSWORD)
    workspace = make_workspace(db, owner)
    project = make_project(db, workspace, owner)
    request = make_client_request(
        db, workspace, owner, project, content="Immutable evidence stays put."
    )
    add_member(db, workspace, owner, role="owner")
    db.commit()

    before = {
        "raw": request.raw_content,
        "sha": request.content_sha256,
        "project_type": project.project_type,
        "status": project.status,
    }

    api_client.cookies.clear()
    payload = _login(api_client, "owner-readonly@example.com")
    response = api_client.post(
        f"/api/v1/projects/{project.id}/classification",
        json={"text": "A mobile app for tracking runs."},
        headers={CSRF_HEADER_NAME: payload["csrf_token"]},
    )

    assert response.status_code == 200, response.text

    db.expire_all()
    stored_request = db.get(type(request), request.id)
    stored_project = db.get(Project, project.id)
    assert stored_request is not None
    assert stored_request.raw_content == before["raw"]
    assert stored_request.content_sha256 == before["sha"]
    assert stored_project.project_type == before["project_type"]
    assert stored_project.status == before["status"]


def test_analysis_endpoint_requires_project_read(
    api_client: TestClient, db: Session
) -> None:
    """A non-member cannot read the project's analysis."""
    owner = make_user(db, email="owner-guard@example.com")
    workspace = make_workspace(db, owner)
    project = make_project(db, workspace, owner)
    db.commit()

    api_client.cookies.clear()
    payload = _sign_up(api_client, "stranger@example.com")
    response = api_client.post(
        f"/api/v1/projects/{project.id}/classification",
        json={"text": "Should be denied."},
        headers={CSRF_HEADER_NAME: payload["csrf_token"]},
    )

    assert response.status_code == 404


@pytest.mark.parametrize("text", ["", "   "])
def test_analysis_endpoint_rejects_blank_text(
    api_client: TestClient, db: Session, text: str
) -> None:
    """Blank text is a 422 validation error, not a 500."""
    owner = make_user(db, email="owner-blank@example.com")
    owner.password_hash = hash_password(PASSWORD)
    workspace = make_workspace(db, owner)
    project = make_project(db, workspace, owner)
    add_member(db, workspace, owner, role="owner")
    db.commit()

    api_client.cookies.clear()
    payload = _login(api_client, "owner-blank@example.com")
    response = api_client.post(
        f"/api/v1/projects/{project.id}/classification",
        json={"text": text},
        headers={CSRF_HEADER_NAME: payload["csrf_token"]},
    )

    assert response.status_code == 422
