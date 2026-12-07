"""Transaction rollback verification for Milestone 1D."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.csrf import CSRF_HEADER_NAME
from app.models import ClarificationQuestion
from app.modules.analysis import service as analysis_service


def _register(client, email="rb@example.com"):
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
    pid = project.json()["id"]
    source = client.post(
        f"/api/v1/projects/{pid}/sources",
        json={"raw_text": "We need a modern bakery website with online payment. Delivery by March."},
        headers=headers,
    )
    sid = source.json()["id"]
    return payload, ws, pid, sid, headers


def test_reply_rollback_on_event_failure(api_client, db, monkeypatch):
    payload, ws, pid, sid, headers = _setup(api_client)
    rid_resp = client_req = None
    # create requirement via direct
    r = api_client.post(
        f"/api/v1/projects/{pid}/requirements",
        json={"source_id": sid, "statement": "A", "category": "functional", "status": "assumption"},
        headers=headers,
    )
    rid = r.json()["id"]
    q = api_client.post(f"/api/v1/requirements/{rid}/clarify", json={"question": "q?"}, headers=headers)
    qid = q.json()["id"]

    # make record_event raise to force rollback
    def boom(*a, **k):
        raise RuntimeError("forced failure")

    monkeypatch.setattr(analysis_service, "record_event", boom)

    text = "Yes we need delivery by March for the bakery website online."
    try:
        resp = api_client.post(f"/api/v1/questions/{qid}/reply", json={"text": text}, headers=headers)
        assert resp.status_code == 500
    except RuntimeError:
        pass

    # verify no partial state
    db.expire_all()
    qrow = db.get(ClarificationQuestion, uuid.UUID(qid))
    assert qrow.reply_source_id is None
    assert qrow.replied_at is None


def test_evidence_rollback_on_link_failure(api_client, db, monkeypatch):
    payload, ws, pid, sid, headers = _setup(api_client)
    r = api_client.post(
        f"/api/v1/projects/{pid}/requirements",
        json={"source_id": sid, "statement": "A", "category": "functional", "status": "assumption"},
        headers=headers,
    )
    rid = r.json()["id"]
    q = api_client.post(f"/api/v1/requirements/{rid}/clarify", json={"question": "q?"}, headers=headers)
    qid = q.json()["id"]
    text = "Yes we need delivery by March for the bakery website online."
    api_client.post(f"/api/v1/questions/{qid}/reply", json={"text": text}, headers=headers)

    # make RequirementSource creation fail by monkeypatching db.add? Instead force via invalid note? 
    # We'll monkeypatch attach_reply_evidence's record_event to raise after evidence add.
    import app.api.v1.endpoints.analysis as ep
    orig = ep.attach_reply_evidence

    def patched(db, *, requirement, user, source, quote, note=None):
        def boom(*args, **kwargs):
            raise RuntimeError("forced")

        # monkeypatch tracks this assignment, so the patch is undone after the
        # test instead of leaking into later tests.
        monkeypatch.setattr(analysis_service, "record_event", boom)
        return orig(db, requirement=requirement, user=user, source=source, quote=quote, note=note)

    monkeypatch.setattr(ep, "attach_reply_evidence", patched)

    try:
        resp = api_client.post(
            f"/api/v1/requirements/{rid}/reply-evidence",
            json={"quote": "delivery by March"},
            headers=headers,
        )
        assert resp.status_code == 500
    except RuntimeError:
        pass

    # evidence should not be persisted
    from app.models import RequirementEvidence
    cnt = db.query(RequirementEvidence).filter(RequirementEvidence.requirement_id == uuid.UUID(rid)).count()
    assert cnt == 0
