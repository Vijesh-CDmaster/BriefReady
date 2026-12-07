"""Embedding service tests.

Every test injects a fake model factory: no test imports FastEmbed, loads ONNX
Runtime, reads the real model cache or touches the network.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.modules.embeddings import service as embeddings
from app.modules.embeddings.service import (
    EMBEDDING_DIMENSION,
    EMBEDDING_EMPTY_TEXT,
    EMBEDDING_MODEL_UNAVAILABLE,
    EMBEDDING_ZERO_VECTOR,
    EmbeddingError,
    EmbeddingService,
    find_cached_snapshot,
    get_embedding_service,
    reset_embedding_service,
)

FAKE_DIMENSION = 384


def _vector(seed: int, dimension: int = FAKE_DIMENSION) -> list[float]:
    """A deterministic non-zero unit-ish vector for ``seed``."""
    vector = [0.0] * dimension
    vector[seed % dimension] = 1.0
    vector[(seed + 1) % dimension] = 0.5
    return vector


class FakeModel:
    """Minimal stand-in for ``fastembed.TextEmbedding``."""

    def __init__(self) -> None:
        self.batches: list[list[str]] = []

    @property
    def call_count(self) -> int:
        return len(self.batches)

    def embed(self, texts: list[str]):  # noqa: ANN201 - mirrors FastEmbed's generator
        self.batches.append(list(texts))
        for text in texts:
            yield _vector(sum(ord(character) for character in text))


class Factory:
    """Records how often (and with what) the service asks for a model."""

    def __init__(self, model: FakeModel | None = None, raises: Exception | None = None) -> None:
        self.model = model or FakeModel()
        self.raises = raises
        self.calls: list[str] = []

    def __call__(self, snapshot_path: str):  # noqa: ANN204 - returns FakeModel
        self.calls.append(snapshot_path)
        if self.raises is not None:
            raise self.raises
        return self.model

    @property
    def call_count(self) -> int:
        return len(self.calls)


@pytest.fixture
def snapshot_dir(tmp_path: Path) -> Path:
    """A fake snapshot directory: an .onnx file is all discovery needs."""
    (tmp_path / "model_optimized.onnx").write_bytes(b"")
    return tmp_path


@pytest.fixture
def fake_service(snapshot_dir: Path) -> tuple[EmbeddingService, Factory]:
    factory = Factory()
    return EmbeddingService(model_path=snapshot_dir, model_factory=factory), factory


def test_single_text_embedding(fake_service: tuple[EmbeddingService, Factory]) -> None:
    """One text yields one vector of floats."""
    service, factory = fake_service
    vector = service.embed_text("Build an online shopping website.")

    assert isinstance(vector, list)
    assert all(isinstance(value, float) for value in vector)
    assert len(factory.model.batches) == 1
    assert factory.model.batches[0] == ["Build an online shopping website."]


def test_batch_embeddings(fake_service: tuple[EmbeddingService, Factory]) -> None:
    """Batch input yields one vector per text, in order."""
    service, factory = fake_service
    texts = [
        "Build an online shopping website with payment integration.",
        "Create an ecommerce platform with secure payments.",
        "Develop an AI-powered traffic prediction system.",
    ]
    vectors = service.embed_texts(texts)

    assert len(vectors) == 3
    assert factory.model.batches == [texts]


def test_embeddings_are_384_dimensional(
    fake_service: tuple[EmbeddingService, Factory],
) -> None:
    """The documented dimension is 384 and every vector matches it."""
    service, _factory = fake_service

    assert EMBEDDING_DIMENSION == 384
    assert service.dimension == 384
    assert all(len(vector) == 384 for vector in service.embed_texts(["a", "bb"]))


def test_cosine_similarity_values() -> None:
    """Identical, orthogonal and opposite vectors score as expected."""
    same = [1.0, 2.0, 3.0]
    assert EmbeddingService.cosine_similarity(same, same) == pytest.approx(1.0)
    assert EmbeddingService.cosine_similarity([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)
    assert EmbeddingService.cosine_similarity([1.0, 0.0], [-1.0, 0.0]) == pytest.approx(-1.0)
    # Scale-invariant: magnitude must not change the score.
    assert EmbeddingService.cosine_similarity([1.0, 2.0], [2.0, 4.0]) == pytest.approx(1.0)


def test_cosine_similarity_rejects_zero_vector() -> None:
    """A zero vector has no direction and must be rejected."""
    with pytest.raises(EmbeddingError) as excinfo:
        EmbeddingService.cosine_similarity([0.0, 0.0], [1.0, 1.0])
    assert excinfo.value.code == EMBEDDING_ZERO_VECTOR


@pytest.mark.parametrize("text", ["", "   ", "\n\t "])
def test_empty_text_is_rejected(
    fake_service: tuple[EmbeddingService, Factory], text: str
) -> None:
    """Empty and whitespace-only text never reaches the model."""
    service, factory = fake_service
    with pytest.raises(EmbeddingError) as excinfo:
        service.embed_text(text)

    assert excinfo.value.code == EMBEDDING_EMPTY_TEXT
    assert factory.call_count == 0


def test_blank_entry_in_batch_is_rejected(
    fake_service: tuple[EmbeddingService, Factory],
) -> None:
    """One blank entry rejects the whole batch before inference."""
    service, factory = fake_service
    with pytest.raises(EmbeddingError) as excinfo:
        service.embed_texts(["valid text", "  "])

    assert excinfo.value.code == EMBEDDING_EMPTY_TEXT
    assert factory.call_count == 0


def test_missing_cache_is_unavailable(tmp_path: Path) -> None:
    """A missing snapshot is a clean error, and no download is attempted."""
    factory = Factory()
    service = EmbeddingService(model_path=tmp_path / "does-not-exist", model_factory=factory)

    assert service.is_available() is False
    with pytest.raises(EmbeddingError) as excinfo:
        service.embed_text("Build a website.")

    assert excinfo.value.code == EMBEDDING_MODEL_UNAVAILABLE
    assert factory.call_count == 0
    assert service.is_loaded is False


def test_failed_load_is_reported_as_unavailable(snapshot_dir: Path) -> None:
    """An import or ONNX failure surfaces as a stable unavailable error."""
    factory = Factory(raises=RuntimeError("no onnx runtime"))
    service = EmbeddingService(model_path=snapshot_dir, model_factory=factory)

    with pytest.raises(EmbeddingError) as excinfo:
        service.embed_text("Build a website.")

    assert excinfo.value.code == EMBEDDING_MODEL_UNAVAILABLE
    assert service.is_loaded is False


def test_model_is_loaded_only_once(fake_service: tuple[EmbeddingService, Factory]) -> None:
    """Repeated calls reuse one model instance instead of reloading."""
    service, factory = fake_service

    service.embed_text("first")
    service.embed_texts(["second", "third"])
    service.compare_to_candidates("fourth", ["fifth", "sixth"])

    assert factory.call_count == 1
    assert service.is_loaded is True
    assert len(factory.model.batches) == 3


def test_compare_to_candidates_is_ranked(
    fake_service: tuple[EmbeddingService, Factory],
) -> None:
    """Candidates come back paired with a score, most similar first."""
    service, _factory = fake_service
    ranked = service.compare_to_candidates(
        "Build an online shopping website with payment integration.",
        [
            "Build an online shopping website with payment integration.",
            "Develop an AI-powered traffic prediction system.",
            "Create an ecommerce platform with secure payments.",
        ],
    )

    assert len(ranked) == 3
    texts = [text for text, _score in ranked]
    scores = [score for _text, score in ranked]
    assert texts[0] == "Build an online shopping website with payment integration."
    assert scores[0] == pytest.approx(1.0)
    assert scores == sorted(scores, reverse=True)


def test_empty_candidate_list_returns_nothing(
    fake_service: tuple[EmbeddingService, Factory],
) -> None:
    """No candidates means no work and no model load."""
    service, factory = fake_service
    assert service.compare_to_candidates("anything", []) == []
    assert factory.call_count == 0


def test_snapshot_discovery_from_hub_cache_root(tmp_path: Path) -> None:
    """A hub-cache root resolves to the snapshot holding the ONNX file."""
    snapshot = (
        tmp_path
        / "models--Qdrant--bge-small-en-v1.5-onnx-Q"
        / "snapshots"
        / "aa8f8b060edb00e03bfdd08813a2949946c8ba55"
    )
    snapshot.mkdir(parents=True)
    (snapshot / "model_optimized.onnx").write_bytes(b"")
    (tmp_path / "models--other--model").mkdir()
    (tmp_path / "models--other--model" / "snapshots").mkdir()

    assert find_cached_snapshot(tmp_path) == snapshot


def test_default_service_is_a_singleton() -> None:
    """The process-wide accessor returns the same instance every time."""
    reset_embedding_service()
    try:
        first = get_embedding_service()
        second = get_embedding_service()
        assert first is second
    finally:
        reset_embedding_service()
