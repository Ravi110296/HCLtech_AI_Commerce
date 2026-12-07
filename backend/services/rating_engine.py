"""Deterministic SecureShield Rating Engine backed by PostgreSQL plan tables."""

from __future__ import annotations

import uuid
from decimal import Decimal, ROUND_HALF_UP

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai.advisor.schemas import PremiumQuoteRequest, PremiumQuoteResult
from app.db.database import SessionLocal
from app.models.insurance_plan import InsurancePlan
from app.models.plan_addon import PlanAddon
from backend.config.settings import load_settings

_ADDON_ALIASES = {
    "critical illness": "Critical Illness",
    "critical_illness": "Critical Illness",
    "personal accident": "Personal Accident",
    "personal_accident": "Personal Accident",
    "opd": "OPD",
    "outpatient": "OPD",
    "outpatient cover": "OPD",
}


def _round_half_up(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def get_family_type_factor(member_ages: list[int], relationships: list[str] | None = None) -> tuple[str, Decimal]:
    """Compute family-type label and deterministic rating factor (Section 3.12)."""
    if relationships and len(relationships) == len(member_ages):
        adults = sum(1 for r in relationships if r.lower() != "child")
        children = sum(1 for r in relationships if r.lower() == "child")
    else:
        adults = sum(1 for a in member_ages if a >= 18)
        children = sum(1 for a in member_ages if a < 18)

    if adults <= 1 and children == 0:
        return "1 adult", Decimal("1.00")
    if adults == 2 and children == 0:
        return "2 adults", Decimal("1.55")
    if adults == 2 and children == 1:
        return "2 adults and 1 child", Decimal("1.65")
    if adults == 2 and children >= 2:
        return "2 adults and 2 children", Decimal("1.75")
    if adults == 1 and children == 1:
        return "1 adult and 1 child", Decimal("1.35")
    return f"{adults} adults and {children} children", Decimal("1.50")


def get_age_band_factor(eldest_age: int) -> tuple[str, Decimal]:
    """Compute eldest-member age band and deterministic factor (Section 3.12)."""
    if eldest_age <= 30:
        return "Up to 30", Decimal("1.00")
    if eldest_age <= 35:
        return "31 to 35", Decimal("1.10")
    if eldest_age <= 40:
        return "36 to 40", Decimal("1.25")
    if eldest_age <= 45:
        return "41 to 45", Decimal("1.45")
    if eldest_age <= 50:
        return "46 to 50", Decimal("1.75")
    return "51 to 65", Decimal("2.10")


class QuoteBreakdown(BaseModel):
    """Full transparent premium breakdown matching Section 3.12 & SS-C2."""

    plan_id: str
    plan_name: str
    sum_insured: int
    family_type: str
    family_factor: float
    eldest_age: int
    age_band: str
    age_factor: float
    base_premium: int
    plan_premium: int
    online_discount: int
    selected_addons: list[str] = Field(default_factory=list)
    addons_total: int
    tax_rate: float
    taxes: int
    total_payable: int
    monthly_equivalent: int


def _resolve_plan(db: Session, plan_identifier: str) -> InsurancePlan:
    # Accept either UUID string or plan_name
    plan: InsurancePlan | None = None
    try:
        uid = uuid.UUID(str(plan_identifier))
        plan = db.scalar(select(InsurancePlan).where(InsurancePlan.id == uid))
    except ValueError:
        plan = None

    if plan is None:
        plan = db.scalar(
            select(InsurancePlan).where(InsurancePlan.plan_name == str(plan_identifier))
        )
    if plan is None:
        raise ValueError(f"Insurance plan '{plan_identifier}' not found in database.")
    return plan


def _base_for_cover(plan: InsurancePlan, cover_amount: int) -> Decimal:
    mapping = {
        500_000: plan.base_premium_5l,
        1_000_000: plan.base_premium_10l,
        2_000_000: plan.base_premium_20l,
    }
    base = mapping.get(int(cover_amount))
    if base is None:
        raise ValueError(
            f"Cover amount INR {cover_amount:,} is not offered for {plan.plan_name}."
        )
    return Decimal(base)


def calculate_quote_breakdown(
    *,
    plan_identifier: str,
    cover_amount: int,
    member_ages: list[int],
    relationships: list[str] | None = None,
    addons: list[str] | None = None,
    db: Session | None = None,
) -> QuoteBreakdown:
    """Calculate full deterministic premium breakdown from PostgreSQL rating tables."""
    if not member_ages:
        raise ValueError("At least one family member age is required.")

    own_session = db is None
    session = db or SessionLocal()
    try:
        plan = _resolve_plan(session, plan_identifier)
        base = _base_for_cover(plan, cover_amount)
        family_label, fam_factor = get_family_type_factor(member_ages, relationships)
        eldest = max(member_ages)
        age_band, age_factor = get_age_band_factor(eldest)

        plan_premium = _round_half_up(base * fam_factor * age_factor)
        online_discount = _round_half_up(Decimal(plan_premium) * Decimal("0.05"))

        addons_total = 0
        resolved_addons: list[str] = []
        if addons:
            plan_addons = list(
                session.scalars(
                    select(PlanAddon).where(
                        PlanAddon.plan_id == plan.id,
                        PlanAddon.is_active.is_(True),
                    )
                ).all()
            )
            by_name = {a.addon_name.lower(): a for a in plan_addons}
            for raw_addon in addons:
                canon = _ADDON_ALIASES.get(raw_addon.strip().lower(), raw_addon.strip())
                addon_row = by_name.get(canon.lower())
                if addon_row is not None:
                    addons_total += _round_half_up(Decimal(addon_row.annual_price))
                    resolved_addons.append(addon_row.addon_name)

        tax_rate = load_settings().tax_rate
        taxable = Decimal(plan_premium - online_discount + addons_total)
        taxes = _round_half_up(taxable * tax_rate)
        total_payable = int(plan_premium - online_discount + addons_total + taxes)
        monthly = _round_half_up(Decimal(total_payable) / Decimal("12"))

        return QuoteBreakdown(
            plan_id=str(plan.id),
            plan_name=plan.plan_name,
            sum_insured=int(cover_amount),
            family_type=family_label,
            family_factor=float(fam_factor),
            eldest_age=eldest,
            age_band=age_band,
            age_factor=float(age_factor),
            base_premium=_round_half_up(base),
            plan_premium=plan_premium,
            online_discount=online_discount,
            selected_addons=resolved_addons,
            addons_total=addons_total,
            tax_rate=float(tax_rate),
            taxes=taxes,
            total_payable=total_payable,
            monthly_equivalent=monthly,
        )
    finally:
        if own_session:
            session.close()


class PostgresPremiumCalculator:
    """Adapter implementing `ai.advisor.premium_adapter.PremiumCalculatorProtocol`."""

    def calculate_premium(self, request: PremiumQuoteRequest) -> PremiumQuoteResult:
        breakdown = calculate_quote_breakdown(
            plan_identifier=request.plan_id,
            cover_amount=request.cover_amount,
            member_ages=request.member_ages,
            relationships=request.relationships,
            addons=request.addons,
        )
        return PremiumQuoteResult(
            plan_id=request.plan_id,
            sum_insured=breakdown.sum_insured,
            base_premium=breakdown.base_premium,
            family_factor=breakdown.family_factor,
            age_factor=breakdown.age_factor,
            plan_premium=breakdown.plan_premium,
            online_discount=breakdown.online_discount,
            addons_total=breakdown.addons_total,
            taxes=breakdown.taxes,
            total_payable=breakdown.total_payable,
        )
