"""Hybrid ranking, budget classification, and grounded explanation builder."""

from __future__ import annotations

import json

from ai.advisor.collaborative_ranker import CollaborativeScoreResult
from ai.advisor.content_ranker import ContentScoreResult
from ai.advisor.prompts import EXPLANATION_SYSTEM_PROMPT
from ai.advisor.schemas import (
    BudgetStatus,
    ExcludedPlanItem,
    ExtractedRequirement,
    PlanExplanationLLMOutput,
    PlanRecommendationItem,
    PremiumQuoteResult,
)
from ai.shared.config import AISettings, get_settings
from ai.shared.exceptions import LLMUnavailableError
from ai.shared.llm_factory import LLMClientProtocol
from ai.shared.logging_utils import get_logger

logger = get_logger(__name__)


def _deterministic_plan_reason(
    content_res: ContentScoreResult,
    quote: PremiumQuoteResult,
    budget: int | None,
) -> str:
    plan = content_res.plan
    parts: list[str] = []
    if plan.ped_waiting_months <= 24:
        years = plan.ped_waiting_months // 12
        parts.append(f"{years}-year waiting period")
    if plan.copay_pct == 0:
        parts.append("no co-payment")
    if plan.cashless_hospitals:
        parts.append(f"{plan.cashless_hospitals:,} cashless hospitals")
    base = f"{plan.plan_name} offers {', '.join(parts)}" if parts else plan.plan_name
    if budget is not None and quote.plan_premium > budget:
        diff = quote.plan_premium - budget
        return (
            f"{base}, but its annual premium of INR {quote.plan_premium:,} exceeds "
            f"your budget by INR {diff:,}."
        )
    return f"{base} at an annual premium of INR {quote.plan_premium:,}."


def build_ranked_recommendations(
    content_results: list[ContentScoreResult],
    collab_result: CollaborativeScoreResult,
    quotes_by_plan: dict[str, PremiumQuoteResult],
    requirement: ExtractedRequirement,
    excluded_plans: list[ExcludedPlanItem],
    llm_client: LLMClientProtocol | None = None,
    settings: AISettings | None = None,
) -> tuple[list[PlanRecommendationItem], list[ExcludedPlanItem], bool]:
    """Combine content + collaborative scores with exact backend premiums and explanations."""
    cfg = settings or get_settings()
    fallback_used = False

    scored_rows: list[
        tuple[ContentScoreResult, PremiumQuoteResult, float, float, BudgetStatus, bool, int | None]
    ] = []

    for c_res in content_results:
        pid = c_res.plan.plan_id
        quote = quotes_by_plan.get(pid)
        if quote is None:
            excluded_plans.append(
                ExcludedPlanItem(
                    planId=pid,
                    insurer=c_res.plan.insurer,
                    planName=c_res.plan.plan_name,
                    why="No premium quote available for the selected cover and family composition.",
                    reasonCode="UNQUOTED_PLAN",
                )
            )
            continue

        cf_score = collab_result.scores_by_plan.get(pid, 0.0)
        if collab_result.used_collaborative:
            hybrid_score = round(
                cfg.advisor_content_weight * c_res.content_score
                + cfg.advisor_collaborative_weight * cf_score,
                4,
            )
        else:
            hybrid_score = c_res.content_score

        annual_premium = int(quote.plan_premium)
        if requirement.annual_budget is None:
            budget_status: BudgetStatus = "BUDGET_NOT_SPECIFIED"
            within_budget = True
            budget_diff = None
        elif annual_premium <= requirement.annual_budget:
            budget_status = "WITHIN_BUDGET"
            within_budget = True
            budget_diff = None
        else:
            budget_status = "ABOVE_BUDGET"
            within_budget = False
            budget_diff = annual_premium - requirement.annual_budget

        scored_rows.append(
            (
                c_res,
                quote,
                cf_score,
                hybrid_score,
                budget_status,
                within_budget,
                budget_diff,
            )
        )

    # Sort: within-budget first, then explicit priority tier, then hybrid score, then lower premium
    scored_rows.sort(
        key=lambda row: (
            0 if row[5] else 1,
            tuple(-x for x in row[0].priority_tier),
            -row[3],
            row[1].plan_premium,
        )
    )

    # Grounded LLM explanation phrasing (optional; falls back deterministically)
    llm_reasons: dict[str, str] = {}
    llm_excluded: dict[str, str] = {}
    if llm_client is not None and scored_rows:
        payload = {
            "requirement": requirement.model_dump(mode="json"),
            "candidates": [
                {
                    "planId": row[0].plan.plan_id,
                    "planName": row[0].plan.plan_name,
                    "insurer": row[0].plan.insurer,
                    "annualPremium": row[1].plan_premium,
                    "budgetStatus": row[4],
                    "matchedBenefits": row[0].matched_benefits,
                    "tradeOffs": row[0].trade_offs,
                }
                for row in scored_rows
            ],
            "excluded": [item.model_dump(mode="json") for item in excluded_plans],
        }
        try:
            explanation_output = llm_client.invoke_structured(
                system_prompt=EXPLANATION_SYSTEM_PROMPT,
                user_prompt=json.dumps(payload, ensure_ascii=True),
                schema=PlanExplanationLLMOutput,
            )
            llm_reasons = explanation_output.plan_reasons
            llm_excluded = explanation_output.excluded_reasons
        except LLMUnavailableError as exc:
            logger.warning("Using deterministic plan explanations: %s", exc)
            fallback_used = True

    recommendations: list[PlanRecommendationItem] = []
    for c_res, quote, cf_score, hybrid_score, budget_status, within_budget, budget_diff in scored_rows[: cfg.advisor_max_recommendations]:
        pid = c_res.plan.plan_id
        reason = llm_reasons.get(pid) or _deterministic_plan_reason(
            c_res, quote, requirement.annual_budget
        )
        flags = ["ABOVE_BUDGET"] if budget_status == "ABOVE_BUDGET" else []
        recommendations.append(
            PlanRecommendationItem(
                planId=pid,
                insurer=c_res.plan.insurer,
                planName=c_res.plan.plan_name,
                annualPremium=int(quote.plan_premium),
                budgetStatus=budget_status,
                withinBudget=within_budget,
                budgetDifference=budget_diff,
                reason=reason,
                matchedBenefits=c_res.matched_benefits,
                tradeOffs=c_res.trade_offs,
                flags=flags,
                contentScore=c_res.content_score,
                collaborativeScore=cf_score,
                hybridScore=hybrid_score,
            )
        )

    final_excluded = [
        item.model_copy(
            update={"why": llm_excluded.get(item.planId) or item.why}
        )
        for item in excluded_plans
    ]

    return recommendations, final_excluded, fallback_used
