"""Sentence-Transformers embedding service (all-MiniLM-L6-v2, 384 dims)."""

from __future__ import annotations

import re
from typing import Protocol

from ai.shared.config import AISettings, get_settings
from ai.shared.exceptions import RetrievalUnavailableError
from ai.shared.logging_utils import get_logger

logger = get_logger(__name__)
_WHITESPACE_RE = re.compile(r"\s+")


def preprocess_for_embedding(text: str) -> str:
    """Apply identical text normalization at both ingestion and query time."""
    return _WHITESPACE_RE.sub(" ", text).strip()


class EmbeddingServiceProtocol(Protocol):
    """Protocol implemented by SentenceTransformerEmbeddingService and test doubles."""

    @property
    def dimension(self) -> int:
        """Expected vector dimensionality (384 for all-MiniLM-L6-v2)."""

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Generate normalized embeddings for a batch of texts."""

    def embed_query(self, text: str) -> list[float]:
        """Generate a normalized embedding for a single query string."""


class SentenceTransformerEmbeddingService:
    """Local sentence-transformers embedding adapter using all-MiniLM-L6-v2."""

    def __init__(self, settings: AISettings | None = None) -> None:
        self.settings = settings or get_settings()
        self._model = None

    @property
    def dimension(self) -> int:
        return self.settings.embedding_dimension

    def _get_model(self):
        if self._model is None:
            try:
                from sentence_transformers import SentenceTransformer

                self._model = SentenceTransformer(self.settings.embedding_model_name)
            except Exception as exc:
                logger.warning("Failed to load embedding model: %s", exc)
                raise RetrievalUnavailableError(
                    f"Embedding model '{self.settings.embedding_model_name}' unavailable: {exc}"
                ) from exc
        return self._model

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        cleaned = [preprocess_for_embedding(t) for t in texts]
        model = self._get_model()
        try:
            vectors = model.encode(
                cleaned,
                normalize_embeddings=True,
                convert_to_numpy=True,
                show_progress_bar=False,
            )
        except Exception as exc:
            raise RetrievalUnavailableError(f"Embedding generation failed: {exc}") from exc

        result = [vec.tolist() for vec in vectors]
        for vec in result:
            if len(vec) != self.dimension:
                raise RetrievalUnavailableError(
                    f"Expected {self.dimension}-dimensional embedding, got {len(vec)}."
                )
        return result

    def embed_query(self, text: str) -> list[float]:
        vectors = self.embed_texts([text])
        if not vectors:
            raise RetrievalUnavailableError("Failed to embed empty query.")
        return vectors[0]
