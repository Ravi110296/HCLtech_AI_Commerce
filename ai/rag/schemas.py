"""Pydantic schemas for AI-B Policy Knowledge Assistant (RAG)."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

AudienceType = Literal["CUSTOMER", "STAFF"]
UserRole = Literal["CUSTOMER", "STAFF", "ADMIN"]
ConfidenceLevel = Literal["HIGH", "MEDIUM", "LOW"]


class PolicyDocumentMetadata(BaseModel):
    """Metadata required when ingesting an approved policy/knowledge document."""

    document_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    doc_type: str = Field(..., min_length=1)
    product_line: str = Field(default="health", min_length=1)
    plan_id: str | None = None
    plan_name: str | None = None
    version: str = Field(..., min_length=1)
    effective_date: date
    superseded_date: date | None = None
    status: Literal["ACTIVE", "SUPERSEDED", "DRAFT"] = "ACTIVE"
    audience: AudienceType = "CUSTOMER"
    source_file: str | None = None


class DocumentPage(BaseModel):
    """Extracted document page/text segment preserving page number where available."""

    text: str
    page_number: int | None = Field(default=None, ge=1)


class DocumentChunkRecord(BaseModel):
    """Chunk + metadata + 384-d embedding persisted in the shared vector repository."""

    chunk_id: str
    document_id: str
    title: str
    doc_type: str
    product_line: str
    plan_id: str | None = None
    plan_name: str | None = None
    version: str
    effective_date: date
    superseded_date: date | None = None
    audience: AudienceType
    section: str
    page_number: int | None = None
    source_file: str | None = None
    content_hash: str
    chunk_index: int = Field(ge=0)
    token_count: int = Field(ge=1)
    text: str
    embedding: list[float] = Field(..., min_length=1)


class RetrievedChunk(BaseModel):
    """Chunk returned by similarity search with normalized similarity score."""

    chunk_id: str
    document_id: str
    title: str
    doc_type: str
    product_line: str = "health"
    plan_id: str | None = None
    plan_name: str | None = None
    version: str
    effective_date: date | None = None
    superseded_date: date | None = None
    audience: AudienceType = "CUSTOMER"
    section: str
    page_number: int | None = None
    text: str
    similarity_score: float = Field(..., ge=0.0, le=1.0)


class IngestionResult(BaseModel):
    """Outcome of idempotent policy document ingestion."""

    document_id: str
    version: str
    content_hash: str
    chunks_created: int = Field(ge=0)
    skipped_duplicate: bool = False
    status: Literal["INGESTED", "SKIPPED_DUPLICATE"]


class TrustedPolicyContext(BaseModel):
    """Authenticated customer & policy context resolved from trusted core services."""

    customer_id: str | None = None
    role: UserRole = "CUSTOMER"
    policy_id: str | None = None
    plan_id: str | None = None
    plan_name: str | None = None
    policy_start_date: date | None = None
    wording_version: str | None = None


class RAGRequest(BaseModel):
    """Input contract for AI-B `answer_policy_question`."""

    question: str = Field(..., min_length=1, max_length=2000)
    authenticated_customer_id: str | None = None
    authenticated_role: UserRole = "CUSTOMER"
    policy_id: str | None = None
    selected_plan_id: str | None = None
    selected_plan_name: str | None = None
    product_line: str = "health"
    doc_type: str | None = None
    as_of_date: date | None = None
    conversation_history: list[dict[str, str]] = Field(default_factory=list)


class SourceCitation(BaseModel):
    """Citation referencing an actually retrieved chunk."""

    document: str
    section: str
    version: str
    pageNumber: int | None = None
    similarityScore: float | None = Field(default=None, ge=0.0, le=1.0)


class GroundedAnswerLLMOutput(BaseModel):
    """Structured LLM output enforcing chunk-ID citation traceability."""

    answer: str
    cited_chunk_ids: list[str] = Field(default_factory=list)
    is_answered_from_context: bool = True


class RAGResponse(BaseModel):
    """Stable validated output contract for AI-B Policy Knowledge Assistant."""

    answer: str
    confidence: ConfidenceLevel
    sources: list[SourceCitation] = Field(default_factory=list)
    followUpRequired: bool
    resolvedPlanId: str | None = None
    resolvedVersion: str | None = None
    abstained: bool = False
    fallbackUsed: bool = False
