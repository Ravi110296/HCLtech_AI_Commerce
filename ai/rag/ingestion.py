"""Idempotent approved policy document ingestion pipeline (AI-B)."""

from __future__ import annotations

import hashlib
from pathlib import Path

from ai.rag.chunking import chunk_document_pages
from ai.rag.document_loader import compute_content_hash, load_policy_document
from ai.rag.embedding_service import (
    EmbeddingServiceProtocol,
    SentenceTransformerEmbeddingService,
)
from ai.rag.schemas import (
    DocumentChunkRecord,
    IngestionResult,
    PolicyDocumentMetadata,
)
from ai.rag.vector_store_adapter import (
    KnowledgeVectorStoreProtocol,
    UnconfiguredKnowledgeVectorStore,
)
from ai.shared.config import AISettings, get_settings
from ai.shared.logging_utils import get_logger

logger = get_logger(__name__)


def _stable_chunk_id(
    document_id: str, version: str, content_hash: str, chunk_index: int
) -> str:
    raw = f"{document_id}::{version}::{content_hash}::{chunk_index}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


class IngestionService:
    """Ingests PDF/Markdown policy documents idempotently into the shared vector store."""

    def __init__(
        self,
        *,
        vector_store: KnowledgeVectorStoreProtocol | None = None,
        embedding_service: EmbeddingServiceProtocol | None = None,
        settings: AISettings | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.vector_store = vector_store or UnconfiguredKnowledgeVectorStore()
        self.embedding_service = embedding_service or SentenceTransformerEmbeddingService(
            self.settings
        )

    def ingest_policy_document(
        self,
        document_path: str,
        metadata: PolicyDocumentMetadata,
    ) -> IngestionResult:
        """Load, chunk, embed, and idempotently store an approved policy document."""
        validated_meta = PolicyDocumentMetadata.model_validate(metadata)
        pages = load_policy_document(document_path)
        content_hash = compute_content_hash(pages)

        if self.vector_store.has_document_hash(
            validated_meta.document_id, validated_meta.version, content_hash
        ):
            logger.info(
                "Skipping duplicate document ingestion | doc=%s | version=%s | hash=%s",
                validated_meta.document_id,
                validated_meta.version,
                content_hash[:12],
            )
            return IngestionResult(
                document_id=validated_meta.document_id,
                version=validated_meta.version,
                content_hash=content_hash,
                chunks_created=0,
                skipped_duplicate=True,
                status="SKIPPED_DUPLICATE",
            )

        text_chunks = chunk_document_pages(
            pages,
            chunk_size_tokens=self.settings.rag_chunk_size_tokens,
            chunk_overlap_tokens=self.settings.rag_chunk_overlap_tokens,
            default_section=validated_meta.title,
        )
        embeddings = self.embedding_service.embed_texts(
            [chunk.text for chunk in text_chunks]
        )

        source_file = validated_meta.source_file or Path(document_path).name
        records: list[DocumentChunkRecord] = []
        for chunk, embedding in zip(text_chunks, embeddings, strict=True):
            records.append(
                DocumentChunkRecord(
                    chunk_id=_stable_chunk_id(
                        validated_meta.document_id,
                        validated_meta.version,
                        content_hash,
                        chunk.chunk_index,
                    ),
                    document_id=validated_meta.document_id,
                    title=validated_meta.title,
                    doc_type=validated_meta.doc_type,
                    product_line=validated_meta.product_line,
                    plan_id=validated_meta.plan_id,
                    plan_name=validated_meta.plan_name,
                    version=validated_meta.version,
                    effective_date=validated_meta.effective_date,
                    superseded_date=validated_meta.superseded_date,
                    audience=validated_meta.audience,
                    section=chunk.section,
                    page_number=chunk.page_number,
                    source_file=source_file,
                    content_hash=content_hash,
                    chunk_index=chunk.chunk_index,
                    token_count=chunk.token_count,
                    text=chunk.text,
                    embedding=embedding,
                )
            )

        result = self.vector_store.upsert_document_chunks(records)
        logger.info(
            "Ingested policy document | doc=%s | version=%s | chunks=%d",
            validated_meta.document_id,
            validated_meta.version,
            result.chunks_created,
        )
        return result
