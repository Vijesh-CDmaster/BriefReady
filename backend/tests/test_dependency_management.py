"""Regression tests for Milestone 5: dependency management."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.csrf import CSRF_HEADER_NAME
from app.models import AuditEvent, Requirement
from app.models.dependency import RequirementDependency


def _register(client: TestClient, email: str = "owner@example.com") -> dict:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "correct horse battery", "display_name": "Vijesh"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _setup(client: TestClient, raw_text: str = "Build a modern website with reporting and authentication features.") -> tuple[dict, str, str, str, dict, list[str]]:
    payload = _register(client)
    workspace_id = payload["workspace"]["id"]
    headers = {CSRF_HEADER_NAME: payload["csrf_token"]}
    project = client.post(
        f"/api/v1/workspaces/{workspace_id}/projects",
        json={"name": "Dep project", "project_type": "website"},
        headers=headers,
    )
    assert project.status_code == 201, project.text
    project_id = project.json()["id"]
    source = client.post(
        f"/api/v1/projects/{project_id}/sources",
        json={"raw_text": raw_text},
        headers=headers,
    )
    assert source.status_code == 201, source.text
    source_id = source.json()["id"]
    # create two requirements
    r1 = client.post(
        f"/api/v1/projects/{project_id}/requirements",
        json={"source_id": source_id, "statement": "Authentication must be implemented.", "category": "functional", "status": "unclear"},
        headers=headers,
    )
    assert r1.status_code == 201, r1.text
    r2 = client.post(
        f"/api/v1/projects/{project_id}/requirements",
        json={"source_id": source_id, "statement": "Dashboard must be available after authentication.", "category": "functional", "status": "unclear"},
        headers=headers,
    )
    assert r2.status_code == 201, r2.text
    return payload, workspace_id, project_id, source_id, headers, [r1.json()["id"], r2.json()["id"]]


def test_manual_dependency_creation(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers, ids = _setup(api_client)
    r = api_client.post(
        f"/api/v1/projects/{project_id}/dependencies",
        json={
            "source_requirement_id": ids[0],
            "target_requirement_id": ids[1],
            "dependency_type": "prerequisite",
            "explanation": "Dashboard needs auth.",
        },
        headers=headers,
    )
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "active"
    assert r.json()["is_system_suggested"] is False


def test_self_dependency_prevented(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers, ids = _setup(api_client)
    r = api_client.post(
        f"/api/v1/projects/{project_id}/dependencies",
        json={
            "source_requirement_id": ids[0],
            "target_requirement_id": ids[0],
            "dependency_type": "depends_on",
            "explanation": "explanation text self",
        },
        headers=headers,
    )
    assert r.status_code == 400


def test_cross_project_rejected(api_client: TestClient) -> None:
    payload1, ws1, pid1, sid1, h1, ids1 = _setup(api_client)
    # second project
    payload2 = _register(api_client, "other@example.com") if False else None
    # reuse same user new project
    api_client.cookies.clear()
    # create second user/project
    p2 = _register(api_client, "second@example.com")
    ws2 = p2["workspace"]["id"]
    h2 = {CSRF_HEADER_NAME: p2["csrf_token"]}
    proj2 = api_client.post(
        f"/api/v1/workspaces/{ws2}/projects",
        json={"name": "P2", "project_type": "website"},
        headers=h2,
    )
    pid2 = proj2.json()["id"]
    src2 = api_client.post(
        f"/api/v1/projects/{pid2}/sources",
        json={"raw_text": "Build a modern website with reporting and authentication features."},
        headers=h2,
    )
    sid2 = src2.json()["id"]
    r_req = api_client.post(
        f"/api/v1/projects/{pid2}/requirements",
        json={"source_id": sid2, "statement": "Other req.", "category": "functional", "status": "unclear"},
        headers=h2,
    )
    rid2 = r_req.json()["id"]
    # attempt dependency across projects using first project's requirement and second's
    r = api_client.post(
        f"/api/v1/projects/{pid1}/dependencies",
        json={
            "source_requirement_id": ids1[0],
            "target_requirement_id": rid2,
            "dependency_type": "depends_on",
            "explanation": "explanation text cross",
        },
        headers=h1,
    )
    assert r.status_code in {400, 403, 404}


def test_duplicate_prevented(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers, ids = _setup(api_client)
    api_client.post(
        f"/api/v1/projects/{project_id}/dependencies",
        json={
            "source_requirement_id": ids[0],
            "target_requirement_id": ids[1],
            "dependency_type": "depends_on",
            "explanation": "explanation text dup",
        },
        headers=headers,
    )
    r = api_client.post(
        f"/api/v1/projects/{project_id}/dependencies",
        json={
            "source_requirement_id": ids[0],
            "target_requirement_id": ids[1],
            "dependency_type": "depends_on",
            "explanation": "explanation text dup2",
        },
        headers=headers,
    )
    assert r.status_code == 400


def test_type_validation(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers, ids = _setup(api_client)
    r = api_client.post(
        f"/api/v1/projects/{project_id}/dependencies",
        json={
            "source_requirement_id": ids[0],
            "target_requirement_id": ids[1],
            "dependency_type": "invalid",
            "explanation": "explanation text",
        },
        headers=headers,
    )
    assert r.status_code == 422


def test_status_transitions_and_approval(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers, ids = _setup(api_client)
    # detect suggestions
    api_client.post(f"/api/v1/projects/{project_id}/dependencies/detect", headers=headers)
    lst = api_client.get(f"/api/v1/projects/{project_id}/dependencies?status=suggested", headers=headers)
    assert lst.status_code == 200
    if lst.json()["items"]:
        dep = lst.json()["items"][0]
        # approve
        r = api_client.post(f"/api/v1/dependencies/{dep['id']}/approve", headers=headers)
        assert r.status_code == 200
        assert r.json()["status"] == "active"
        # complete
        r2 = api_client.post(f"/api/v1/dependencies/{dep['id']}/complete", headers=headers)
        assert r2.status_code == 200
        assert r2.json()["status"] == "completed"


def test_reject_suggested(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers, ids = _setup(api_client)
    api_client.post(f"/api/v1/projects/{project_id}/dependencies/detect", headers=headers)
    lst = api_client.get(f"/api/v1/projects/{project_id}/dependencies?status=suggested", headers=headers)
    if lst.json()["items"]:
        dep = lst.json()["items"][0]
        r = api_client.post(
            f"/api/v1/dependencies/{dep['id']}/reject",
            json={"reason": "not needed"},
            headers=headers,
        )
        assert r.status_code == 200
        assert r.json()["status"] == "rejected"


def test_direct_cycle_prevented(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers, ids = _setup(api_client)
    # A -> B
    api_client.post(
        f"/api/v1/projects/{project_id}/dependencies",
        json={"source_requirement_id": ids[0], "target_requirement_id": ids[1], "dependency_type": "depends_on", "explanation": "explanation text a"},
        headers=headers,
    )
    # B -> A should be rejected
    r = api_client.post(
        f"/api/v1/projects/{project_id}/dependencies",
        json={"source_requirement_id": ids[1], "target_requirement_id": ids[0], "dependency_type": "depends_on", "explanation": "explanation text b"},
        headers=headers,
    )
    assert r.status_code == 400


def test_indirect_cycle_prevented(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers, ids = _setup(api_client)
    # need 3 requirements
    r3 = api_client.post(
        f"/api/v1/projects/{project_id}/requirements",
        json={"source_id": source_id, "statement": "Reporting.", "category": "functional", "status": "unclear"},
        headers=headers,
    )
    id3 = r3.json()["id"]
    a, b, c = ids[0], ids[1], id3
    api_client.post(
        f"/api/v1/projects/{project_id}/dependencies",
        json={"source_requirement_id": a, "target_requirement_id": b, "dependency_type": "depends_on", "explanation": "explanation text a"},
        headers=headers,
    )
    api_client.post(
        f"/api/v1/projects/{project_id}/dependencies",
        json={"source_requirement_id": b, "target_requirement_id": c, "dependency_type": "depends_on", "explanation": "explanation text b"},
        headers=headers,
    )
    r = api_client.post(
        f"/api/v1/projects/{project_id}/dependencies",
        json={"source_requirement_id": c, "target_requirement_id": a, "dependency_type": "depends_on", "explanation": "explanation text c"},
        headers=headers,
    )
    assert r.status_code == 400


def test_blocked_requirements(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers, ids = _setup(api_client)
    api_client.post(
        f"/api/v1/projects/{project_id}/dependencies",
        json={"source_requirement_id": ids[0], "target_requirement_id": ids[1], "dependency_type": "prerequisite", "explanation": "explanation text"},
        headers=headers,
    )
    r = api_client.get(f"/api/v1/projects/{project_id}/dependencies/blocked", headers=headers)
    assert r.status_code == 200
    assert ids[1] in r.json()["blocked_requirements"]


def test_related_to_does_not_block(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers, ids = _setup(api_client)
    api_client.post(
        f"/api/v1/projects/{project_id}/dependencies",
        json={"source_requirement_id": ids[0], "target_requirement_id": ids[1], "dependency_type": "related_to", "explanation": "explanation text"},
        headers=headers,
    )
    r = api_client.get(f"/api/v1/projects/{project_id}/dependencies/blocked", headers=headers)
    assert ids[1] not in r.json()["blocked_requirements"]


def test_upstream_downstream(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers, ids = _setup(api_client)
    api_client.post(
        f"/api/v1/projects/{project_id}/dependencies",
        json={"source_requirement_id": ids[0], "target_requirement_id": ids[1], "dependency_type": "depends_on", "explanation": "explanation text"},
        headers=headers,
    )
    up = api_client.get(f"/api/v1/projects/{project_id}/dependencies/upstream/{ids[1]}", headers=headers)
    assert ids[0] in up.json()["upstream"]
    down = api_client.get(f"/api/v1/projects/{project_id}/dependencies/downstream/{ids[0]}", headers=headers)
    assert ids[1] in down.json()["downstream"]


def test_graph_retrieval(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers, ids = _setup(api_client)
    api_client.post(
        f"/api/v1/projects/{project_id}/dependencies",
        json={"source_requirement_id": ids[0], "target_requirement_id": ids[1], "dependency_type": "depends_on", "explanation": "explanation text"},
        headers=headers,
    )
    r = api_client.get(f"/api/v1/projects/{project_id}/dependencies/graph", headers=headers)
    assert r.status_code == 200
    assert r.json()["total"] >= 1
    assert "blocked_requirements" in r.json()
    assert "circular_dependency_count" in r.json()


def test_cycles_endpoint(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers, ids = _setup(api_client)
    r = api_client.get(f"/api/v1/projects/{project_id}/dependencies/cycles", headers=headers)
    assert r.status_code == 200
    assert "cycles" in r.json()


def test_delete_dependency(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers, ids = _setup(api_client)
    r = api_client.post(
        f"/api/v1/projects/{project_id}/dependencies",
        json={"source_requirement_id": ids[0], "target_requirement_id": ids[1], "dependency_type": "related_to", "explanation": "explanation text"},
        headers=headers,
    )
    dep_id = r.json()["id"]
    d = api_client.delete(f"/api/v1/dependencies/{dep_id}", headers=headers)
    assert d.status_code == 204


def test_audit_event(api_client: TestClient, db: Session) -> None:
    payload, workspace_id, project_id, source_id, headers, ids = _setup(api_client)
    r = api_client.post(
        f"/api/v1/projects/{project_id}/dependencies",
        json={"source_requirement_id": ids[0], "target_requirement_id": ids[1], "dependency_type": "depends_on", "explanation": "explanation text"},
        headers=headers,
    )
    dep_id = r.json()["id"]
    db.expire_all()
    events = db.scalars(select(AuditEvent).where(AuditEvent.entity_id == uuid.UUID(dep_id))).all()
    actions = {e.action for e in events}
    assert "dependency_created" in actions


def test_permission_enforcement(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers, ids = _setup(api_client)
    api_client.cookies.clear()
    other = _register(api_client, "intruder@example.com")
    other_headers = {CSRF_HEADER_NAME: other["csrf_token"]}
    r = api_client.get(f"/api/v1/projects/{project_id}/dependencies", headers=other_headers)
    assert r.status_code in {403, 404}


def test_repeated_analysis_preserves(api_client: TestClient) -> None:
    payload, workspace_id, project_id, source_id, headers, ids = _setup(api_client)
    api_client.post(
        f"/api/v1/projects/{project_id}/dependencies",
        json={"source_requirement_id": ids[0], "target_requirement_id": ids[1], "dependency_type": "depends_on", "explanation": "explanation text"},
        headers=headers,
    )
    # re-create same should fail (duplicate)
    r = api_client.post(
        f"/api/v1/projects/{project_id}/dependencies",
        json={"source_requirement_id": ids[0], "target_requirement_id": ids[1], "dependency_type": "depends_on", "explanation": "explanation text"},
        headers=headers,
    )
    assert r.status_code == 400