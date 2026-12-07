"""Bounded LangGraph workflow for AI-A Hybrid Insurance Plan Recommender."""

from __future__ import annotations

from typing import TypedDict

from langgraph.graph import END, StateGraph

from ai.advisor.catalogue_adapter import (
    InteractionRepositoryProtocol,
    PlanCatalogueRepositoryProtocol,
    normalize_plan_record,
)
from ai.advisor.collaborative_ranker import (
    CollaborativeScoreResult,
    compute_collaborative_scores,
)
from ai.advisor.content_ranker import ContentScoreResult, filter_and_score_plans
from ai.advisor.extraction import extract_requirements
from ai.advisor.hybrid_ranker import build_ranked_recommendations
from ai.advisor.premium_adapter import PremiumCalculatorProtocol
from ai.advisor.schemas import (
    AdvisorRequest,
    AdvisorResponse,
    ExcludedPlanItem,
    ExtractedRequirement,
    InteractionRecord,
    PlanSummary,
    PremiumQuoteRequest,
    PremiumQuoteResult,
)
from ai.advisor.validation import ValidationOutcome, validate_extracted_requirement
from ai.shared.config import AISettings
from ai.shared.llm_factory import LLMClientProtocol


class AdvisorGraphState(TypedDict, total=False):
    """Explicit state passed across deterministic AI-A LangGraph nodes."""

    request: AdvisorRequest
    extracted: ExtractedRequirement
    extraction_fallback: bool
    validation: ValidationOutcome
    catalogue_plans: list[PlanSummary]
    eligible_plans: list[PlanSummary]
    content_results: list[ContentScoreResult]
    excluded_plans: list[ExcludedPlanItem]
    interactions: list[InteractionRecord]
    collaborative_result: CollaborativeScoreResult
    quotes_by_plan: dict[str, PremiumQuoteResult]
    response: AdvisorResponse


def build_advisor_graph(
    *,
    catalogue_repo: PlanCatalogueRepositoryProtocol,
    premium_calculator: PremiumCalculatorProtocol,
    interaction_repo: InteractionRepositoryProtocol,
    llm_client: LLMClientProtocol | None,
    settings: AISettings,
):
    """Compile the bounded 11-node AI-A LangGraph state machine."""

    def extract_requirements_node(state: AdvisorGraphState) -> AdvisorGraphState:
        extracted, fallback = extract_requirements(state["request"], llm_client)
        return {"extracted": extracted, "extraction_fallback": fallback}

    def validate_request_node(state: AdvisorGraphState) -> AdvisorGraphState:
        validation = validate_extracted_requirement(
            state["extracted"],
            require_city=state["request"].require_city_for_quote,
        )
        return {"validation": validation}

    def clarify_if_needed_node(state: AdvisorGraphState) -> AdvisorGraphState:
        validation = state["validation"]
        extracted = state["extracted"]
        member_ages = [m.age for m in extracted.members if m.age is not None]
        interpreted = extracted.interpreted_summary or state["request"].query

        if validation.is_guarantee_question:
            response = AdvisorResponse(
                interpretedRequirement=interpreted,
                members=member_ages,
                coverAmount=extracted.cover_amount,
                budget=extracted.annual_budget,
                recommendationMethod="POLICY_GUIDANCE_NO_GUARANTEE",
                recommendations=[],
                plansLeftOut=[],
                clarifyingQuestion=None,
                guidanceNote=validation.guidance_note,
                fallbackUsed=state.get("extraction_fallback", False),
            )
            return {"response": response}

        if validation.needs_clarification:
            response = AdvisorResponse(
                interpretedRequirement=interpreted,
                members=member_ages,
                coverAmount=extracted.cover_amount,
                budget=extracted.annual_budget,
                recommendationMethod="CLARIFICATION_REQUIRED",
                recommendations=[],
                plansLeftOut=[],
                clarifyingQuestion=validation.clarifying_question,
                fallbackUsed=state.get("extraction_fallback", False),
            )
            return {"response": response}

        return {}

    def _route_after_clarify(state: AdvisorGraphState) -> str:
        if state.get("response") is not None:
            return "validate_response"
        return "load_catalogue"

    def load_catalogue_node(state: AdvisorGraphState) -> AdvisorGraphState:
        raw_plans = catalogue_repo.list_active_plans(product_line="health")
        plans = [normalize_plan_record(p) for p in raw_plans]
        return {"catalogue_plans": plans}

    def apply_hard_constraints_node(state: AdvisorGraphState) -> AdvisorGraphState:
        content_results, excluded = filter_and_score_plans(
            state["catalogue_plans"], state["extracted"]
        )
        return {
            "eligible_plans": [r.plan for r in content_results],
            "content_results": content_results,
            "excluded_plans": excluded,
        }

    def calculate_content_score_node(state: AdvisorGraphState) -> AdvisorGraphState:
        # Content scores are computed deterministically alongside filtering;
        # kept as an explicit graph node for workflow traceability.
        return {}

    def load_interactions_node(state: AdvisorGraphState) -> AdvisorGraphState:
        interactions = interaction_repo.list_interactions(product_line="health")
        return {"interactions": interactions}

    def calculate_collaborative_score_or_cold_start_node(
        state: AdvisorGraphState,
    ) -> AdvisorGraphState:
        candidate_ids = [r.plan.plan_id for r in state["content_results"]]
        collab_result = compute_collaborative_scores(
            customer_key=state["request"].customer_id,
            candidate_plan_ids=candidate_ids,
            interactions=state.get("interactions", []),
            settings=settings,
        )
        return {"collaborative_result": collab_result}

    def call_existing_premium_service_node(
        state: AdvisorGraphState,
    ) -> AdvisorGraphState:
        extracted = state["extracted"]
        member_ages = [m.age for m in extracted.members if m.age is not None]
        relationships = [m.relationship for m in extracted.members]
        quotes_by_plan: dict[str, PremiumQuoteResult] = {}

        for c_res in state["content_results"]:
            quote_req = PremiumQuoteRequest(
                plan_id=c_res.plan.plan_id,
                cover_amount=int(extracted.cover_amount or 0),
                member_ages=member_ages,
                relationships=relationships,
                pin_code=extracted.pin_code,
            )
            quotes_by_plan[c_res.plan.plan_id] = premium_calculator.calculate_premium(
                quote_req
            )
        return {"quotes_by_plan": quotes_by_plan}

    def rank_and_explain_node(state: AdvisorGraphState) -> AdvisorGraphState:
        extracted = state["extracted"]
        collab_result = state["collaborative_result"]
        recommendations, excluded, explain_fallback = build_ranked_recommendations(
            content_results=state["content_results"],
            collab_result=collab_result,
            quotes_by_plan=state["quotes_by_plan"],
            requirement=extracted,
            excluded_plans=list(state["excluded_plans"]),
            llm_client=llm_client,
            settings=settings,
        )

        any_fallback = state.get("extraction_fallback", False) or explain_fallback
        if collab_result.used_collaborative:
            method = "HYBRID"
        elif any_fallback and llm_client is not None:
            method = "DETERMINISTIC_FALLBACK"
        else:
            method = "CONTENT_COLD_START"

        notices = state["validation"].underwriting_notices
        guidance_parts = list(notices)
        if extracted.annual_budget is not None and recommendations and all(
            not rec.withinBudget for rec in recommendations
        ):
            guidance_parts.append(
                f"No active matching plan fits within your annual budget of INR "
                f"{extracted.annual_budget:,}. Closest options are labeled ABOVE_BUDGET."
            )

        member_ages = [m.age for m in extracted.members if m.age is not None]
        response = AdvisorResponse(
            interpretedRequirement=extracted.interpreted_summary or state["request"].query,
            members=member_ages,
            coverAmount=extracted.cover_amount,
            budget=extracted.annual_budget,
            recommendationMethod=method,
            recommendations=recommendations,
            plansLeftOut=excluded,
            clarifyingQuestion=None,
            guidanceNote=" ".join(guidance_parts) if guidance_parts else None,
            fallbackUsed=any_fallback,
        )
        return {"response": response}

    def validate_response_node(state: AdvisorGraphState) -> AdvisorGraphState:
        validated = AdvisorResponse.model_validate(state["response"])
        return {"response": validated}

    graph = StateGraph(AdvisorGraphState)
    graph.add_node("extract_requirements", extract_requirements_node)
    graph.add_node("validate_request", validate_request_node)
    graph.add_node("clarify_if_needed", clarify_if_needed_node)
    graph.add_node("load_catalogue", load_catalogue_node)
    graph.add_node("apply_hard_constraints", apply_hard_constraints_node)
    graph.add_node("calculate_content_score", calculate_content_score_node)
    graph.add_node("load_interactions", load_interactions_node)
    graph.add_node(
        "calculate_collaborative_score_or_cold_start",
        calculate_collaborative_score_or_cold_start_node,
    )
    graph.add_node("call_existing_premium_service", call_existing_premium_service_node)
    graph.add_node("rank_and_explain", rank_and_explain_node)
    graph.add_node("validate_response", validate_response_node)

    graph.set_entry_point("extract_requirements")
    graph.add_edge("extract_requirements", "validate_request")
    graph.add_edge("validate_request", "clarify_if_needed")
    graph.add_conditional_edges(
        "clarify_if_needed",
        _route_after_clarify,
        {
            "validate_response": "validate_response",
            "load_catalogue": "load_catalogue",
        },
    )
    graph.add_edge("load_catalogue", "apply_hard_constraints")
    graph.add_edge("apply_hard_constraints", "calculate_content_score")
    graph.add_edge("calculate_content_score", "load_interactions")
    graph.add_edge("load_interactions", "calculate_collaborative_score_or_cold_start")
    graph.add_edge(
        "calculate_collaborative_score_or_cold_start",
        "call_existing_premium_service",
    )
    graph.add_edge("call_existing_premium_service", "rank_and_explain")
    graph.add_edge("rank_and_explain", "validate_response")
    graph.add_edge("validate_response", END)

    return graph.compile()
