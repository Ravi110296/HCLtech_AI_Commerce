"""PostgreSQL repository adapters connecting AI-A to Person 2's SQLAlchemy models."""

from __future__ import annotations

import hashlib
import re

from sqlalchemy import select

from ai.advisor.schemas import InteractionRecord, PlanSummary
from app.db.database import SessionLocal
from app.models.ai_interaction_log import AIInteractionLog
from app.models.insurance_plan import InsurancePlan
from app.models.plan_benefit import PlanBenefit
from app.models.quote import Quote

_NUM_RE = re.compile(r"[\d,]+(?:\.\d+)?")


def _extract_number(text: str | None, default: float = 0.0) -> float:
    if not text:
        return default
    m = _NUM_RE.search(text)
    if not m:
        return default
    return float(m.group(0).replace(",", ""))


class PostgresPlanCatalogueRepository:
    """Implements `PlanCatalogueRepositoryProtocol` backed by PostgreSQL."""

    def list_active_plans(self, product_line: str = "health") -> list[PlanSummary]:
        if product_line != "health":
            return []
        db = SessionLocal()
        try:
            plans = list(
                db.scalars(
                    select(InsurancePlan)
                    .where(InsurancePlan.is_active.is_(True))
                    .order_by(InsurancePlan.plan_name)
                ).all()
            )
            results: list[PlanSummary] = []
            for plan in plans:
                benefits = list(
                    db.scalars(
                        select(PlanBenefit).where(PlanBenefit.plan_id == plan.id)
                    ).all()
                )
                bmap = {b.benefit_name.lower(): b for b in benefits}

                available_si: list[int] = []
                if plan.base_premium_5l is not None:
                    available_si.append(500_000)
                if plan.base_premium_10l is not None:
                    available_si.append(1_000_000)
                if plan.base_premium_20l is not None:
                    available_si.append(2_000_000)

                insurer = (
                    bmap["insurer"].benefit_value
                    if "insurer" in bmap and bmap["insurer"].benefit_value
                    else "SecureShield Partner"
                )
                room_rent = (
                    bmap["room_rent"].benefit_value
                    if "room_rent" in bmap and bmap["room_rent"].benefit_value
                    else "Single private room"
                )
                copay_pct = (
                    _extract_number(bmap["copay_pct"].benefit_value, 0.0)
                    if "copay_pct" in bmap
                    else 0.0
                )
                ped_months = (
                    int(bmap["ped_waiting"].waiting_period_months)
                    if "ped_waiting" in bmap
                    and bmap["ped_waiting"].waiting_period_months is not None
                    else 36
                )
                restoration = (
                    bmap["restoration"].benefit_value
                    if "restoration" in bmap and bmap["restoration"].benefit_value
                    else "None"
                )
                maternity_val = (
                    bmap["maternity"].benefit_value
                    if "maternity" in bmap and bmap["maternity"].benefit_value
                    else "Not covered"
                )
                maternity_covered = bool(
                    maternity_val
                    and "not covered" not in maternity_val.lower()
                    and maternity_val.lower() != "none"
                )
                cashless = (
                    int(_extract_number(bmap["cashless_hospitals"].benefit_value, 0))
                    if "cashless_hospitals" in bmap
                    else None
                )
                csr = (
                    _extract_number(bmap["claim_settlement_ratio"].benefit_value, 94.0)
                    if "claim_settlement_ratio" in bmap
                    else None
                )

                results.append(
                    PlanSummary(
                        plan_id=plan.plan_name,
                        plan_name=plan.plan_name,
                        insurer=insurer,
                        product_line="health",
                        available_sum_insured=available_si,
                        room_rent_rule=room_rent,
                        copay_pct=copay_pct,
                        ped_waiting_months=ped_months,
                        restoration=restoration,
                        maternity_cover=maternity_val,
                        maternity_covered=maternity_covered,
                        cashless_hospitals=cashless,
                        claim_settlement_ratio=csr,
                        is_active=plan.is_active,
                    )
                )
            return results
        finally:
            db.close()


class PostgresInteractionRepository:
    """Implements `InteractionRepositoryProtocol` from pseudonymous DB quote/AI events."""

    def list_interactions(
        self, product_line: str = "health"
    ) -> list[InteractionRecord]:
        if product_line != "health":
            return []
        db = SessionLocal()
        try:
            plans = {
                p.id: p.plan_name
                for p in db.scalars(select(InsurancePlan)).all()
            }
            records: list[InteractionRecord] = []

            # Quote events (weight 4.0)
            for q in db.scalars(select(Quote)).all():
                if q.customer_id and q.plan_id in plans:
                    pseudo = hashlib.sha256(str(q.customer_id).encode()).hexdigest()[:16]
                    records.append(
                        InteractionRecord(
                            pseudo_customer_key=str(q.customer_id),
                            plan_id=plans[q.plan_id],
                            event_type="quote_saved",
                            event_weight=4.0,
                            timestamp=q.created_at,
                        )
                    )
                    # Also keep hashed key alias unused unless caller passes hashed ID
                    _ = pseudo

            # Synthetic/logged plan interaction events stored in ai_interaction_logs
            # with ai_module='PLAN_INTERACTION' and user_query='plan:<plan_name>|event:<type>|weight:<w>'
            logs = list(
                db.scalars(
                    select(AIInteractionLog).where(
                        AIInteractionLog.ai_module == "PLAN_INTERACTION"
                    )
                ).all()
            )
            for row in logs:
                parts = dict(
                    item.split(":", 1)
                    for item in (row.user_query or "").split("|")
                    if ":" in item
                )
                plan_name = parts.get("plan")
                event_type = parts.get("event", "viewed")
                weight = float(parts.get("weight", "1.0"))
                pseudo_key = parts.get("pseudo") or (
                    str(row.customer_id) if row.customer_id else ""
                )
                if plan_name and pseudo_key:
                    records.append(
                        InteractionRecord(
                            pseudo_customer_key=pseudo_key,
                            plan_id=plan_name,
                            event_type=event_type,
                            event_weight=weight,
                            timestamp=row.created_at,
                        )
                    )
            return records
        finally:
            db.close()
