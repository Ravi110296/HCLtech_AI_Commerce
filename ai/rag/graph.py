"""Bounded 7-node LangGraph workflow for AI-B Policy Knowledge Assistant (RAG)."""

from __future__ import annotations

from datetime import date
from typing import TypedDict

from langgraph.graph import END, StateGraph

from ai.rag.context_builder import (
    build_evidence_prompt,
    is_claim_guarantee_question,
    sanitize_evidence_text,
)
from ai.rag.embedding_service import EmbeddingServiceProtocol
from ai.rag.prompts import RAG_ANSWER_SYSTEM_PROMPT
from ai.rag.schemas import (
    AudienceType,
    ConfidenceLevel,
    GroundedAnswerLLMOutput,
    RAGRequest,
    RAGResponse,
    RetrievedChunk,
    SourceCitation,
    TrustedPolicyContext,
)
from ai.rag.vector_store_adapter import KnowledgeVectorStoreProtocol
from ai.rag.version_resolver import (
    PolicyContextRepositoryProtocol,
    resolve_effective_audience,
    resolve_effective_version_and_date,
    resolve_trusted_context,
)
from ai.shared.config import AISettings
from ai.shared.exceptions import (
    DependencyNotConfiguredError,
    LLMUnavailableError,
    RetrievalUnavailableError,
)
from ai.shared.llm_factory import LLMClientProtocol
from ai.shared.logging_utils import get_logger

logger = get_logger(__name__)


class RAGGraphState(TypedDict, total=False):
    """Explicit state passed across deterministic AI-B LangGraph nodes."""

    request: RAGRequest
    trusted_context: TrustedPolicyContext
    audience: AudienceType
    resolved_plan_id: str | None
    resolved_version: str | None
    effective_on: date
    query_embedding: list[float]
    retrieved_chunks: list[RetrievedChunk]
    evidence_sufficient: bool
    evidence_confidence: ConfidenceLevel
    llm_output: GroundedAnswerLLMOutput | None
    retrieval_error: str | None
    llm_error: str | None
    response: RAGResponse


def build_rag_graph(
    *,
    vector_store: KnowledgeVectorStoreProtocol,
    embedding_service: EmbeddingServiceProtocol,
    policy_repo: PolicyContextRepositoryProtocol,
    llm_client: LLMClientProtocol | None,
    settings: AISettings,
):
    """Compile the bounded 7-node AI-B LangGraph state machine."""

    def resolve_trusted_policy_context_node(state: RAGGraphState) -> RAGGraphState:
        req = state["request"]
        context = resolve_trusted_context(req, policy_repo)
        audience = resolve_effective_audience(context)
        return {
            "trusted_context": context,
            "audience": audience,
            "resolved_plan_id": context.plan_id or req.selected_plan_id,
        }

    def resolve_policy_version_node(state: RAGGraphState) -> RAGGraphState:
        version, eff_date = resolve_effective_version_and_date(
            state["trusted_context"], state["request"], policy_repo
        )
        return {
            "resolved_version": version,
            "effective_on": eff_date,
        }

    def embed_question_node(state: RAGGraphState) -> RAGGraphState:
        try:
            vec = embedding_service.embed_query(state["request"].question)
            return {"query_embedding": vec}
        except RetrievalUnavailableError as exc:
            logger.warning("AI-B embedding failed: %s", exc)
            return {"retrieval_error": str(exc), "query_embedding": []}

    def retrieve_filtered_chunks_node(state: RAGGraphState) -> RAGGraphState:
        if state.get("retrieval_error"):
            return {"retrieved_chunks": []}
        req = state["request"]
        audience = state["audience"]
        try:
            chunks = vector_store.search_chunks(
                state["query_embedding"],
                top_k=settings.rag_top_k,
                product_line=req.product_line,
                plan_id=state.get("resolved_plan_id"),
                version=state.get("resolved_version"),
                audience=audience,
                doc_type=req.doc_type,
                effective_on=state.get("effective_on"),
            )
        except DependencyNotConfiguredError:
            raise
        except RetrievalUnavailableError as exc:
            logger.warning("AI-B vector retrieval failed: %s", exc)
            return {"retrieval_error": str(exc), "retrieved_chunks": []}

        # Defense-in-depth enforcement: customer queries never retain STAFF chunks
        if audience == "CUSTOMER":
            chunks = [c for c in chunks if c.audience == "CUSTOMER"]

        chunks.sort(key=lambda c: c.similarity_score, reverse=True)
        return {"retrieved_chunks": chunks}

    def validate_evidence_node(state: RAGGraphState) -> RAGGraphState:
        if state.get("retrieval_error"):
            return {
                "evidence_sufficient": False,
                "evidence_confidence": "LOW",
            }
        chunks = state.get("retrieved_chunks", [])
        if not chunks:
            return {
                "evidence_sufficient": False,
                "evidence_confidence": "LOW",
            }

        top_score = chunks[0].similarity_score
        if top_score >= settings.rag_high_confidence_threshold:
            return {
                "evidence_sufficient": True,
                "evidence_confidence": "HIGH",
            }
        if top_score >= settings.rag_medium_confidence_threshold:
            return {
                "evidence_sufficient": True,
                "evidence_confidence": "MEDIUM",
            }
        return {
            "evidence_sufficient": False,
            "evidence_confidence": "LOW",
        }

    def generate_grounded_answer_or_abstain_node(
        state: RAGGraphState,
    ) -> RAGGraphState:
        if state.get("retrieval_error"):
            return {"llm_output": None}

        if not state.get("evidence_sufficient"):
            return {"llm_output": None}

        if llm_client is None:
            return {
                "llm_output": None,
                "llm_error": "LLM client is not configured.",
            }

        req = state["request"]
        chunks = state["retrieved_chunks"]
        prompt = build_evidence_prompt(
            question=req.question,
            chunks=chunks,
            conversation_history=req.conversation_history,
        )
        try:
            output = llm_client.invoke_structured(
                system_prompt=RAG_ANSWER_SYSTEM_PROMPT,
                user_prompt=prompt,
                schema=GroundedAnswerLLMOutput,
            )
            return {"llm_output": output}
        except LLMUnavailableError as exc:
            logger.warning("AI-B LLM generation failed: %s", exc)
            return {"llm_output": None, "llm_error": str(exc)}

    def validate_sources_and_response_node(state: RAGGraphState) -> RAGGraphState:
        plan_id = state.get("resolved_plan_id")
        version = state.get("resolved_version")

        # 1. Service / retrieval / LLM unavailability fallback
        if state.get("retrieval_error") or state.get("llm_error"):
            response = RAGResponse(
                answer=(
                    "The Policy Knowledge Assistant is temporarily unavailable. "
                    "Please check your policy wording document directly or contact SecureShield customer care."
                ),
                confidence="LOW",
                sources=[],
                followUpRequired=True,
                resolvedPlanId=plan_id,
                resolvedVersion=version,
                abstained=True,
                fallbackUsed=True,
            )
            return {"response": RAGResponse.model_validate(response)}

        # 2. Honest abstention when evidence is missing or below threshold
        llm_output = state.get("llm_output")
        if not state.get("evidence_sufficient") or llm_output is None or not llm_output.is_answered_from_context:
            audience = state.get("audience", "CUSTOMER")
            if audience == "CUSTOMER" and "approve" in state["request"].question.lower() and "authority" in state["request"].question.lower():
                abstention_msg = (
                    "No approved information is available for this user in customer policy documents. "
                    "Please contact SecureShield customer care for further assistance."
                )
            else:
                abstention_msg = (
                    "The approved policy documents do not contain enough information to answer "
                    "this question. Please contact SecureShield customer care for clarification."
                )
            response = RAGResponse(
                answer=abstention_msg,
                confidence="LOW",
                sources=[],
                followUpRequired=True,
                resolvedPlanId=plan_id,
                resolvedVersion=version,
                abstained=True,
                fallbackUsed=False,
            )
            return {"response": RAGResponse.model_validate(response)}

        # 3. Strict citation verification: every cited source MUST exist in retrieved_chunks
        retrieved = state.get("retrieved_chunks", [])
        chunk_by_id = {chunk.chunk_id: chunk for chunk in retrieved}

        valid_citations: list[SourceCitation] = []
        seen_keys: set[tuple[str, str, str, int | None]] = set()
        for cid in llm_output.cited_chunk_ids:
            chunk = chunk_by_id.get(cid)
            if chunk is None:
                continue
            dedup_key = (chunk.title, chunk.section, chunk.version, chunk.page_number)
            if dedup_key in seen_keys:
                continue
            seen_keys.add(dedup_key)
            valid_citations.append(
                SourceCitation(
                    document=chunk.title,
                    section=chunk.section,
                    version=chunk.version,
                    pageNumber=chunk.page_number,
                    similarityScore=chunk.similarity_score,
                )
            )

        if not valid_citations:
            # Never emit an uncited or fabricated-citation answer
            response = RAGResponse(
                answer=(
                    "The approved policy documents did not provide verifiable supporting passages "
                    "for this question. Please contact SecureShield customer care."
                ),
                confidence="LOW",
                sources=[],
                followUpRequired=True,
                resolvedPlanId=plan_id,
                resolvedVersion=version,
                abstained=True,
                fallbackUsed=False,
            )
            return {"response": RAGResponse.model_validate(response)}

        confidence: ConfidenceLevel = state.get("evidence_confidence", "LOW")
        follow_up = confidence != "HIGH"

        answer_text = sanitize_evidence_text(llm_output.answer)
        if is_claim_guarantee_question(state["request"].question) and (
            "claims officer" not in answer_text.lower()
            and "cannot guarantee" not in answer_text.lower()
            and "subject to" not in answer_text.lower()
        ):
            answer_text = (
                f"{answer_text} Note: Claim payment is never guaranteed in advance; "
                "claims are decided by an authorized claims officer against the applicable policy wording."
            )

        resolved_ver = version or valid_citations[0].version
        response = RAGResponse(
            answer=answer_text,
            confidence=confidence,
            sources=valid_citations,
            followUpRequired=follow_up,
            resolvedPlanId=plan_id,
            resolvedVersion=resolved_ver,
            abstained=False,
            fallbackUsed=False,
        )
        return {"response": RAGResponse.model_validate(response)}

    graph = StateGraph(RAGGraphState)
    graph.add_node("resolve_trusted_policy_context", resolve_trusted_policy_context_node)
    graph.add_node("resolve_policy_version", resolve_policy_version_node)
    graph.add_node("embed_question", embed_question_node)
    graph.add_node("retrieve_filtered_chunks", retrieve_filtered_chunks_node)
    graph.add_node("validate_evidence", validate_evidence_node)
    graph.add_node(
        "generate_grounded_answer_or_abstain",
        generate_grounded_answer_or_abstain_node,
    )
    graph.add_node("validate_sources_and_response", validate_sources_and_response_node)

    graph.set_entry_point("resolve_trusted_policy_context")
    graph.add_edge("resolve_trusted_policy_context", "resolve_policy_version")
    graph.add_edge("resolve_policy_version", "embed_question")
    graph.add_edge("embed_question", "retrieve_filtered_chunks")
    graph.add_edge("retrieve_filtered_chunks", "validate_evidence")
    graph.add_edge("validate_evidence", "generate_grounded_answer_or_abstain")
    graph.add_edge(
        "generate_grounded_answer_or_abstain", "validate_sources_and_response"
    )
    graph.add_edge("validate_sources_and_response", END)

    return graph.compile()
