"""Deterministic hard-constraint filtering and content-based preference scoring."""

from __future__ import annotations

from dataclasses import dataclass, field

from ai.advisor.schemas import ExcludedPlanItem, ExtractedRequirement, PlanSummary


DEFAULT_CONTENT_WEIGHTS: dict[str, float] = {
    "waiting_period": 0.25,
    "copay": 0.20,
    "room_rent": 0.15,
    "restoration": 0.15,
    "maternity": 0.10,
    "network_and_csr": 0.15,
}


@dataclass(frozen=True)
class ContentScoreResult:
    """Deterministic content score and grounded feature breakdown for a candidate plan."""

    plan: PlanSummary
    content_score: float
    priority_tier: tuple[int, ...]
    matched_benefits: list[str] = field(default_factory=list)
    trade_offs: list[str] = field(default_factory=list)


def _score_waiting_period(months: int) -> float:
    if months <= 12:
        return 1.0
    if months <= 24:
        return 0.72
    if months <= 36:
        return 0.35
    return 0.10


def _score_copay(copay_pct: float) -> float:
    if copay_pct <= 0:
        return 1.0
    return max(0.0, 1.0 - (copay_pct / 25.0))


def _score_room_rent(room_rent_rule: str, preferred: str | None) -> float:
    lower = room_rent_rule.lower()
    if preferred == "single_private" and "single private" in lower:
        return 1.0
    if "any room" in lower:
        return 1.0
    if "single private" in lower:
        return 0.75
    return 0.35


def _score_restoration(restoration: str) -> float:
    lower = restoration.lower()
    if "unlimited" in lower:
        return 1.0
    if "once" in lower:
        return 0.75
    if lower in ("", "none", "not covered"):
        return 0.10
    return 0.50


def _format_waiting_label(months: int) -> str:
    if months % 12 == 0:
        years = months // 12
        unit = "year" if years == 1 else "years"
        return f"{years}-{unit} ({months}-month) waiting period"
    return f"{months}-month waiting period"


def filter_and_score_plans(
    plans: list[PlanSummary],
    requirement: ExtractedRequirement,
    weights: dict[str, float] | None = None,
) -> tuple[list[ContentScoreResult], list[ExcludedPlanItem]]:
    """Apply deterministic hard constraints and compute transparent content scores."""
    base_weights = dict(weights or DEFAULT_CONTENT_WEIGHTS)

    # Boost weights dynamically based on customer's stated priority order
    short_wait_requested = requirement.waiting_period_preference is not None
    short_wait_top_priority = bool(
        requirement.priority_order
        and "waiting" in requirement.priority_order[0].lower()
    ) or short_wait_requested

    if short_wait_requested:
        base_weights["waiting_period"] *= 1.8 if short_wait_top_priority else 1.4
    if requirement.copay_preference in ("preferred", "mandatory", "required"):
        base_weights["copay"] *= 1.5
    if requirement.restoration_preference in ("preferred", "mandatory", "required"):
        base_weights["restoration"] *= 1.4
    if requirement.maternity_preference in ("required", "mandatory", "preferred"):
        base_weights["maternity"] *= 2.0
    elif requirement.maternity_preference in ("not_required", "excluded"):
        base_weights["maternity"] = 0.0

    weight_sum = sum(base_weights.values()) or 1.0
    norm_weights = {k: v / weight_sum for k, v in base_weights.items()}

    candidates: list[ContentScoreResult] = []
    excluded: list[ExcludedPlanItem] = []

    for plan in plans:
        if not plan.is_active:
            excluded.append(
                ExcludedPlanItem(
                    planId=plan.plan_id,
                    insurer=plan.insurer,
                    planName=plan.plan_name,
                    why="Plan is currently inactive in the catalogue.",
                    reasonCode="INACTIVE_PLAN",
                )
            )
            continue

        if (
            requirement.cover_amount is not None
            and plan.available_sum_insured
            and requirement.cover_amount not in plan.available_sum_insured
        ):
            excluded.append(
                ExcludedPlanItem(
                    planId=plan.plan_id,
                    insurer=plan.insurer,
                    planName=plan.plan_name,
                    why=(
                        f"Requested cover amount INR {requirement.cover_amount:,} is not offered "
                        f"by this plan."
                    ),
                    reasonCode="UNSUPPORTED_SUM_INSURED",
                )
            )
            continue

        if (
            requirement.maternity_preference in ("required", "mandatory")
            and not plan.maternity_covered
        ):
            excluded.append(
                ExcludedPlanItem(
                    planId=plan.plan_id,
                    insurer=plan.insurer,
                    planName=plan.plan_name,
                    why="Maternity cover is not covered under this plan.",
                    reasonCode="MATERNITY_REQUIRED",
                )
            )
            continue

        if requirement.maternity_preference == "excluded" and plan.maternity_covered:
            excluded.append(
                ExcludedPlanItem(
                    planId=plan.plan_id,
                    insurer=plan.insurer,
                    planName=plan.plan_name,
                    why="Includes maternity cover, which you asked to exclude.",
                    reasonCode="MATERNITY_EXCLUDED",
                )
            )
            continue

        if requirement.copay_preference in ("mandatory", "required") and plan.copay_pct > 0:
            excluded.append(
                ExcludedPlanItem(
                    planId=plan.plan_id,
                    insurer=plan.insurer,
                    planName=plan.plan_name,
                    why=f"Requires {plan.copay_pct:g}% co-payment, violating your no co-payment requirement.",
                    reasonCode="COPAY_NOT_ALLOWED",
                )
            )
            continue

        if (
            requirement.restoration_preference in ("mandatory", "required")
            and plan.restoration.strip().lower() in ("", "none")
        ):
            excluded.append(
                ExcludedPlanItem(
                    planId=plan.plan_id,
                    insurer=plan.insurer,
                    planName=plan.plan_name,
                    why="Does not include sum-insured restoration.",
                    reasonCode="RESTORATION_REQUIRED",
                )
            )
            continue

        # Priority-incompatibility check: when short waiting period is prioritized,
        # a plan combining both a >=36-month waiting period and >0% co-payment is unsuitable.
        if (
            short_wait_top_priority
            and plan.ped_waiting_months >= 36
            and plan.copay_pct > 0
        ):
            excluded.append(
                ExcludedPlanItem(
                    planId=plan.plan_id,
                    insurer=plan.insurer,
                    planName=plan.plan_name,
                    why=(
                        f"{plan.copay_pct:g}% co-payment and "
                        f"{_format_waiting_label(plan.ped_waiting_months)} "
                        "do not suit your stated priorities."
                    ),
                    reasonCode="PRIORITY_MISMATCH",
                )
            )
            continue

        # Deterministic component scoring
        wait_score = _score_waiting_period(plan.ped_waiting_months)
        copay_score = _score_copay(plan.copay_pct)
        room_score = _score_room_rent(plan.room_rent_rule, requirement.room_rent_preference)
        rest_score = _score_restoration(plan.restoration)

        if requirement.maternity_preference in ("required", "mandatory", "preferred"):
            mat_score = 1.0 if plan.maternity_covered else 0.0
        else:
            mat_score = 0.5

        hosp_norm = min(1.0, (plan.cashless_hospitals or 0) / 12000.0)
        csr_norm = (plan.claim_settlement_ratio or 90.0) / 100.0
        net_csr_score = 0.5 * hosp_norm + 0.5 * csr_norm

        content_score = (
            norm_weights["waiting_period"] * wait_score
            + norm_weights["copay"] * copay_score
            + norm_weights["room_rent"] * room_score
            + norm_weights["restoration"] * rest_score
            + norm_weights["maternity"] * mat_score
            + norm_weights["network_and_csr"] * net_csr_score
        )
        content_score = round(min(1.0, max(0.0, content_score)), 4)

        # Priority tier ensures collaborative score cannot invert explicit top-priority ordering
        tier_parts: list[int] = []
        if short_wait_top_priority:
            tier_parts.append(-plan.ped_waiting_months)
        if requirement.copay_preference in ("mandatory", "required", "preferred"):
            tier_parts.append(1 if plan.copay_pct == 0 else 0)
        if requirement.maternity_preference in ("required", "mandatory", "preferred"):
            tier_parts.append(1 if plan.maternity_covered else 0)
        priority_tier = tuple(tier_parts)

        matched_benefits: list[str] = []
        trade_offs: list[str] = []

        if plan.copay_pct == 0:
            matched_benefits.append("No co-payment")
        else:
            trade_offs.append(f"{plan.copay_pct:g}% co-payment applies")

        if plan.ped_waiting_months <= 24:
            matched_benefits.append(_format_waiting_label(plan.ped_waiting_months).capitalize())
        else:
            trade_offs.append(_format_waiting_label(plan.ped_waiting_months).capitalize())

        if "any room" in plan.room_rent_rule.lower():
            matched_benefits.append("Any room allowed")
        elif "single private" in plan.room_rent_rule.lower():
            matched_benefits.append("Single private room")
        else:
            trade_offs.append(f"Room rent: {plan.room_rent_rule}")

        if plan.restoration.strip().lower() not in ("", "none"):
            matched_benefits.append(f"Restoration: {plan.restoration}")
        else:
            trade_offs.append("No sum-insured restoration")

        if plan.maternity_covered:
            matched_benefits.append(f"Maternity: {plan.maternity_cover}")
        elif requirement.maternity_preference != "not_required":
            trade_offs.append("Maternity is not covered")
        else:
            trade_offs.append("Maternity is not covered (not required)")

        if plan.cashless_hospitals:
            matched_benefits.append(f"{plan.cashless_hospitals:,} cashless hospitals")

        candidates.append(
            ContentScoreResult(
                plan=plan,
                content_score=content_score,
                priority_tier=priority_tier,
                matched_benefits=matched_benefits,
                trade_offs=trade_offs,
            )
        )

    return candidates, excluded
