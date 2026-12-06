"""Regression tests for brief approval and version control (Milestone 2)."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.csrf import CSRF_COOKIE_NAME, CSRF_HEADER_NAME
from app.models import Brief, BriefDecision, BriefVersion


def _register(client: TestClient) -> dict:
    r = client.post(
        "/api/v1/auth/register",
        json={"email": f"u{uuid.uuid4().hex[:6]}@example.com", "password": "correct horse battery", "display_name": "Tester"},
    )
    assert r.status_code == 201, r.text
    return r.json()


def _csrf(client: TestClient, token: str) -> dict[str, str]:
    client.cookies.set(CSRF_COOKIE_NAME, token)
    return {CSRF_HEADER_NAME: token}


def _setup_brief(client: TestClient) -> tuple[str, str, str]:
    payload = _register(client)
    ws = payload["workspace"]["id"]
    token = payload["csrf_token"]
    headers = _csrf(client, token)
    proj = client.post(f"/api/v1/workspaces/{ws}/projects", json={"name": "P", "project_type": "ecommerce"}, headers=headers)
    assert proj.status_code == 201, proj.text
    pid = proj.json()["id"]
    src = client.post(
        f"/api/v1/projects/{pid}/sources",
        json={"raw_text": "Build an ecommerce site with payments and user accounts. Deliver ASAP.", "label": "req"},
        headers=headers,
    )
    assert src.status_code in (200, 201), src.text
    sid = src.json()["id"]
    client.post(f"/api/v1/projects/{pid}/analysis", json={"source_id": sid}, headers=headers)
    brief = client.post(f"/api/v1/projects/{pid}/briefs", headers=headers)
    assert brief.status_code == 201, brief.text
    bid = brief.json()["id"]
    return pid, bid, token


def test_approved_brief_cannot_be_directly_edited(api_client: TestClient, db: Session) -> None:
    pid, bid, token = _setup_brief(api_client)
    headers = _csrf(api_client, token)
    # approve
    r = api_client.post(f"/api/v1/briefs/{bid}/approve", json={"action": "approve"}, headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "approved"
    # direct edit must be rejected
    r2 = api_client.patch(f"/api/v1/briefs/{bid}", json={"overview": "changed"}, headers=headers)
    assert r2.status_code == 409, r2.text


def test_new_draft_from_approved_and_original_unchanged(api_client: TestClient, db: Session) -> None:
    pid, bid, token = _setup_brief(api_client)
    headers = _csrf(api_client, token)
    api_client.post(f"/api/v1/briefs/{bid}/approve", json={"action": "approve"}, headers=headers)
    # original approved overview
    orig = api_client.get(f"/api/v1/briefs/{bid}").json()
    # create new draft
    nd = api_client.post(f"/api/v1/briefs/{bid}/new-draft", headers=headers)
    assert nd.status_code == 201, nd.text
    new_id = nd.json()["id"]
    assert nd.json()["parent_brief_id"] == bid
    # modify new draft
    api_client.patch(f"/api/v1/briefs/{new_id}", json={"overview": "new draft overview"}, headers=headers)
    # original unchanged
    after = api_client.get(f"/api/v1/briefs/{bid}").json()
    assert after["overview"] == orig["overview"]
    assert after["status"] == "approved"
    # new draft is draft
    newbrief = api_client.get(f"/api/v1/briefs/{new_id}").json()
    assert newbrief["status"] == "draft"
    assert newbrief["overview"] == "new draft overview"


def test_approve_new_draft_supersedes_parent(api_client: TestClient, db: Session) -> None:
    pid, bid, token = _setup_brief(api_client)
    headers = _csrf(api_client, token)
    api_client.post(f"/api/v1/briefs/{bid}/approve", json={"action": "approve"}, headers=headers)
    nd = api_client.post(f"/api/v1/briefs/{bid}/new-draft", headers=headers).json()
    new_id = nd["id"]
    api_client.patch(f"/api/v1/briefs/{new_id}", json={"overview": "v2"}, headers=headers)
    r = api_client.post(f"/api/v1/briefs/{new_id}/approve", json={"action": "approve"}, headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "approved"
    # parent superseded
    parent = api_client.get(f"/api/v1/briefs/{bid}").json()
    assert parent["status"] == "superseded"


def test_decision_history(api_client: TestClient, db: Session) -> None:
    pid, bid, token = _setup_brief(api_client)
    headers = _csrf(api_client, token)
    api_client.post(f"/api/v1/briefs/{bid}/approve", json={"action": "approve", "reason": "looks good"}, headers=headers)
    ds = api_client.get(f"/api/v1/briefs/{bid}/decisions")
    assert ds.status_code == 200
    items = ds.json()["items"]
    assert len(items) >= 1
    d = items[0]
    assert d["action"] == "approve"
    assert d["to_status"] == "approved"
    assert d["reason"] == "looks good"
    assert d["version_number"] is not None


def test_version_compare(api_client: TestClient, db: Session) -> None:
    pid, bid, token = _setup_brief(api_client)
    headers = _csrf(api_client, token)
    # save version 1
    v1 = api_client.post(f"/api/v1/briefs/{bid}/versions", json={"reason": "v1"}, headers=headers).json()
    # edit + save version 2
    api_client.patch(f"/api/v1/briefs/{bid}", json={"overview": "changed overview", "functional_requirements": ["x"]}, headers=headers)
    v2 = api_client.post(f"/api/v1/briefs/{bid}/versions", json={"reason": "v2"}, headers=headers).json()
    # compare
    cmp = api_client.get(f"/api/v1/briefs/{bid}/versions/compare?left={v1['id']}&right={v2['id']}")
    assert cmp.status_code == 200, cmp.text
    data = cmp.json()
    assert "diff" in data
    assert data["diff"]["overview"]["changed"] is True


def test_snapshot_immutability(api_client: TestClient, db: Session) -> None:
    pid, bid, token = _setup_brief(api_client)
    headers = _csrf(api_client, token)
    api_client.patch(f"/api/v1/briefs/{bid}", json={"overview": "baseline snap"}, headers=headers)
    v = api_client.post(f"/api/v1/briefs/{bid}/versions", json={"reason": "snap"}, headers=headers).json()
    vid = v["id"]
    # approve
    api_client.post(f"/api/v1/briefs/{bid}/approve", json={"action": "approve"}, headers=headers)
    snap1 = api_client.get(f"/api/v1/briefs/{bid}/versions/{vid}").json()["snapshot"]
    # new draft + modify
    nd = api_client.post(f"/api/v1/briefs/{bid}/new-draft", headers=headers).json()["id"]
    api_client.patch(f"/api/v1/briefs/{nd}", json={"overview": "changed"}, headers=headers)
    snap2 = api_client.get(f"/api/v1/briefs/{bid}/versions/{vid}").json()["snapshot"]
    assert snap1 == snap2
    assert snap1["overview"] == "baseline snap"


def test_rejection_then_edit_then_approve(api_client: TestClient, db: Session) -> None:
    pid, bid, token = _setup_brief(api_client)
    headers = _csrf(api_client, token)
    r = api_client.post(f"/api/v1/briefs/{bid}/approve", json={"action": "reject", "reason": "nope"}, headers=headers)
    assert r.status_code == 200
    assert r.json()["status"] == "rejected"
    # edit allowed
    api_client.patch(f"/api/v1/briefs/{bid}", json={"overview": "fixed"}, headers=headers)
    # approve
    r2 = api_client.post(f"/api/v1/briefs/{bid}/approve", json={"action": "approve"}, headers=headers)
    assert r2.status_code == 200
    assert r2.json()["status"] == "approved"
    # decisions preserved
    ds = api_client.get(f"/api/v1/briefs/{bid}/decisions").json()["items"]
    actions = [d["action"] for d in ds]
    assert "reject" in actions
    assert "approve" in actions


def test_alternate_endpoint_checklist_protected(api_client: TestClient, db: Session) -> None:
    pid, bid, token = _setup_brief(api_client)
    headers = _csrf(api_client, token)
    api_client.post(f"/api/v1/briefs/{bid}/approve", json={"action": "approve"}, headers=headers)
    # checklist update via brief patch should be rejected
    r = api_client.patch(f"/api/v1/briefs/{bid}", json={"deliverables_checklist": [{"title": "x", "done": True}]}, headers=headers)
    assert r.status_code == 409


def test_cross_brief_compare(api_client: TestClient, db: Session) -> None:
    pid, bid, token = _setup_brief(api_client)
    headers = _csrf(api_client, token)
    api_client.patch(f"/api/v1/briefs/{bid}", json={"overview": "v1", "functional_requirements": ["a"]}, headers=headers)
    api_client.post(f"/api/v1/briefs/{bid}/approve", json={"action": "approve"}, headers=headers)
    nd = api_client.post(f"/api/v1/briefs/{bid}/new-draft", headers=headers).json()["id"]
    api_client.patch(f"/api/v1/briefs/{nd}", json={"overview": "v2", "functional_requirements": ["a", "b"]}, headers=headers)
    cmp = api_client.get(f"/api/v1/brief-compare-related?left_brief={bid}&right_brief={nd}")
    assert cmp.status_code == 200, cmp.text
    data = cmp.json()
    assert data["diff"]["overview"]["changed"] is True
    added = data["diff"]["functional_requirements"]["added"]
    assert "b" in added


def test_unrelated_briefs_compare_rejected(api_client: TestClient, db: Session) -> None:
    # create two unrelated briefs via separate projects
    pid, b1, token = _setup_brief(api_client)
    headers = _csrf(api_client, token)
    src = api_client.post(f"/api/v1/projects/{pid}/sources", json={"raw_text": "Build another ecommerce site with payments and user accounts. Deliver ASAP.", "label": "r2"}, headers=headers)
    sid2 = src.json()["id"]
    api_client.post(f"/api/v1/projects/{pid}/analysis", json={"source_id": sid2}, headers=headers)
    brief2 = api_client.post(f"/api/v1/projects/{pid}/briefs", headers=headers).json()["id"]
    r = api_client.get(f"/api/v1/brief-compare-related?left_brief={b1}&right_brief={brief2}")
    assert r.status_code in (403, 404)
