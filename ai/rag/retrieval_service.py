"""Filtered semantic retrieval and evidence-threshold validation (AI-B)."""

from __future__ import annotations

from datetime import date

from ai.rag.embedding_service import EmbeddingServiceProtocol
from ai.rag.schemas import AudienceType, RetrievedChunk
from ai.rag.vector_store_adapter import KnowledgeVectorStoreProtocol
from ai.shared.config import AISettings, get_settings


def retrieve_policy_evidence(
    *,
    question: str,
    embedding_service: EmbeddingServiceProtocol,
    vector_store: KnowledgeVectorStoreProtocol,
    audience: AudienceType,
    product_line: str = "health",
    plan_id: str | None = None,
    version: str | None = None,
    doc_type: str | None = None,
    effective_on: date | None = None,
    settings: AISettings | None = None,
) -> list[RetrievedChunk]:
    """Embed question with the exact ingestion model and query filtered pgvector store."""
    cfg = settings or get_settings()
    query_vec = embedding_service.embed_query(question)
    chunks = vector_store.search_chunks(
        query_vec,
        top_k=cfg.rag_top_k,
        product_line=product_line,
        plan_id=plan_id,
        version=version,
        audience=audience,
        doc_type=doc_type,
        effective_on=effective_on,
    )
    # Defense-in-depth: never return STAFF chunks on a CUSTOMER query
    if audience == "CUSTOMER":
        chunks = [c for c in chunks if c.audience == "CUSTOMER"]
    chunks.sort(key=lambda c: c.similarity_score, reverse=True)
    return chunks
