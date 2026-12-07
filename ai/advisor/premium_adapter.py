"""Adapter and Protocol for Person 1's existing premium calculation engine."""

from __future__ import annotations

from typing import Protocol

from ai.advisor.schemas import PremiumQuoteRequest, PremiumQuoteResult
from ai.shared.exceptions import DependencyNotConfiguredError


class PremiumCalculatorProtocol(Protocol):
    """Contract expected from Person 1's deterministic rating engine."""

    def calculate_premium(
        self, request: PremiumQuoteRequest
    ) -> PremiumQuoteResult:
        """Calculate exact plan premium using shared rating tables."""


class UnconfiguredPremiumCalculator:
    """Explicit guard raising DependencyNotConfiguredError until Person 1 wiring is complete."""

    def calculate_premium(
        self, request: PremiumQuoteRequest
    ) -> PremiumQuoteResult:
        raise DependencyNotConfiguredError(
            "PremiumCalculator is not configured. Wire Person 1's shared "
            "rating engine service before calling recommend_plans() in production."
        )
