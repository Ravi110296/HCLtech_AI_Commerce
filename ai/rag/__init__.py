"""AI-B Policy Knowledge Assistant (RAG) package."""

from ai.rag.answer_service import RAGService
from ai.rag.embedding_service import (
    EmbeddingServiceProtocol,
    SentenceTransformerEmbeddingService,
)
from ai.rag.ingestion import IngestionService
from ai.rag.schemas import (
    DocumentChunkRecord,
    DocumentPage,
    IngestionResult,
    PolicyDocumentMetadata,
    RAGRequest,
    RAGResponse,
    RetrievedChunk,
    SourceCitation,
    TrustedPolicyContext,
)
from ai.rag.vector_store_adapter import (
    DelegatingKnowledgeVectorStore,
    KnowledgeVectorStoreProtocol,
    UnconfiguredKnowledgeVectorStore,
    cosine_distance_to_similarity,
)
from ai.rag.version_resolver import (
    PolicyContextRepositoryProtocol,
    UnconfiguredPolicyContextRepository,
)

__all__ = [
    "DelegatingKnowledgeVectorStore",
    "DocumentChunkRecord",
    "DocumentPage",
    "EmbeddingServiceProtocol",
    "IngestionResult",
    "IngestionService",
    "KnowledgeVectorStoreProtocol",
    "PolicyContextRepositoryProtocol",
    "PolicyDocumentMetadata",
    "RAGRequest",
    "RAGResponse",
    "RAGService",
    "RetrievedChunk",
    "SentenceTransformerEmbeddingService",
    "SourceCitation",
    "TrustedPolicyContext",
    "UnconfiguredKnowledgeVectorStore",
    "UnconfiguredPolicyContextRepository",
    "cosine_distance_to_similarity",
]
