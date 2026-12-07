"""Trusted customer policy context and policy-wording version resolution (AI-B)."""

from __future__ import annotations

from datetime import date
from typing import Protocol

from ai.rag.schemas import AudienceType, RAGRequest, TrustedPolicyContext
from ai.shared.exceptions import AccessControlError, DependencyNotConfiguredError


class PolicyContextRepositoryProtocol(Protocol):
    """Contract expected from Person 1 / Person 2's core policy & wording repository."""

    def get_policy_for_customer(
        self, customer_id: str, policy_id: str
    ) -> TrustedPolicyContext | None:
        """Return policy context ONLY if `policy_id` belongs to `customer_id`, else None."""

    def resolve_wording_version(
        self, plan_id: str, effective_on: date
    ) -> str | None:
        """Return the wording version in force for `plan_id` on `effective_on`."""


class UnconfiguredPolicyContextRepository:
    """Guard for policy-specific lookups until Person 1/Person 2 policy service is wired."""

    def get_policy_for_customer(
        self, customer_id: str, policy_id: str
    ) -> TrustedPolicyContext | None:
        raise DependencyNotConfiguredError(
            "PolicyContextRepository is not configured. Wire the core policy repository "
            "before resolving issued customer policies in production."
        )

    def resolve_wording_version(
        self, plan_id: str, effective_on: date
    ) -> str | None:
        return None


def resolve_trusted_context(
    request: RAGRequest,
    policy_repo: PolicyContextRepositoryProtocol,
) -> TrustedPolicyContext:
    """Resolve authenticated customer, audience, and policy context from trusted records."""
    # Enforce server-side audience: customers can NEVER access STAFF documents
    effective_role = request.authenticated_role

    if request.policy_id:
        if not request.authenticated_customer_id and effective_role == "CUSTOMER":
            raise AccessControlError(
                "Authentication is required to access a specific policy."
            )
        customer_id = request.authenticated_customer_id or ""
        trusted = policy_repo.get_policy_for_customer(customer_id, request.policy_id)
        if trusted is None:
            raise AccessControlError(
                f"Access denied: policy '{request.policy_id}' was not found for this customer."
            )
        return trusted.model_copy(update={"role": effective_role})

    return TrustedPolicyContext(
        customer_id=request.authenticated_customer_id,
        role=effective_role,
        policy_id=None,
        plan_id=request.selected_plan_id,
        plan_name=request.selected_plan_name,
        policy_start_date=None,
        wording_version=None,
    )


def resolve_effective_audience(context: TrustedPolicyContext) -> AudienceType:
    """Map authenticated role to allowed knowledge-base audience."""
    if context.role in ("STAFF", "ADMIN"):
        return "STAFF"
    return "CUSTOMER"


def resolve_effective_version_and_date(
    context: TrustedPolicyContext,
    request: RAGRequest,
    policy_repo: PolicyContextRepositoryProtocol,
) -> tuple[str | None, date]:
    """Select the exact wording version in force for an issued policy or prospective buyer."""
    target_date = context.policy_start_date or request.as_of_date or date.today()

    if context.wording_version:
        return context.wording_version, target_date

    target_plan = context.plan_id or request.selected_plan_id
    if target_plan:
        resolved = policy_repo.resolve_wording_version(target_plan, target_date)
        if resolved:
            return resolved, target_date

    return None, target_date
