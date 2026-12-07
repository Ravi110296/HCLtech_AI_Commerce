"""Pydantic schemas for AI-A Hybrid Insurance Plan Recommender."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

DEFAULT_ADVISOR_DISCLAIMER = (
    "Recommendations are guidance only. Premiums are indicative until confirmed by "
    "the application. Coverage and claim decisions are subject to the applicable policy "
    "wording and insurer assessment."
)

PreferenceLevel = Literal["mandatory", "required", "preferred", "not_required", "excluded"]
BudgetStatus = Literal["WITHIN_BUDGET", "ABOVE_BUDGET", "BUDGET_NOT_SPECIFIED"]
RecommendationMethod = Literal[
    "HYBRID",
    "CONTENT_COLD_START",
    "CLARIFICATION_REQUIRED",
    "POLICY_GUIDANCE_NO_GUARANTEE",
    "DETERMINISTIC_FALLBACK",
]


class FamilyMemberInput(BaseModel):
    """Single family member extracted from natural language or profile."""

    relationship: Literal["self", "spouse", "child", "parent", "other"] = "other"
    age: int | None = Field(default=None, ge=0, le=120)


class ExtractedRequirement(BaseModel):
    """Structured customer requirements extracted from natural language."""

    members: list[FamilyMemberInput] = Field(default_factory=list)
    city: str | None = None
    pin_code: str | None = None
    cover_amount: int | None = Field(default=None, gt=0)
    annual_budget: int | None = Field(default=None, gt=0)
    room_rent_preference: str | None = None
    copay_preference: PreferenceLevel | None = None
    waiting_period_preference: str | None = None
    restoration_preference: PreferenceLevel | None = None
    maternity_preference: PreferenceLevel | None = None
    other_priorities: list[str] = Field(default_factory=list)
    priority_order: list[str] = Field(default_factory=list)
    coverage_guarantee_question: bool = False
    requested_unlisted_feature: str | None = None
    interpreted_summary: str | None = None

    @field_validator("pin_code")
    @classmethod
    def _validate_pin_code(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            return None
        if not stripped.isdigit() or len(stripped) != 6:
            raise ValueError("PIN code must be a 6-digit number.")
        return stripped


class AdvisorRequest(BaseModel):
    """Input contract for AI-A `recommend_plans`."""

    query: str = Field(..., min_length=1, max_length=2000)
    customer_id: str | None = None
    profile_age: int | None = Field(default=None, ge=0, le=120)
    profile_city: str | None = None
    profile_pin_code: str | None = None
    require_city_for_quote: bool = False
    structured_override: ExtractedRequirement | None = None


class PlanSummary(BaseModel):
    """Canonical catalogue plan model normalized from Person 2's repository."""

    plan_id: str
    plan_name: str
    insurer: str
    product_line: str = "health"
    available_sum_insured: list[int] = Field(default_factory=list)
    room_rent_rule: str
    copay_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    ped_waiting_months: int = Field(default=36, ge=0)
    restoration: str = "None"
    maternity_cover: str = "Not covered"
    maternity_covered: bool = False
    cashless_hospitals: int | None = Field(default=None, ge=0)
    claim_settlement_ratio: float | None = Field(default=None, ge=0.0, le=100.0)
    is_active: bool = True


class PremiumQuoteRequest(BaseModel):
    """Input payload passed to Person 1's premium calculation adapter."""

    plan_id: str
    cover_amount: int = Field(..., gt=0)
    member_ages: list[int] = Field(..., min_length=1)
    relationships: list[str] = Field(default_factory=list)
    pin_code: str | None = None
    addons: list[str] = Field(default_factory=list)


class PremiumQuoteResult(BaseModel):
    """Output returned by Person 1's existing premium calculator."""

    plan_id: str
    sum_insured: int
    base_premium: int
    family_factor: float
    age_factor: float
    plan_premium: int
    online_discount: int = 0
    addons_total: int = 0
    taxes: int = 0
    total_payable: int | None = None


class InteractionRecord(BaseModel):
    """Pseudonymous customer-plan interaction event from Person 2's repository."""

    pseudo_customer_key: str
    plan_id: str
    event_type: str
    event_weight: float = Field(default=1.0, gt=0.0)
    timestamp: datetime | None = None


class PlanRecommendationItem(BaseModel):
    """Single recommended (or above-budget flagged) plan in AdvisorResponse."""

    planId: str
    insurer: str
    planName: str
    annualPremium: int
    budgetStatus: BudgetStatus
    withinBudget: bool
    budgetDifference: int | None = None
    reason: str
    matchedBenefits: list[str] = Field(default_factory=list)
    tradeOffs: list[str] = Field(default_factory=list)
    flags: list[str] = Field(default_factory=list)
    contentScore: float = Field(ge=0.0, le=1.0)
    collaborativeScore: float = Field(ge=0.0, le=1.0)
    hybridScore: float = Field(ge=0.0, le=1.0)


class ExcludedPlanItem(BaseModel):
    """Plan excluded by hard constraints or priority-incompatibility rules."""

    planId: str
    insurer: str
    planName: str
    why: str
    reasonCode: str


class PlanExplanationLLMOutput(BaseModel):
    """Structured LLM output for grounded one-line plan reasons."""

    plan_reasons: dict[str, str] = Field(default_factory=dict)
    excluded_reasons: dict[str, str] = Field(default_factory=dict)


class AdvisorResponse(BaseModel):
    """Stable validated output contract for AI-A Hybrid Plan Advisor."""

    interpretedRequirement: str
    members: list[int] = Field(default_factory=list)
    coverAmount: int | None = None
    budget: int | None = None
    recommendationMethod: RecommendationMethod
    recommendations: list[PlanRecommendationItem] = Field(default_factory=list)
    plansLeftOut: list[ExcludedPlanItem] = Field(default_factory=list)
    clarifyingQuestion: str | None = None
    guidanceNote: str | None = None
    fallbackUsed: bool = False
    disclaimer: str = DEFAULT_ADVISOR_DISCLAIMER
