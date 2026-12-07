"""Public service entry point for AI-B Policy Knowledge Assistant (RAG)."""

from __future__ import annotations

import time

from ai.rag.embedding_service import (
    EmbeddingServiceProtocol,
    SentenceTransformerEmbeddingService,
)
from ai.rag.graph import build_rag_graph
from ai.rag.schemas import RAGRequest, RAGResponse
from ai.rag.vector_store_adapter import (
    KnowledgeVectorStoreProtocol,
    UnconfiguredKnowledgeVectorStore,
)
from ai.rag.version_resolver import (
    PolicyContextRepositoryProtocol,
    UnconfiguredPolicyContextRepository,
)
from ai.shared.config import AISettings, get_settings
from ai.shared.llm_factory import LLMClientProtocol, build_default_llm_client
from ai.shared.logging_utils import get_logger, mask_pii

logger = get_logger(__name__)


class RAGService:
    """Stable callable service consumed by Person 1's frontend / API layer."""

    def __init__(
        self,
        *,
        vector_store: KnowledgeVectorStoreProtocol | None = None,
        embedding_service: EmbeddingServiceProtocol | None = None,
        policy_repo: PolicyContextRepositoryProtocol | None = None,
        llm_client: LLMClientProtocol | None = None,
        settings: AISettings | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.vector_store = vector_store or UnconfiguredKnowledgeVectorStore()
        self.embedding_service = embedding_service or SentenceTransformerEmbeddingService(
            self.settings
        )
        self.policy_repo = policy_repo or UnconfiguredPolicyContextRepository()
        self.llm_client = (
            llm_client
            if llm_client is not None
            else build_default_llm_client(self.settings)
        )
        self._graph = build_rag_graph(
            vector_store=self.vector_store,
            embedding_service=self.embedding_service,
            policy_repo=self.policy_repo,
            llm_client=self.llm_client,
            settings=self.settings,
        )

    def answer_policy_question(self, request: RAGRequest) -> RAGResponse:
        """Validate request, execute AI-B LangGraph, and return grounded RAGResponse."""
        validated_req = RAGRequest.model_validate(request)
        start = time.perf_counter()
        result_state = self._graph.invoke({"request": validated_req})
        response = RAGResponse.model_validate(result_state["response"])
        latency_ms = int((time.perf_counter() - start) * 1000)
        logger.info(
            "AI-B answer_policy_question completed | confidence=%s | abstained=%s | "
            "sources=%d | version=%s | latency_ms=%d | question=%s",
            response.confidence,
            response.abstained,
            len(response.sources),
            response.resolvedVersion,
            latency_ms,
            mask_pii(validated_req.question),
        )
        return response
