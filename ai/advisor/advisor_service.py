"""Public service entry point for AI-A Hybrid Insurance Plan Recommender."""

from __future__ import annotations

import time

from ai.advisor.catalogue_adapter import (
    EmptyInteractionRepository,
    InteractionRepositoryProtocol,
    PlanCatalogueRepositoryProtocol,
    UnconfiguredPlanCatalogueRepository,
)
from ai.advisor.graph import build_advisor_graph
from ai.advisor.premium_adapter import (
    PremiumCalculatorProtocol,
    UnconfiguredPremiumCalculator,
)
from ai.advisor.schemas import AdvisorRequest, AdvisorResponse
from ai.shared.config import AISettings, get_settings
from ai.shared.llm_factory import LLMClientProtocol, build_default_llm_client
from ai.shared.logging_utils import get_logger, mask_pii

logger = get_logger(__name__)


class AdvisorService:
    """Stable callable service consumed by Person 1's frontend / API layer."""

    def __init__(
        self,
        *,
        catalogue_repo: PlanCatalogueRepositoryProtocol | None = None,
        premium_calculator: PremiumCalculatorProtocol | None = None,
        interaction_repo: InteractionRepositoryProtocol | None = None,
        llm_client: LLMClientProtocol | None = None,
        settings: AISettings | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.catalogue_repo = catalogue_repo or UnconfiguredPlanCatalogueRepository()
        self.premium_calculator = premium_calculator or UnconfiguredPremiumCalculator()
        self.interaction_repo = interaction_repo or EmptyInteractionRepository()
        self.llm_client = (
            llm_client
            if llm_client is not None
            else build_default_llm_client(self.settings)
        )
        self._graph = build_advisor_graph(
            catalogue_repo=self.catalogue_repo,
            premium_calculator=self.premium_calculator,
            interaction_repo=self.interaction_repo,
            llm_client=self.llm_client,
            settings=self.settings,
        )

    def recommend_plans(self, request: AdvisorRequest) -> AdvisorResponse:
        """Validate request, execute AI-A LangGraph, and return validated AdvisorResponse."""
        validated_req = AdvisorRequest.model_validate(request)
        start = time.perf_counter()
        result_state = self._graph.invoke({"request": validated_req})
        response = AdvisorResponse.model_validate(result_state["response"])
        latency_ms = int((time.perf_counter() - start) * 1000)
        logger.info(
            "AI-A recommend_plans completed | method=%s | recs=%d | excluded=%d | latency_ms=%d | query=%s",
            response.recommendationMethod,
            len(response.recommendations),
            len(response.plansLeftOut),
            latency_ms,
            mask_pii(validated_req.query),
        )
        return response
