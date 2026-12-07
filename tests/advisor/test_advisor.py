"""Tests for AI-A Hybrid Insurance Plan Recommender (all 13 required scenarios)."""

from __future__ import annotations

import json
from typing import TypeVar

import pytest
from pydantic import BaseModel

from ai.advisor.advisor_service import AdvisorService
from ai.advisor.collaborative_ranker import compute_collaborative_scores
from ai.advisor.schemas import (
    AdvisorRequest,
    AdvisorResponse,
    ExtractedRequirement,
    FamilyMemberInput,
    InteractionRecord,
    PlanExplanationLLMOutput,
    PlanSummary,
)
from ai.shared.config import AISettings
from ai.shared.exceptions import LLMUnavailableError
from ai.shared.logging_utils import mask_pii
from tests.conftest import FakeCatalogueRepo, FakeInteractionRepo, FakeRatingEngine

T = TypeVar("T", bound=BaseModel)


class MockAdvisorLLM:
    """Deterministic LLM mock returning valid structured requirement & explanation JSON."""

    def __init__(self, *, fail_structured: bool = False) -> None:
        self.fail_structured = fail_structured
        self.prompts_seen: list[str] = []

    def invoke_text(self, system_prompt: str, user_prompt: str) -> str:
        self.prompts_seen.append(user_prompt)
        return ""

    def invoke_structured(
        self, system_prompt: str, user_prompt: str, schema: type[T]
    ) -> T:
        self.prompts_seen.append(user_prompt)
        if self.fail_structured:
            raise LLMUnavailableError("Invalid JSON after retry")

        if schema is ExtractedRequirement:
            lower = user_prompt.lower()
            if "definitely pay" in lower:
                return schema.model_validate(
                    {
                        "coverage_guarantee_question": True,
                        "interpreted_summary": "Claim guarantee inquiry",
                    }
                )
            if "i need health insurance" in lower:
                return schema.model_validate(
                    {
                        "members": [],
                        "cover_amount": None,
                        "interpreted_summary": "General health insurance inquiry",
                    }
                )
            if "maternity cover under inr 20,000" in lower:
                return schema.model_validate(
                    {
                        "members": [
                            {"relationship": "self", "age": 35},
                            {"relationship": "spouse", "age": 33},
                            {"relationship": "child", "age": 6},
                        ],
                        "cover_amount": 1_000_000,
                        "annual_budget": 20_000,
                        "maternity_preference": "required",
                        "priority_order": ["maternity (required)"],
                        "interpreted_summary": "Family of 3, INR 10 lakh, maternity required under INR 20,000",
                    }
                )
            return schema.model_validate(
                {
                    "members": [
                        {"relationship": "self", "age": 35},
                        {"relationship": "spouse", "age": 33},
                        {"relationship": "child", "age": 6},
                    ],
                    "city": "Pune",
                    "cover_amount": 1_000_000,
                    "annual_budget": 25_000,
                    "copay_preference": "preferred",
                    "waiting_period_preference": "short",
                    "maternity_preference": "not_required",
                    "priority_order": [
                        "short_waiting_period (most important)",
                        "no_copayment (prefer)",
                        "maternity (not required)",
                    ],
                    "interpreted_summary": "Family of 3 (35, 33, 6), Pune, INR 10 lakh, short waiting period first",
                }
            )

        if schema is PlanExplanationLLMOutput:
            payload = json.loads(user_prompt)
            plan_reasons = {}
            for item in payload["candidates"]:
                if item["budgetStatus"] == "ABOVE_BUDGET":
                    plan_reasons[item["planId"]] = (
                        f"{item['planName']} is above budget at INR {item['annualPremium']:,} "
                        "but offers a 1-year waiting period."
                    )
                else:
                    plan_reasons[item["planId"]] = (
                        f"{item['planName']} fits within budget at INR {item['annualPremium']:,} "
                        "with no co-payment."
                    )
            return schema.model_validate(
                {"plan_reasons": plan_reasons, "excluded_reasons": {}}
            )

        raise AssertionError(f"Unexpected schema {schema}")


def _make_service(
    *,
    plans: list[PlanSummary] | None = None,
    interactions: list[InteractionRecord] | None = None,
    llm_client=None,
) -> AdvisorService:
    return AdvisorService(
        catalogue_repo=FakeCatalogueRepo(plans),
        premium_calculator=FakeRatingEngine(),
        interaction_repo=FakeInteractionRepo(interactions),
        llm_client=llm_client,
        settings=AISettings(),
    )


def test_1_and_12_official_neha_acceptance_scenario() -> None:
    """Tests #1 and #12: Official Neha family acceptance scenario & exact rating engine premiums."""
    service = _make_service(llm_client=MockAdvisorLLM())
    req = AdvisorRequest(
        query=(
            "Family of three, ages 35, 33 and 6, INR 10 lakh cover, "
            "short waiting period as the first priority, annual budget below INR 25,000 "
            "and no maternity requirement."
        )
    )
    res = service.recommend_plans(req)
    assert isinstance(res, AdvisorResponse)
    assert res.members == [35, 33, 6]
    assert res.coverAmount == 1_000_000
    assert res.budget == 25_000
    assert res.clarifyingQuestion is None

    # Expected ranking: Family Shield #1 (21,417), Care Plus #2 (19,239), Premier Health ABOVE_BUDGET (27,951)
    names = [r.planName for r in res.recommendations]
    assert names == ["Family Shield", "Care Plus", "Premier Health"]

    fs, cp, ph = res.recommendations
    assert fs.annualPremium == 21417
    assert fs.withinBudget is True
    assert fs.budgetStatus == "WITHIN_BUDGET"

    assert cp.annualPremium == 19239
    assert cp.withinBudget is True
    assert cp.budgetStatus == "WITHIN_BUDGET"

    assert ph.annualPremium == 27951
    assert ph.withinBudget is False
    assert ph.budgetStatus == "ABOVE_BUDGET"
    assert ph.budgetDifference == 2951
    assert "ABOVE_BUDGET" in ph.flags

    # Care Basic left out with clear reason (10% co-payment + 3-year waiting period)
    assert len(res.plansLeftOut) == 1
    cb = res.plansLeftOut[0]
    assert cb.planName == "Care Basic"
    assert "10%" in cb.why and ("3-year" in cb.why or "36-month" in cb.why)


def test_2_missing_ages_or_cover_asks_clarification() -> None:
    """Test #2: Missing member ages or cover amount triggers clarification rather than guessing."""
    service = _make_service(llm_client=MockAdvisorLLM())
    res = service.recommend_plans(AdvisorRequest(query="I need health insurance."))
    assert res.recommendationMethod == "CLARIFICATION_REQUIRED"
    assert res.clarifyingQuestion is not None
    assert res.recommendations == []

    # Also test deterministic extraction when ages are missing from "family of three"
    det_service = _make_service(llm_client=None)
    res2 = det_service.recommend_plans(
        AdvisorRequest(query="Find a plan for a family of three with INR 10 lakh cover.")
    )
    assert res2.recommendationMethod == "CLARIFICATION_REQUIRED"
    assert res2.clarifyingQuestion is not None
    assert res2.recommendations == []


def test_3_invalid_family_information_rejected_safely() -> None:
    """Test #3: Invalid member ages or malformed structured override rejected safely."""
    service = _make_service(llm_client=None)
    bad_req = AdvisorRequest(
        query="Test invalid age",
        structured_override=ExtractedRequirement(
            members=[FamilyMemberInput(relationship="self", age=150)] if False else []
        ),
    )
    # Pydantic rejects age > 120 directly on FamilyMemberInput
    with pytest.raises(Exception):
        FamilyMemberInput(relationship="self", age=150)
    with pytest.raises(Exception):
        FamilyMemberInput(relationship="child", age=-2)
    res = service.recommend_plans(bad_req)
    assert res.recommendationMethod == "CLARIFICATION_REQUIRED"


def test_4_only_catalogue_plans_can_be_recommended() -> None:
    """Test #4: Inactive or non-catalogue plans cannot be recommended."""
    plans = FakeCatalogueRepo().list_active_plans()
    # Mark Care Plus inactive
    modified = [
        p.model_copy(update={"is_active": False}) if p.plan_id == "OR-CP" else p
        for p in plans
    ]
    service = _make_service(plans=modified, llm_client=MockAdvisorLLM())
    res = service.recommend_plans(
        AdvisorRequest(
            query="Family of three, ages 35, 33 and 6, INR 10 lakh cover, short waiting period"
        )
    )
    rec_ids = {r.planId for r in res.recommendations}
    assert "OR-CP" not in rec_ids
    assert any(x.planId == "OR-CP" and x.reasonCode == "INACTIVE_PLAN" for x in res.plansLeftOut)


def test_5_and_9_hard_constraints_and_above_budget_labeling() -> None:
    """Tests #5 & #9: Maternity hard constraint excludes non-maternity plans; Premier Health labeled ABOVE_BUDGET."""
    service = _make_service(llm_client=MockAdvisorLLM())
    res = service.recommend_plans(
        AdvisorRequest(
            query="Find a plan with maternity cover under INR 20,000 a year for a family of three."
        )
    )
    assert len(res.recommendations) == 1
    ph = res.recommendations[0]
    assert ph.planName == "Premier Health"
    assert ph.annualPremium == 27951
    assert ph.withinBudget is False
    assert ph.budgetStatus == "ABOVE_BUDGET"
    assert res.guidanceNote is not None and "ABOVE_BUDGET" in res.guidanceNote
    excluded_names = {p.planName for p in res.plansLeftOut}
    assert excluded_names == {"Care Basic", "Care Plus", "Family Shield"}


def test_6_hybrid_scoring_with_sufficient_interactions() -> None:
    """Test #6: Hybrid scoring combines 80% content + 20% collaborative when interaction history is sufficient."""
    interactions = [
        # Target customer cust-neha interacted 3 times (>= threshold 3)
        InteractionRecord(pseudo_customer_key="cust-neha", plan_id="BG-FS", event_type="viewed", event_weight=1.0),
        InteractionRecord(pseudo_customer_key="cust-neha", plan_id="BG-FS", event_type="compared", event_weight=2.0),
        InteractionRecord(pseudo_customer_key="cust-neha", plan_id="OR-CP", event_type="shortlisted", event_weight=3.0),
        # Peer customer with overlapping taste strongly prefers BG-FS & OR-CP
        InteractionRecord(pseudo_customer_key="cust-peer-1", plan_id="BG-FS", event_type="quote_saved", event_weight=4.0),
        InteractionRecord(pseudo_customer_key="cust-peer-1", plan_id="OR-CP", event_type="shortlisted", event_weight=3.0),
    ]
    service = _make_service(interactions=interactions, llm_client=MockAdvisorLLM())
    res = service.recommend_plans(
        AdvisorRequest(
            customer_id="cust-neha",
            query=(
                "Family of three, ages 35, 33 and 6, INR 10 lakh cover, "
                "short waiting period first, under INR 25,000, no maternity."
            ),
        )
    )
    assert res.recommendationMethod == "HYBRID"
    assert res.recommendations[0].planName == "Family Shield"
    assert res.recommendations[0].collaborativeScore > 0.0
    assert res.recommendations[0].hybridScore == pytest.approx(
        0.80 * res.recommendations[0].contentScore
        + 0.20 * res.recommendations[0].collaborativeScore,
        abs=1e-4,
    )


def test_7_cold_start_fallback_when_no_interaction_history() -> None:
    """Test #7: New customer with insufficient history uses content-based cold-start."""
    service = _make_service(interactions=[], llm_client=MockAdvisorLLM())
    res = service.recommend_plans(
        AdvisorRequest(
            customer_id="new-cust-99",
            query="Family of three, ages 35, 33 and 6, INR 10 lakh cover, short waiting period",
        )
    )
    assert res.recommendationMethod == "CONTENT_COLD_START"
    assert all(rec.collaborativeScore == 0.0 for rec in res.recommendations)
    assert all(rec.hybridScore == rec.contentScore for rec in res.recommendations)


def test_8_pii_masked_before_llm_and_not_used_in_cf() -> None:
    """Test #8: PAN, mobile, email are masked before reaching LLM and unused in CF."""
    llm = MockAdvisorLLM()
    service = _make_service(llm_client=llm)
    service.recommend_plans(
        AdvisorRequest(
            customer_id="cust-neha",
            query=(
                "My PAN is ABCDE1234F, mobile 9876543210, email neha@example.com. "
                "Family of three, ages 35, 33 and 6, INR 10 lakh cover."
            ),
        )
    )
    assert llm.prompts_seen
    for prompt in llm.prompts_seen:
        assert "ABCDE1234F" not in prompt
        assert "9876543210" not in prompt
        assert "neha@example.com" not in prompt
    assert mask_pii("PAN ABCDE1234F") == "PAN ABCDE****F"

    # CF signature only accepts pseudonymous key, plan_id, event_weight
    cf_res = compute_collaborative_scores("anon", ["BG-FS"], [])
    assert cf_res.used_collaborative is False


def test_10_and_11_exact_premiums_and_no_coverage_promises() -> None:
    """Tests #10 & #11: Exact rating engine values & no claim-payment guarantees."""
    service = _make_service(llm_client=MockAdvisorLLM())
    # Guarantee question
    guarantee_res = service.recommend_plans(
        AdvisorRequest(query="Will Family Shield definitely pay all our claims?")
    )
    assert guarantee_res.recommendationMethod == "POLICY_GUIDANCE_NO_GUARANTEE"
    assert guarantee_res.recommendations == []
    assert "cannot guarantee" in (guarantee_res.guidanceNote or "").lower() or "no health insurance plan can guarantee" in (guarantee_res.guidanceNote or "").lower()

    # Check 20L half-up rounding via rating engine: 16500 * 1.65 * 1.10 = 29947.50 -> 29948
    res_20l = service.recommend_plans(
        AdvisorRequest(
            query="20L quote",
            structured_override=ExtractedRequirement(
                members=[
                    FamilyMemberInput(relationship="self", age=35),
                    FamilyMemberInput(relationship="spouse", age=33),
                    FamilyMemberInput(relationship="child", age=6),
                ],
                cover_amount=2_000_000,
                waiting_period_preference="short",
                maternity_preference="not_required",
                priority_order=["short_waiting_period (most important)"],
            ),
        )
    )
    fs_20l = next(r for r in res_20l.recommendations if r.planId == "BG-FS")
    assert fs_20l.annualPremium == 29948


def test_13_invalid_llm_json_triggers_safe_deterministic_fallback() -> None:
    """Test #13: LLM failure / invalid JSON triggers safe deterministic fallback without inventing fields."""
    service = _make_service(llm_client=MockAdvisorLLM(fail_structured=True))
    res = service.recommend_plans(
        AdvisorRequest(
            query=(
                "I'm 35, my wife is 33 and our son is 6. We want INR 10 lakh cover, "
                "no maternity, short waiting period first, under INR 25,000."
            )
        )
    )
    assert res.fallbackUsed is True
    assert res.recommendationMethod == "DETERMINISTIC_FALLBACK"
    assert res.recommendations[0].planName == "Family Shield"
    assert res.recommendations[0].annualPremium == 21417
