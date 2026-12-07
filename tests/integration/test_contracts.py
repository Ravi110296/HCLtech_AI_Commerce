"""Integration contract & adapter guard tests for Person 1 / Person 2 boundaries."""

from __future__ import annotations

from datetime import date

import pytest

from ai.advisor.advisor_service import AdvisorService
from ai.advisor.schemas import AdvisorRequest
from ai.rag.answer_service import RAGService
from ai.rag.ingestion import IngestionService
from ai.rag.schemas import PolicyDocumentMetadata, RAGRequest
from ai.rag.vector_store_adapter import (
    DelegatingKnowledgeVectorStore,
    cosine_distance_to_similarity,
)
from ai.shared.exceptions import DependencyNotConfiguredError
from tests.conftest import FakeDeterministicEmbeddingService


def test_unconfigured_team_dependencies_raise_explicitly() -> None:
    """Ensure unmerged Person 1 / Person 2 dependencies fail loudly rather than silently mocking."""
    advisor = AdvisorService(llm_client=None)
    with pytest.raises(DependencyNotConfiguredError):
        advisor.recommend_plans(
            AdvisorRequest(
                query="Family of 3, ages 35, 33 and 6, INR 10 lakh cover"
            )
        )

    rag = RAGService(
        embedding_service=FakeDeterministicEmbeddingService(),
        llm_client=None,
    )
    with pytest.raises(DependencyNotConfiguredError):
        rag.answer_policy_question(
            RAGRequest(
                question="What is my waiting period?",
                authenticated_customer_id="cust-neha",
                policy_id="POL-HF-26-004581",
            )
        )

    with pytest.raises(DependencyNotConfiguredError):
        rag.answer_policy_question(
            RAGRequest(question="What is the free-look period?")
        )


def test_pgvector_cosine_distance_to_similarity_conversion() -> None:
    """Verify pgvector cosine distance conversion & DelegatingKnowledgeVectorStore."""
    assert cosine_distance_to_similarity(0.0) == 1.0
    assert cosine_distance_to_similarity(0.15) == 0.85
    assert cosine_distance_to_similarity(1.0) == 0.0
    assert cosine_distance_to_similarity(1.5) == 0.0

    stored_rows: list[dict] = []

    def has_hash(doc_id: str, version: str, content_hash: str) -> bool:
        return any(
            r["document_id"] == doc_id
            and r["version"] == version
            and r["content_hash"] == content_hash
            for r in stored_rows
        )

    def upsert(rows: list[dict]) -> int:
        stored_rows.extend(rows)
        return len(rows)

    def search(**kwargs) -> list[dict]:
        return [
            {
                "chunk_id": stored_rows[0]["chunk_id"],
                "document_id": stored_rows[0]["document_id"],
                "title": stored_rows[0]["title"],
                "doc_type": stored_rows[0]["doc_type"],
                "product_line": stored_rows[0]["product_line"],
                "plan_id": stored_rows[0]["plan_id"],
                "plan_name": stored_rows[0]["plan_name"],
                "version": stored_rows[0]["version"],
                "effective_date": stored_rows[0]["effective_date"],
                "superseded_date": stored_rows[0]["superseded_date"],
                "audience": stored_rows[0]["audience"],
                "section": stored_rows[0]["section"],
                "page_number": stored_rows[0]["page_number"],
                "text": stored_rows[0]["text"],
                "distance": 0.12,
            }
        ]

    adapter = DelegatingKnowledgeVectorStore(
        has_hash_fn=has_hash,
        upsert_fn=upsert,
        search_fn=search,
        score_is_distance=True,
    )

    from pathlib import Path
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        md = Path(td) / "guide.md"
        md.write_text("# Free Look\n## Cancellation\nFree-look period is 30 days.\n", encoding="utf-8")
        ingestor = IngestionService(
            vector_store=adapter,
            embedding_service=FakeDeterministicEmbeddingService(),
        )
        res = ingestor.ingest_policy_document(
            str(md),
            PolicyDocumentMetadata(
                document_id="doc-cancel",
                title="Cancellation Policy",
                doc_type="Policy",
                version="2026.1",
                effective_date=date(2026, 1, 1),
                audience="CUSTOMER",
            ),
        )
        assert res.chunks_created == 1

    retrieved = adapter.search_chunks([0.0] * 384, top_k=3)
    assert len(retrieved) == 1
    assert retrieved[0].similarity_score == pytest.approx(0.88, abs=1e-6)
