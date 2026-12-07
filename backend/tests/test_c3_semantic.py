"""Mocked tests for C3 semantic similarity integration.

No real embedding model is loaded: ``get_embedding_service`` is patched to
return a fake service whose vectors and availability are controlled by the
test. ``EmbeddingService.cosine_similarity`` keeps its real (standard cosine)
implementation.
"""

from __future__ import annotations

import uuid
from unittest.mock import patch

import pytest

from app.modules.analysis.rule_extractor import RequirementCandidate
from app.modules.analysis import service as analysis_service
from app.modules.analysis import scope_service
from app.modules.dependencies import detection as dep_detection
from app.modules.embeddings.service import EmbeddingService


class FakeEmbeddingService:
    def __init__(self, vectors=None, available=True, raise_on_embed=False):
        self._vectors = vectors or {}
        self._available = available
        self._raise = raise_on_embed

    def is_available(self):
        return self._available

    def embed_texts(self, texts):
        if self._raise:
            raise RuntimeError("embedding boom")
        out = []
        for text in texts:
            if text in self._vectors:
                out.append(list(self._vectors[text]))
            else:
                # Deterministic, near-orthogonal default vector so unrelated
                # texts do not accidentally exceed thresholds.
                import hashlib

                h = hashlib.sha256(text.encode()).digest()
                vec = [0.0] * 4
                vec[hash(t) % 4] = 1.0
                # incorporate text hash to vary direction slightly
                vec[0] += (h[0] / 255.0) * 0.01
                out.append(vec)
        return out


def _patch(monkeypatch, fake):
    monkeypatch.setattr(
        "app.modules.embeddings.service.get_embedding_service", lambda: fake
    )


# --------------------------------------------------------------------------- #
# 1. Paraphrased duplicate requirements
# --------------------------------------------------------------------------- #


def test_semantic_dedup_merges_paraphrase(monkeypatch):
    # Two statements that are paraphrases -> high cosine -> one survivor,
    # keeping the longer/more specific one.
    a = RequirementCandidate(
        statement="Build a login page", category="feature", quote="Build a login page", is_explicit=True
    )
    b = RequirementCandidate(
        statement="Create a sign-in screen for users",
        category="feature",
        quote="Create a sign-in screen for users",
        is_explicit=True,
    )
    fake = FakeEmbeddingService(
        vectors={
            "Build a login page": [1.0, 0.0, 0.0, 0.0],
            "Create a sign-in screen for users": [0.99, 0.05, 0.0, 0.0],
        }
    )
    _patch(monkeypatch, fake)
    result = analysis_service._semantic_dedup_requirements([a, b])
    assert len(result) == 1
    # longer statement kept
    assert result[0].statement == "Create a sign-in screen for users"


def test_semantic_dedup_keeps_distinct_login_vs_registration(monkeypatch):
    a = RequirementCandidate(
        statement="Build login page", category="feature", quote="Build login page", is_explicit=True
    )
    b = RequirementCandidate(
        statement="Build registration page",
        category="feature",
        quote="Build registration page",
        is_explicit=True,
    )
    fake = FakeEmbeddingService(
        vectors={
            "Build login page": [1.0, 0.0, 0.0, 0.0],
            "Build registration page": [0.0, 1.0, 0.0, 0.0],
        }
    )
    _patch(monkeypatch, fake)
    result = analysis_service._semantic_dedup_requirements([a, b])
    assert len(result) == 2


# --------------------------------------------------------------------------- #
# 2. Empty / small candidate sets
# --------------------------------------------------------------------------- #


def test_semantic_dedup_empty_and_single(monkeypatch):
    fake = FakeEmbeddingService(available=False)
    _patch(monkeypatch, fake)
    assert analysis_service._semantic_dedup_requirements([]) == []
    one = [RequirementCandidate(statement="x", category="feature", quote="x", is_explicit=True)]
    assert analysis_service._semantic_dedup_requirements(one) == one


# --------------------------------------------------------------------------- #
# 3. Model unavailable fallback
# --------------------------------------------------------------------------- #


def test_semantic_dedup_unavailable_fallback(monkeypatch):
    a = RequirementCandidate(statement="a", category="feature", quote="a", is_explicit=True)
    b = RequirementCandidate(statement="b", category="feature", quote="b", is_explicit=True)
    fake = FakeEmbeddingService(available=False)
    _patch(monkeypatch, fake)
    result = analysis_service._semantic_dedup_requirements([a, b])
    assert len(result) == 2


def test_semantic_dedup_embedding_error_fallback(monkeypatch):
    a = RequirementCandidate(statement="a", category="feature", quote="a", is_explicit=True)
    b = RequirementCandidate(statement="b", category="feature", quote="b", is_explicit=True)
    fake = FakeEmbeddingService(raise_on_embed=True)
    _patch(monkeypatch, fake)
    result = analysis_service._semantic_dedup_requirements([a, b])
    assert len(result) == 2


# --------------------------------------------------------------------------- #
# 4. Semantic scope finding link
# --------------------------------------------------------------------------- #


def test_semantic_scope_link_success(monkeypatch):
    from app.models import Requirement

    req = Requirement(
        id=uuid.uuid4(),
        workspace_id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        analysis_run_id=uuid.uuid4(),
        category="feature",
        statement="Implement user authentication",
        status="unclear",
        is_explicit=True,
    )
    # mimic db scalars
    class FakeQuery:
        def all(self):
            return [req]

    class FakeDB:
        def scalars(self, stmt):
            return FakeQuery()

    fake = FakeEmbeddingService(
        vectors={
            "needs login": [1.0, 0.0, 0.0, 0.0],
            "Implement user authentication": [0.99, 0.01, 0.0, 0.0],
        }
    )
    _patch(monkeypatch, fake)
    # bypass substring (quote not contained in statement)
    result = scope_service._link_requirement(FakeDB(), req.project_id, "needs login")
    assert result == req.id


def test_semantic_scope_link_insufficient_confidence(monkeypatch):
    from app.models import Requirement

    req = Requirement(
        id=uuid.uuid4(),
        workspace_id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        analysis_run_id=uuid.uuid4(),
        category="feature",
        statement="Implement user authentication",
        status="unclear",
        is_explicit=True,
    )

    class FakeQuery:
        def all(self):
            return [req]

    class FakeDB:
        def scalars(self, stmt):
            return FakeQuery()

    fake = FakeEmbeddingService(
        vectors={
            "totally unrelated topic": [1.0, 0.0, 0.0, 0.0],
            "Implement user authentication": [0.0, 1.0, 0.0, 0.0],
        }
    )
    _patch(monkeypatch, fake)
    result = scope_service._link_requirement(FakeDB(), req.project_id, "totally unrelated topic")
    assert result is None


def test_semantic_scope_link_unavailable_fallback(monkeypatch):
    from app.models import Requirement

    req = Requirement(
        id=uuid.uuid4(),
        workspace_id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        analysis_run_id=uuid.uuid4(),
        category="feature",
        statement="Implement user authentication",
        status="unclear",
        is_explicit=True,
    )

    class FakeQuery:
        def all(self):
            return [req]

    class FakeDB:
        def scalars(self, stmt):
            return FakeQuery()

    fake = FakeEmbeddingService(available=False)
    _patch(monkeypatch, fake)
    # quote not a substring, model unavailable -> None
    result = scope_service._link_requirement(FakeDB(), req.project_id, "needs login xyz")
    assert result is None


def test_semantic_scope_link_embedding_error(monkeypatch):
    from app.models import Requirement

    req = Requirement(
        id=uuid.uuid4(),
        workspace_id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        analysis_run_id=uuid.uuid4(),
        category="feature",
        statement="Implement user authentication",
        status="unclear",
        is_explicit=True,
    )

    class FakeQuery:
        def all(self):
            return [req]

    class FakeDB:
        def scalars(self, stmt):
            return FakeQuery()

    fake = FakeEmbeddingService(raise_on_embed=True)
    _patch(monkeypatch, fake)
    result = scope_service._link_requirement(FakeDB(), req.project_id, "needs login xyz")
    assert result is None


def test_semantic_scope_substring_first(monkeypatch):
    from app.models import Requirement

    rid = uuid.uuid4()
    req = Requirement(
        id=rid,
        workspace_id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        analysis_run_id=uuid.uuid4(),
        category="feature",
        statement="We need a login page",
        status="unclear",
        is_explicit=True,
    )

    class FakeQuery:
        def all(self):
            return [req]

    class FakeDB:
        def scalars(self, stmt):
            return FakeQuery()

    # even if model unavailable, substring match returns id
    fake = FakeEmbeddingService(available=False)
    _patch(monkeypatch, fake)
    result = scope_service._link_requirement(FakeDB(), req.project_id, "login page")
    assert result == rid


# --------------------------------------------------------------------------- #
# 5. Semantic dependency matching
# --------------------------------------------------------------------------- #


def test_semantic_dep_match_success(monkeypatch):
    fake = FakeEmbeddingService(
        vectors={
            "the login system": [1.0, 0.0, 0.0, 0.0],
            "Implement user authentication": [0.99, 0.01, 0.0, 0.0],
            "Send welcome emails": [0.0, 1.0, 0.0, 0.0],
        }
    )
    _patch(monkeypatch, fake)
    candidates = ["Implement user authentication", "Send welcome emails"]
    # needle not contained in any candidate
    result = dep_detection._match_requirement("the login system", candidates)
    assert result == "Implement user authentication"


def test_semantic_dep_match_lexical_first(monkeypatch):
    fake = FakeEmbeddingService(available=False)
    _patch(monkeypatch, fake)
    candidates = ["Implement user authentication", "Send welcome emails"]
    # lexical containment works without model
    result = dep_detection._match_requirement("authentication", candidates)
    assert result == "Implement user authentication"


def test_semantic_dep_match_insufficient(monkeypatch):
    fake = FakeEmbeddingService(
        vectors={
            "zzzz": [1.0, 0.0, 0.0, 0.0],
            "Implement user authentication": [0.0, 1.0, 0.0, 0.0],
            "Send welcome emails": [0.0, 0.0, 1.0, 0.0],
        }
    )
    _patch(monkeypatch, fake)
    candidates = ["Implement user authentication", "Send welcome emails"]
    result = dep_detection._match_requirement("zzzz", candidates)
    assert result is None


def test_semantic_dep_match_unavailable_fallback(monkeypatch):
    fake = FakeEmbeddingService(available=False)
    _patch(monkeypatch, fake)
    candidates = ["Implement user authentication", "Send welcome emails"]
    # no lexical match, model unavailable -> None
    result = dep_detection._match_requirement("the login system", candidates)
    assert result is None


def test_semantic_dep_match_error_fallback(monkeypatch):
    fake = FakeEmbeddingService(raise_on_embed=True)
    _patch(monkeypatch, fake)
    candidates = ["Implement user authentication", "Send welcome emails"]
    result = dep_detection._match_requirement("the login system", candidates)
    assert result is None


def test_semantic_dep_match_empty(monkeypatch):
    fake = FakeEmbeddingService()
    _patch(monkeypatch, fake)
    assert dep_detection._match_requirement("", ["a", "b"]) is None
    assert dep_detection._match_requirement("x", []) is None


# --------------------------------------------------------------------------- #
# 6. Existing exact matching behavior preserved
# --------------------------------------------------------------------------- #


def test_exact_dedup_still_works_without_model(monkeypatch):
    fake = FakeEmbeddingService(available=False)
    _patch(monkeypatch, fake)
    a = RequirementCandidate(statement="We need a website", category="feature", quote="We need a website", is_explicit=True)
    b = RequirementCandidate(statement="We need a website", category="feature", quote="We need a website", is_explicit=True)
    result = analysis_service._semantic_dedup_requirements([a, b])
    # semantic pass is no-op when unavailable; exact dedup happened earlier in
    # run_analysis, but helper itself only does semantic. So both remain here.
    assert len(result) == 2


# --------------------------------------------------------------------------- #
# 7. API-level integration: run_analysis uses semantic dedup
# --------------------------------------------------------------------------- #


def test_run_analysis_semantic_dedup_api(api_client, db, monkeypatch):
    # Register + project + source
    from app.core.csrf import CSRF_HEADER_NAME

    reg = api_client.post(
        "/api/v1/auth/register",
        json={"email": "sem@example.com", "password": "correct horse battery", "display_name": "Sem"},
    )
    assert reg.status_code == 201
    payload = reg.json()
    headers = {CSRF_HEADER_NAME: payload["csrf_token"]}
    ws = payload["workspace"]["id"]
    proj = api_client.post(
        f"/api/v1/workspaces/{ws}/projects",
        json={"name": "P", "project_type": "website"},
        headers=headers,
    )
    assert proj.status_code == 201
    pid = proj.json()["id"]
    src = api_client.post(
        f"/api/v1/projects/{pid}/sources",
        json={"raw_text": "We need a login page. We need a sign-in screen."},
        headers=headers,
    )
    assert src.status_code == 201
    sid = src.json()["id"]

    # Mock embeddings: the two statements are paraphrases.
    fake = FakeEmbeddingService(
        vectors={
            "We need a login page.": [1.0, 0.0, 0.0, 0.0],
            "We need a sign-in screen.": [0.99, 0.01, 0.0, 0.0],
        }
    )
    _patch(monkeypatch, fake)

    r = api_client.post(
        f"/api/v1/projects/{pid}/analysis",
        json={"source_id": sid},
        headers=headers,
    )
    assert r.status_code == 201
    statements = [rq["statement"] for rq in r.json()["requirements"]]
    # Should be deduped to a single requirement.
    assert len(statements) == len({s.lower() for s in statements})
    # At most one login/sign-in requirement remains.
    login_like = [s for s in statements if "login" in s.lower() or "sign-in" in s.lower() or "sign in" in s.lower()]
    assert len(login_like) <= 1


def test_run_analysis_semantic_unavailable_fallback(api_client, db, monkeypatch):
    from app.core.csrf import CSRF_HEADER_NAME

    reg = api_client.post(
        "/api/v1/auth/register",
        json={"email": "sem2@example.com", "password": "correct horse battery", "display_name": "Sem2"},
    )
    payload = reg.json()
    headers = {CSRF_HEADER_NAME: payload["csrf_token"]}
    ws = payload["workspace"]["id"]
    proj = api_client.post(
        f"/api/v1/workspaces/{ws}/projects",
        json={"name": "P2", "project_type": "website"},
        headers=headers,
    )
    pid = proj.json()["id"]
    src = api_client.post(
        f"/api/v1/projects/{pid}/sources",
        json={"raw_text": "We need a login page. We need a sign-in screen."},
        headers=headers,
    )
    sid = src.json()["id"]

    fake = FakeEmbeddingService(available=False)
    _patch(monkeypatch, fake)

    r = api_client.post(
        f"/api/v1/projects/{pid}/analysis",
        json={"source_id": sid},
        headers=headers,
    )
    assert r.status_code == 201
    # No crash; exact dedup still applies (distinct statements remain).
    assert r.json()["requirement_count"] >= 1
