"""Local, offline, CPU-only text embeddings (FastEmbed + ONNX Runtime)."""

from app.modules.embeddings.service import (
    EMBEDDING_DIMENSION,
    EmbeddingError,
    EmbeddingService,
    get_embedding_service,
    reset_embedding_service,
)

__all__ = [
    "EMBEDDING_DIMENSION",
    "EmbeddingError",
    "EmbeddingService",
    "get_embedding_service",
    "reset_embedding_service",
]
