"""Regression tests for Milestone 1D: concurrency, client reply, evidence."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.csrf import CSRF_HEADER_NAME
from app.models import (
    ClientRequest,
    Requirement,
    RequirementDecision,
    RequirementEvidence,
    ClarificationQuestion,
)
from app.models.enums import RequirementStatus


def _register(client, email="owner@example.com"):
    r = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "correct horse battery", "display_name": "Vijesh"},
    )
    assert r.status_code == 201, r.text
    return r.json()


def _setup(client):
    payload = _register(client)
    ws = payload["workspace"]["id"]
    headers = {CSRF_HEADER_NAME: payload["csrf_token"]}
    project = client.post(
        f"/api/v1/workspaces/{ws}/projects",
        json={"name": "Bakery website", "project_type": "website"},
        headers=headers,
    )
    assert project.status_code == 201, project.text
    pid = project.json()["id"]
    source = client.post(
        f"/api/v1/projects/{pid}/sources",
        json={"raw_text": "We need a modern bakery website with online payment. Delivery by March."},
        headers=headers,
    )
    assert source.status_code == 201, source.text
    sid = source.json()["id"]
    return payload, ws, pid, sid, headers


def _create_req(client, pid, sid, headers, status="unclear", statement="X"):
    r = client.post(
        f"/api/v1/projects/{pid}/requirements",
        json={"source_id": sid, "statement": statement, "category": "functional", "status": status},
        headers=headers,
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _create_assumption(client, pid, sid, headers, statement="Assumption req"):
    r = client.post(
        f"/api/v1/projects/{pid}/requirements",
        json={"source_id": sid, "statement": statement, "category": "functional", "status": "assumption"},
        headers=headers,
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


# ---------- concurrency / version ----------

def test_update_increments_version(api_client, db):
    _, ws, pid, sid, headers = _setup(api_client)
    rid = _create_req(api_client, pid, sid, headers)
    r = api_client.get(f"/api/v1/requirements/{rid}", headers=headers)
    v = r.json()["version"]
    r2 = api_client.patch(f"/api/v1/requirements/{rid}", json={"statement": "Y", "version": v}, headers=headers)
    assert r2.status_code == 200
    assert r2.json()["version"] == v + 1


def test_stale_update_returns_409(api_client, db):
    _, ws, pid, sid, headers = _setup(api_client)
    rid = _create_req(api_client, pid, sid, headers)
    r = api_client.get(f"/api/v1/requirements/{rid}", headers=headers)
    v = r.json()["version"]
    api_client.patch(f"/api/v1/requirements/{rid}", json={"statement": "Y", "version": v}, headers=headers)
    r2 = api_client.patch(f"/api/v1/requirements/{rid}", json={"statement": "Z", "version": v}, headers=headers)
    assert r2.status_code == 409


def test_stale_review_returns_409(api_client, db):
    _, ws, pid, sid, headers = _setup(api_client)
    rid = _create_req(api_client, pid, sid, headers)
    r = api_client.get(f"/api/v1/requirements/{rid}", headers=headers)
    v = r.json()["version"]
    api_client.post(f"/api/v1/requirements/{rid}/review", json={"action": "mark_unclear", "version": v}, headers=headers)
    r2 = api_client.post(f"/api/v1/requirements/{rid}/review", json={"action": "mark_unclear", "version": v}, headers=headers)
    assert r2.status_code == 409


def test_archive_restore_increment_version(api_client, db):
    _, ws, pid, sid, headers = _setup(api_client)
    rid = _create_req(api_client, pid, sid, headers)
    r = api_client.get(f"/api/v1/requirements/{rid}", headers=headers)
    v = r.json()["version"]
    a = api_client.post(f"/api/v1/requirements/{rid}/archive?version={v}", headers=headers)
    assert a.status_code == 200
    v2 = a.json()["version"]
    assert v2 == v + 1
    r2 = api_client.post(f"/api/v1/requirements/{rid}/restore?version={v2}", headers=headers)
    assert r2.status_code == 200
    assert r2.json()["version"] == v2 + 1


def test_conversion_increments_version(api_client, db):
    _, ws, pid, sid, headers = _setup(api_client)
    rid = _create_assumption(api_client, pid, sid, headers)
    r = api_client.get(f"/api/v1/requirements/{rid}", headers=headers)
    v = r.json()["version"]
    # attach evidence via convert
    c = api_client.post(
        f"/api/v1/requirements/{rid}/convert",
        json={"quote": "online payment", "source_id": sid, "version": v},
        headers=headers,
    )
    assert c.status_code == 201, c.text
    orig = db.get(Requirement, uuid.UUID(rid))
    db.expire_all()
    assert orig.version == v + 1


def test_failed_mutation_preserves_version(api_client, db):
    _, ws, pid, sid, headers = _setup(api_client)
    rid = _create_req(api_client, pid, sid, headers)
    r = api_client.get(f"/api/v1/requirements/{rid}", headers=headers)
    v = r.json()["version"]
    # invalid status transition that fails
    r2 = api_client.patch(
        f"/api/v1/requirements/{rid}",
        json={"status": "confirmed", "version": v},  # no evidence -> 409
        headers=headers,
    )
    assert r2.status_code == 409
    r3 = api_client.get(f"/api/v1/requirements/{rid}", headers=headers)
    assert r3.json()["version"] == v


def test_concurrent_mutations_same_version(api_client, db):
    # SQLite in-memory single connection; simulate by two sequential calls with same version
    _, ws, pid, sid, headers = _setup(api_client)
    rid = _create_req(api_client, pid, sid, headers)
    r = api_client.get(f"/api/v1/requirements/{rid}", headers=headers)
    v = r.json()["version"]
    r1 = api_client.patch(f"/api/v1/requirements/{rid}", json={"statement": "A", "version": v}, headers=headers)
    assert r1.status_code == 200
    r2 = api_client.patch(f"/api/v1/requirements/{rid}", json={"statement": "B", "version": v}, headers=headers)
    assert r2.status_code == 409


# ---------- client reply ----------

def test_clarification_reply_create_and_retrieve(api_client, db):
    _, ws, pid, sid, headers = _setup(api_client)
    rid = _create_assumption(api_client, pid, sid, headers)
    q = api_client.post(
        f"/api/v1/requirements/{rid}/clarify",
        json={"question": "Do you need delivery?"},
        headers=headers,
    )
    assert q.status_code == 201
    qid = q.json()["id"]
    text = "Yes we need delivery by March for the bakery website online."
    rep = api_client.post(f"/api/v1/questions/{qid}/reply", json={"text": text}, headers=headers)
    assert rep.status_code == 201, rep.text
    gr = api_client.get(f"/api/v1/questions/{qid}/reply", headers=headers)
    assert gr.status_code == 200
    assert gr.json()["reply_text"] == text
    # question updated
    qrow = db.get(ClarificationQuestion, uuid.UUID(qid))
    db.expire_all()
    assert qrow.reply_source_id is not None
    assert qrow.replied_at is not None
    # source record
    src = db.get(ClientRequest, qrow.reply_source_id)
    assert src is not None
    assert src.source == "client_reply"
    assert src.raw_content == text
    assert src.project_id == uuid.UUID(pid)
    assert src.workspace_id == uuid.UUID(ws)


def test_duplicate_reply_rejected(api_client, db):
    _, ws, pid, sid, headers = _setup(api_client)
    rid = _create_assumption(api_client, pid, sid, headers)
    q = api_client.post(f"/api/v1/requirements/{rid}/clarify", json={"question": "q?"}, headers=headers)
    qid = q.json()["id"]
    text = "Yes we need delivery by March for the bakery website online."
    r1 = api_client.post(f"/api/v1/questions/{qid}/reply", json={"text": text}, headers=headers)
    assert r1.status_code == 201
    r2 = api_client.post(f"/api/v1/questions/{qid}/reply", json={"text": text}, headers=headers)
    assert r2.status_code == 409


def test_invalid_reply_evidence_rejected(api_client, db):
    _, ws, pid, sid, headers = _setup(api_client)
    rid = _create_assumption(api_client, pid, sid, headers)
    q = api_client.post(f"/api/v1/requirements/{rid}/clarify", json={"question": "q?"}, headers=headers)
    qid = q.json()["id"]
    text = "Yes we need delivery by March for the bakery website online."
    api_client.post(f"/api/v1/questions/{qid}/reply", json={"text": text}, headers=headers)
    r = api_client.post(
        f"/api/v1/requirements/{rid}/reply-evidence",
        json={"quote": "this quote does not exist in reply"},
        headers=headers,
    )
    assert r.status_code == 409


def test_valid_reply_evidence_created(api_client, db):
    _, ws, pid, sid, headers = _setup(api_client)
    rid = _create_assumption(api_client, pid, sid, headers)
    q = api_client.post(f"/api/v1/requirements/{rid}/clarify", json={"question": "q?"}, headers=headers)
    qid = q.json()["id"]
    text = "Yes we need delivery by March for the bakery website online."
    api_client.post(f"/api/v1/questions/{qid}/reply", json={"text": text}, headers=headers)
    r = api_client.post(
        f"/api/v1/requirements/{rid}/reply-evidence",
        json={"quote": "delivery by March"},
        headers=headers,
    )
    assert r.status_code == 201, r.text
    body = r.json()
    ev = body["evidence"]
    assert len(ev) >= 1
    assert ev[-1]["verification_status"] == "verified"
    # offsets refer to reply source
    qrow = db.get(ClarificationQuestion, uuid.UUID(qid))
    db.expire_all()
    src = db.get(ClientRequest, qrow.reply_source_id)
    e = db.scalar(
        select(RequirementEvidence).where(
            RequirementEvidence.requirement_id == uuid.UUID(rid),
            RequirementEvidence.source_request_id == src.id,
        )
    )
    assert e is not None
    assert src.raw_content[e.char_start:e.char_end] == "delivery by March" or \
           src.raw_content[e.char_start:e.char_end].strip() == "delivery by March"


def test_duplicate_evidence_idempotent(api_client, db):
    _, ws, pid, sid, headers = _setup(api_client)
    rid = _create_assumption(api_client, pid, sid, headers)
    q = api_client.post(f"/api/v1/requirements/{rid}/clarify", json={"question": "q?"}, headers=headers)
    qid = q.json()["id"]
    text = "Yes we need delivery by March for the bakery website online."
    api_client.post(f"/api/v1/questions/{qid}/reply", json={"text": text}, headers=headers)
    r1 = api_client.post(f"/api/v1/requirements/{rid}/reply-evidence", json={"quote": "delivery by March"}, headers=headers)
    r2 = api_client.post(f"/api/v1/requirements/{rid}/reply-evidence", json={"quote": "delivery by March"}, headers=headers)
    assert r1.status_code == 201 and r2.status_code == 201
    cnt = db.scalar(
        select(func.count()).select_from(RequirementEvidence).where(
            RequirementEvidence.requirement_id == uuid.UUID(rid)
        )
    )
    assert cnt == 1


def test_reply_evidence_does_not_auto_confirm(api_client, db):
    _, ws, pid, sid, headers = _setup(api_client)
    rid = _create_assumption(api_client, pid, sid, headers)
    q = api_client.post(f"/api/v1/requirements/{rid}/clarify", json={"question": "q?"}, headers=headers)
    qid = q.json()["id"]
    text = "Yes we need delivery by March for the bakery website online."
    api_client.post(f"/api/v1/questions/{qid}/reply", json={"text": text}, headers=headers)
    api_client.post(f"/api/v1/requirements/{rid}/reply-evidence", json={"quote": "delivery by March"}, headers=headers)
    r = api_client.get(f"/api/v1/requirements/{rid}", headers=headers)
    assert r.json()["status"] == "assumption"


def test_cross_workspace_reply_access_denied(api_client, db):
    _, ws, pid, sid, headers = _setup(api_client)
    rid = _create_assumption(api_client, pid, sid, headers)
    q = api_client.post(f"/api/v1/requirements/{rid}/clarify", json={"question": "q?"}, headers=headers)
    qid = q.json()["id"]
    text = "Yes we need delivery by March for the bakery website online."
    api_client.post(f"/api/v1/questions/{qid}/reply", json={"text": text}, headers=headers)

    # second user
    api_client.cookies.clear()
    payload2 = _register(api_client, "other@example.com")
    headers2 = {CSRF_HEADER_NAME: payload2["csrf_token"]}
    r = api_client.get(f"/api/v1/questions/{qid}/reply", headers=headers2)
    assert r.status_code in {403, 404}
    r2 = api_client.post(
        f"/api/v1/requirements/{rid}/reply-evidence",
        json={"quote": "delivery by March"},
        headers=headers2,
    )
    assert r2.status_code in {403, 404}


# ---------- verify version policy ----------

def test_verify_requires_version(api_client, db):
    _, ws, pid, sid, headers = _setup(api_client)
    rid = _create_req(api_client, pid, sid, headers)
    r = api_client.post(f"/api/v1/requirements/{rid}/verify", headers=headers)
    assert r.status_code == 422, r.text


def test_stale_verify_returns_409(api_client, db):
    _, ws, pid, sid, headers = _setup(api_client)
    rid = _create_req(api_client, pid, sid, headers)
    v = api_client.get(f"/api/v1/requirements/{rid}", headers=headers).json()["version"]
    api_client.patch(
        f"/api/v1/requirements/{rid}",
        json={"statement": "Y", "version": v},
        headers=headers,
    )
    r = api_client.post(f"/api/v1/requirements/{rid}/verify?version={v}", headers=headers)
    assert r.status_code == 409, r.text


def test_current_version_verify_succeeds(api_client, db):
    _, ws, pid, sid, headers = _setup(api_client)
    rid = _create_req(api_client, pid, sid, headers)
    v = api_client.get(f"/api/v1/requirements/{rid}", headers=headers).json()["version"]
    # No evidence and status is not committing: verification is a no-op.
    r = api_client.post(f"/api/v1/requirements/{rid}/verify?version={v}", headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["version"] == v


# ---------- no-op / increment policy ----------

def test_noop_update_does_not_increment_version(api_client, db):
    _, ws, pid, sid, headers = _setup(api_client)
    rid = _create_req(api_client, pid, sid, headers)
    v = api_client.get(f"/api/v1/requirements/{rid}", headers=headers).json()["version"]
    r = api_client.patch(
        f"/api/v1/requirements/{rid}",
        json={"statement": "X", "version": v},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    assert r.json()["version"] == v


def test_noop_archive_does_not_increment_version(api_client, db):
    _, ws, pid, sid, headers = _setup(api_client)
    rid = _create_req(api_client, pid, sid, headers)
    v = api_client.get(f"/api/v1/requirements/{rid}", headers=headers).json()["version"]
    first = api_client.post(f"/api/v1/requirements/{rid}/archive?version={v}", headers=headers)
    assert first.status_code == 200, first.text
    v2 = first.json()["version"]
    second = api_client.post(f"/api/v1/requirements/{rid}/archive?version={v2}", headers=headers)
    assert second.status_code == 200, second.text
    assert second.json()["version"] == v2


def test_review_increments_version_once(api_client, db):
    _, ws, pid, sid, headers = _setup(api_client)
    rid = _create_assumption(api_client, pid, sid, headers)
    v = api_client.get(f"/api/v1/requirements/{rid}", headers=headers).json()["version"]
    r = api_client.post(
        f"/api/v1/requirements/{rid}/review",
        json={"action": "reject_assumption", "version": v},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    assert r.json()["version"] == v + 1


def test_reply_evidence_does_not_increment_version(api_client, db):
    _, ws, pid, sid, headers = _setup(api_client)
    rid = _create_assumption(api_client, pid, sid, headers)
    v = api_client.get(f"/api/v1/requirements/{rid}", headers=headers).json()["version"]
    q = api_client.post(f"/api/v1/requirements/{rid}/clarify", json={"question": "q?"}, headers=headers)
    qid = q.json()["id"]
    text = "Yes we need delivery by March for the bakery website online."
    assert api_client.post(f"/api/v1/questions/{qid}/reply", json={"text": text}, headers=headers).status_code == 201
    r = api_client.post(
        f"/api/v1/requirements/{rid}/reply-evidence",
        json={"quote": "delivery by March"},
        headers=headers,
    )
    assert r.status_code == 201, r.text
    after = api_client.get(f"/api/v1/requirements/{rid}", headers=headers).json()["version"]
    assert after == v
