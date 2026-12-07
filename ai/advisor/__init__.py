"""AI-A Hybrid Insurance Plan Recommender package."""

from ai.advisor.advisor_service import AdvisorService
from ai.advisor.catalogue_adapter import (
    EmptyInteractionRepository,
    InteractionRepositoryProtocol,
    PlanCatalogueRepositoryProtocol,
    UnconfiguredPlanCatalogueRepository,
)
from ai.advisor.premium_adapter import (
    PremiumCalculatorProtocol,
    UnconfiguredPremiumCalculator,
)
from ai.advisor.schemas import (
    AdvisorRequest,
    AdvisorResponse,
    ExcludedPlanItem,
    ExtractedRequirement,
    FamilyMemberInput,
    InteractionRecord,
    PlanRecommendationItem,
    PlanSummary,
    PremiumQuoteRequest,
    PremiumQuoteResult,
)

__all__ = [
    "AdvisorRequest",
    "AdvisorResponse",
    "AdvisorService",
    "EmptyInteractionRepository",
    "ExcludedPlanItem",
    "ExtractedRequirement",
    "FamilyMemberInput",
    "InteractionRecord",
    "InteractionRepositoryProtocol",
    "PlanCatalogueRepositoryProtocol",
    "PlanRecommendationItem",
    "PlanSummary",
    "PremiumCalculatorProtocol",
    "PremiumQuoteRequest",
    "PremiumQuoteResult",
    "UnconfiguredPlanCatalogueRepository",
    "UnconfiguredPremiumCalculator",
]
