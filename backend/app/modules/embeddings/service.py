"""Local embedding generation (FastEmbed + ONNX Runtime, CPU only, offline).

Design rules:

* **Nothing is downloaded.** The loader forces Hugging Face's offline mode and
  points FastEmbed at an already-cached snapshot via ``specific_model_path``.
  A missing cache is a clean :class:`EmbeddingError`, never a silent fetch.
* **Optional infrastructure.** Importing this module must work without
  FastEmbed installed, so the heavy imports happen inside the loader. Every
  failure becomes an :class:`EmbeddingError` with a stable code.
* **One model per process.** The model is loaded lazily, behind a lock, and
  reused for every call.
* **CPU only**, 384 dimensions (``BAAI/bge-small-en-v1.5``).
* No vector store, no persistence, no HTTP surface: this is the embedding
  foundation only.
"""

from __future__ import annotations

import math
import os
import threading
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Any

#: Vector width produced by BAAI/bge-small-en-v1.5.
EMBEDDING_DIMENSION = 384

#: Model whose cached ONNX export is loaded.
DEFAULT_MODEL_NAME = "BAAI/bge-small-en-v1.5"

#: CPU execution provider; no CUDA/DirectML is ever requested.
CPU_PROVIDER = "CPUExecutionProvider"

#: Override the cache location (a snapshot directory or a hub-cache root).
MODEL_PATH_ENV = "BRIEFREADY_EMBEDDING_MODEL_PATH"

#: Stable error codes, mirroring the ``AiError`` convention.
EMBEDDING_MODEL_UNAVAILABLE = "EMBEDDING_MODEL_UNAVAILABLE"
EMBEDDING_EMPTY_TEXT = "EMBEDDING_EMPTY_TEXT"
EMBEDDING_DIMENSION_MISMATCH = "EMBEDDING_DIMENSION_MISMATCH"
EMBEDDING_ZERO_VECTOR = "EMBEDDING_ZERO_VECTOR"
EMBEDDING_BATCH_MISMATCH = "EMBEDDING_BATCH_MISMATCH"


class EmbeddingError(RuntimeError):
    """Raised when embedding is unavailable or the input is unusable."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _is_snapshot(path: Path) -> bool:
    """True when ``path`` looks like a FastEmbed/ONNX snapshot directory."""
    if not path.is_dir():
        return False
    return any(child.suffix == ".onnx" for child in path.iterdir() if child.is_file())


def find_cached_snapshot(
    root: str | Path | None, model_name: str = DEFAULT_MODEL_NAME
) -> Path | None:
    """Locate an already-cached model snapshot under ``root``.

    ``root`` may be the snapshot directory itself or a Hugging Face hub cache
    root (``models--Qdrant--bge-small-en-v1.5-onnx-Q/snapshots/<rev>``). Returns
    ``None`` when nothing usable is present - never triggers a download.
    """
    if root is None:
        return None
    base = Path(root)
    if _is_snapshot(base):
        return base
    if not base.is_dir():
        return None

    fragment = model_name.split("/")[-1].lower()
    snapshots = [p for p in base.glob("**/snapshots/*") if _is_snapshot(p)]
    matching = [p for p in snapshots if fragment in str(p).lower()]
    chosen = matching or snapshots
    return sorted(chosen)[-1] if chosen else None


def default_cache_root() -> Path | None:
    """The documented local model location, if the platform exposes one."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if not local_app_data:
        return None
    return Path(local_app_data) / "BriefReadyAI" / "models"


def _load_fastembed(model_name: str, snapshot: Path) -> Any:
    """Load the cached ONNX model with FastEmbed, offline and on CPU."""
    # Forced, not defaulted: no call in this process may reach the network.
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"

    from fastembed import TextEmbedding  # imported late: optional dependency

    return TextEmbedding(
        model_name=model_name,
        specific_model_path=str(snapshot),
        providers=[CPU_PROVIDER],
    )


ModelFactory = Callable[[str], Any]


class EmbeddingService:
    """Generate and compare embeddings with one lazily loaded local model."""

    def __init__(
        self,
        *,
        model_name: str = DEFAULT_MODEL_NAME,
        model_path: str | Path | None = None,
        model_factory: ModelFactory | None = None,
    ) -> None:
        self._model_name = model_name
        self._explicit_path = Path(model_path) if model_path is not None else None
        self._model_factory = model_factory
        self._model: Any | None = None
        self._lock = threading.Lock()

    # -- introspection ---------------------------------------------------

    @property
    def model_name(self) -> str:
        """Name of the model this service loads."""
        return self._model_name

    @property
    def dimension(self) -> int:
        """Vector width every embedding is validated against."""
        return EMBEDDING_DIMENSION

    @property
    def is_loaded(self) -> bool:
        """True once the model instance exists in this process."""
        return self._model is not None

    def resolve_model_path(self) -> Path | None:
        """Return the cached snapshot to load, or ``None`` when unavailable."""
        if self._explicit_path is not None:
            return find_cached_snapshot(self._explicit_path, self._model_name)

        override = os.environ.get(MODEL_PATH_ENV)
        if override:
            return find_cached_snapshot(override, self._model_name)

        return find_cached_snapshot(default_cache_root(), self._model_name)

    def is_available(self) -> bool:
        """True when a cached snapshot exists (does not load the model)."""
        return self.resolve_model_path() is not None

    # -- loading ---------------------------------------------------------

    def _ensure_model(self) -> Any:
        """Return the single model instance, loading it on first use."""
        if self._model is not None:
            return self._model

        with self._lock:
            if self._model is not None:  # another thread won the race
                return self._model

            snapshot = self.resolve_model_path()
            if snapshot is None:
                raise EmbeddingError(
                    EMBEDDING_MODEL_UNAVAILABLE,
                    "No cached embedding model was found locally; "
                    "model files are never downloaded automatically.",
                )

            try:
                if self._model_factory is not None:
                    model = self._model_factory(str(snapshot))
                else:
                    model = _load_fastembed(self._model_name, snapshot)
            except EmbeddingError:
                raise
            except Exception as exc:  # ImportError, ONNX failure, corrupt cache
                raise EmbeddingError(
                    EMBEDDING_MODEL_UNAVAILABLE,
                    "The cached embedding model could not be loaded "
                    f"({type(exc).__name__}).",
                ) from exc

            if model is None:
                raise EmbeddingError(
                    EMBEDDING_MODEL_UNAVAILABLE,
                    "The embedding model factory returned no model.",
                )

            self._model = model
            return self._model

    # -- validation ------------------------------------------------------

    @staticmethod
    def validate_text(text: str) -> str:
        """Reject non-strings, empty strings and whitespace-only text."""
        if not isinstance(text, str):
            raise EmbeddingError(
                EMBEDDING_EMPTY_TEXT, "Embedding text must be a string."
            )
        if not text.strip():
            raise EmbeddingError(
                EMBEDDING_EMPTY_TEXT,
                "Embedding text must not be empty or whitespace-only.",
            )
        return text

    # -- embedding -------------------------------------------------------

    def embed_text(self, text: str) -> list[float]:
        """Return the 384-dimensional embedding of one text."""
        return self.embed_texts([text])[0]

    def embed_texts(self, texts: Iterable[str]) -> list[list[float]]:
        """Return one 384-dimensional embedding per text, in input order."""
        items = [self.validate_text(text) for text in texts]
        if not items:
            return []

        model = self._ensure_model()
        try:
            raw = list(model.embed(items))
        except Exception as exc:
            raise EmbeddingError(
                EMBEDDING_MODEL_UNAVAILABLE,
                f"Embedding inference failed ({type(exc).__name__}).",
            ) from exc

        vectors = [[float(value) for value in vector] for vector in raw]
        if len(vectors) != len(items):
            raise EmbeddingError(
                EMBEDDING_BATCH_MISMATCH,
                "The model returned a different number of vectors than inputs.",
            )
        for vector in vectors:
            if len(vector) != EMBEDDING_DIMENSION:
                raise EmbeddingError(
                    EMBEDDING_DIMENSION_MISMATCH,
                    f"Expected {EMBEDDING_DIMENSION}-dimensional vectors, "
                    f"got {len(vector)}.",
                )
        return vectors

    # -- comparison ------------------------------------------------------

    @staticmethod
    def cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
        """Return the cosine similarity of two embeddings in ``[-1, 1]``."""
        a = [float(value) for value in left]
        b = [float(value) for value in right]
        if not a or not b:
            raise EmbeddingError(
                EMBEDDING_DIMENSION_MISMATCH, "Embeddings must not be empty."
            )
        if len(a) != len(b):
            raise EmbeddingError(
                EMBEDDING_DIMENSION_MISMATCH,
                f"Embedding dimensions differ ({len(a)} vs {len(b)}).",
            )

        dot = sum(x * y for x, y in zip(a, b))
        norm_a = math.sqrt(sum(x * x for x in a))
        norm_b = math.sqrt(sum(y * y for y in b))
        if norm_a == 0.0 or norm_b == 0.0:
            raise EmbeddingError(
                EMBEDDING_ZERO_VECTOR, "Cosine similarity is undefined for a zero vector."
            )
        return dot / (norm_a * norm_b)

    def compare_to_candidates(
        self, text: str, candidates: Iterable[str]
    ) -> list[tuple[str, float]]:
        """Rank ``candidates`` by similarity to ``text``, most similar first."""
        items = [self.validate_text(candidate) for candidate in candidates]
        if not items:
            return []

        vectors = self.embed_texts([text, *items])
        base, rest = vectors[0], vectors[1:]
        scored = [
            (candidate, self.cosine_similarity(base, vector))
            for candidate, vector in zip(items, rest)
        ]
        scored.sort(key=lambda pair: pair[1], reverse=True)
        return scored


_default_service: EmbeddingService | None = None
_default_lock = threading.Lock()


def get_embedding_service(**kwargs: Any) -> EmbeddingService:
    """Return the process-wide embedding service, creating it once."""
    global _default_service
    if _default_service is None:
        with _default_lock:
            if _default_service is None:
                _default_service = EmbeddingService(**kwargs)
    return _default_service


def reset_embedding_service() -> None:
    """Drop the process-wide service (test and shutdown helper)."""
    global _default_service
    with _default_lock:
        _default_service = None


__all__ = [
    "CPU_PROVIDER",
    "DEFAULT_MODEL_NAME",
    "EMBEDDING_BATCH_MISMATCH",
    "EMBEDDING_DIMENSION",
    "EMBEDDING_DIMENSION_MISMATCH",
    "EMBEDDING_EMPTY_TEXT",
    "EMBEDDING_MODEL_UNAVAILABLE",
    "EMBEDDING_ZERO_VECTOR",
    "EmbeddingError",
    "EmbeddingService",
    "MODEL_PATH_ENV",
    "default_cache_root",
    "find_cached_snapshot",
    "get_embedding_service",
    "reset_embedding_service",
]
