"""Shared pgvector repository Protocol, similarity normalization, and adapter."""

from __future__ import annotations

from datetime import date
from typing import Any, Callable, Protocol

from ai.rag.schemas import (
    AudienceType,
    DocumentChunkRecord,
    IngestionResult,
    RetrievedChunk,
)
from ai.shared.exceptions import DependencyNotConfiguredError, RetrievalUnavailableError


def cosine_distance_to_similarity(distance: float) -> float:
    """Convert pgvector cosine distance (`<=>`, range [0, 2]) to similarity in [0.0, 1.0].

    For unit-normalized vectors, cosine_similarity = 1.0 - cosine_distance.
    Clamped to [0.0, 1.0] for threshold comparison consistency.
    """
    return round(max(0.0, min(1.0, 1.0 - float(distance))), 6)


class KnowledgeVectorStoreProtocol(Protocol):
    """Contract expected from Person 2's PostgreSQL/pgvector knowledge repository."""

    def has_document_hash(
        self, document_id: str, version: str, content_hash: str
    ) -> bool:
        """Return True if this exact document version & content hash is already indexed."""

    def upsert_document_chunks(
        self, chunks: list[DocumentChunkRecord]
    ) -> IngestionResult:
        """Idempotently store chunks and 384-d embeddings for a document version."""

    def search_chunks(
        self,
        query_embedding: list[float],
        *,
        top_k: int,
        product_line: str | None = None,
        plan_id: str | None = None,
        version: str | None = None,
        audience: AudienceType = "CUSTOMER",
        doc_type: str | None = None,
        effective_on: date | None = None,
    ) -> list[RetrievedChunk]:
        """Return top-k filtered chunks with normalized similarity_score in [0.0, 1.0]."""


class UnconfiguredKnowledgeVectorStore:
    """Explicit guard raising DependencyNotConfiguredError until Person 2 wiring is complete."""

    def has_document_hash(
        self, document_id: str, version: str, content_hash: str
    ) -> bool:
        raise DependencyNotConfiguredError(
            "KnowledgeVectorStore is not configured. Wire Person 2's PostgreSQL/pgvector "
            "repository before calling ingestion or retrieval in production."
        )

    def upsert_document_chunks(
        self, chunks: list[DocumentChunkRecord]
    ) -> IngestionResult:
        raise DependencyNotConfiguredError(
            "KnowledgeVectorStore is not configured. Wire Person 2's PostgreSQL/pgvector "
            "repository before calling ingest_policy_document() in production."
        )

    def search_chunks(
        self,
        query_embedding: list[float],
        *,
        top_k: int,
        product_line: str | None = None,
        plan_id: str | None = None,
        version: str | None = None,
        audience: AudienceType = "CUSTOMER",
        doc_type: str | None = None,
        effective_on: date | None = None,
    ) -> list[RetrievedChunk]:
        raise DependencyNotConfiguredError(
            "KnowledgeVectorStore is not configured. Wire Person 2's PostgreSQL/pgvector "
            "repository before calling answer_policy_question() in production."
        )


class DelegatingKnowledgeVectorStore:
    """Thin adapter delegating to Person 2's repository callables once integrated.

    Converts pgvector distance values to similarity scores when `score_is_distance=True`.
    """

    def __init__(
        self,
        *,
        has_hash_fn: Callable[[str, str, str], bool],
        upsert_fn: Callable[[list[dict[str, Any]]], int],
        search_fn: Callable[..., list[dict[str, Any]]],
        score_is_distance: bool = True,
    ) -> None:
        self._has_hash_fn = has_hash_fn
        self._upsert_fn = upsert_fn
        self._search_fn = search_fn
        self._score_is_distance = score_is_distance

    def has_document_hash(
        self, document_id: str, version: str, content_hash: str
    ) -> bool:
        try:
            return bool(self._has_hash_fn(document_id, version, content_hash))
        except Exception as exc:
            raise RetrievalUnavailableError(f"Vector store hash check failed: {exc}") from exc

    def upsert_document_chunks(
        self, chunks: list[DocumentChunkRecord]
    ) -> IngestionResult:
        if not chunks:
            raise ValueError("Cannot upsert empty chunk list.")
        first = chunks[0]
        try:
            created = int(self._upsert_fn([c.model_dump() for c in chunks]))
        except Exception as exc:
            raise RetrievalUnavailableError(f"Vector store upsert failed: {exc}") from exc
        return IngestionResult(
            document_id=first.document_id,
            version=first.version,
            content_hash=first.content_hash,
            chunks_created=created,
            skipped_duplicate=False,
            status="INGESTED",
        )

    def search_chunks(
        self,
        query_embedding: list[float],
        *,
        top_k: int,
        product_line: str | None = None,
        plan_id: str | None = None,
        version: str | None = None,
        audience: AudienceType = "CUSTOMER",
        doc_type: str | None = None,
        effective_on: date | None = None,
    ) -> list[RetrievedChunk]:
        try:
            raw_rows = self._search_fn(
                query_embedding=query_embedding,
                top_k=top_k,
                product_line=product_line,
                plan_id=plan_id,
                version=version,
                audience=audience,
                doc_type=doc_type,
                effective_on=effective_on,
            )
        except Exception as exc:
            raise RetrievalUnavailableError(f"Vector store search failed: {exc}") from exc

        results: list[RetrievedChunk] = []
        for row in raw_rows:
            data = dict(row)
            if "similarity_score" not in data and "distance" in data:
                data["similarity_score"] = cosine_distance_to_similarity(data.pop("distance"))
            elif "similarity_score" in data and self._score_is_distance:
                data["similarity_score"] = cosine_distance_to_similarity(
                    data["similarity_score"]
                )
            results.append(RetrievedChunk.model_validate(data))
        return results
