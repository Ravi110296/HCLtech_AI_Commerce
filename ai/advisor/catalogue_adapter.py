"""Adapters and Protocols for Person 2's plan catalogue and interaction history."""

from __future__ import annotations

from typing import Any, Protocol

from ai.advisor.schemas import InteractionRecord, PlanSummary
from ai.shared.exceptions import DependencyNotConfiguredError


class PlanCatalogueRepositoryProtocol(Protocol):
    """Contract expected from Person 2's plan catalogue repository."""

    def list_active_plans(self, product_line: str = "health") -> list[PlanSummary]:
        """Return active plans from the shared PostgreSQL catalogue."""


class InteractionRepositoryProtocol(Protocol):
    """Contract expected from Person 2's pseudonymous interaction repository."""

    def list_interactions(
        self, product_line: str = "health"
    ) -> list[InteractionRecord]:
        """Return pseudonymous customer-plan interaction events."""


class UnconfiguredPlanCatalogueRepository:
    """Explicit guard raising DependencyNotConfiguredError until Person 2 wiring is complete."""

    def list_active_plans(self, product_line: str = "health") -> list[PlanSummary]:
        raise DependencyNotConfiguredError(
            "PlanCatalogueRepository is not configured. Wire Person 2's shared "
            "PostgreSQL plan catalogue repository before calling recommend_plans() in production."
        )


class EmptyInteractionRepository:
    """Fallback interaction adapter when Person 2 has not added an interaction table yet.

    Returns an empty list so collaborative filtering enters cold-start safely without
    fabricating interaction scores.
    """

    def list_interactions(
        self, product_line: str = "health"
    ) -> list[InteractionRecord]:
        return []


def normalize_plan_record(raw: Any) -> PlanSummary:
    """Convert a PlanSummary, dict, or ORM model from Person 2 into PlanSummary."""
    if isinstance(raw, PlanSummary):
        return raw

    if isinstance(raw, dict):
        data = dict(raw)
    else:
        data = {
            "plan_id": getattr(raw, "plan_id", getattr(raw, "id", "")),
            "plan_name": getattr(raw, "plan_name", getattr(raw, "name", "")),
            "insurer": getattr(raw, "insurer", getattr(raw, "insurer_name", "")),
            "product_line": getattr(raw, "product_line", "health"),
            "available_sum_insured": getattr(raw, "available_sum_insured", []),
            "room_rent_rule": getattr(raw, "room_rent_rule", ""),
            "copay_pct": getattr(raw, "copay_pct", 0.0),
            "ped_waiting_months": getattr(raw, "ped_waiting_months", 36),
            "restoration": getattr(raw, "restoration", "None"),
            "maternity_cover": getattr(raw, "maternity_cover", "Not covered"),
            "maternity_covered": getattr(raw, "maternity_covered", None),
            "cashless_hospitals": getattr(raw, "cashless_hospitals", None),
            "claim_settlement_ratio": getattr(raw, "claim_settlement_ratio", None),
            "is_active": getattr(raw, "is_active", getattr(raw, "status", "active") == "active"),
        }

    maternity_text = str(data.get("maternity_cover", "Not covered"))
    if data.get("maternity_covered") is None:
        lower_mat = maternity_text.strip().lower()
        data["maternity_covered"] = bool(
            lower_mat and "not covered" not in lower_mat and lower_mat != "none"
        )

    return PlanSummary.model_validate(data)
