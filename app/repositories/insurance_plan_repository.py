import uuid
from decimal import Decimal
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.insurance_plan import InsurancePlan


def create_insurance_plan(
    db: Session,
    plan_name: str,
    description: Optional[str] = None,
    base_premium_5l: Optional[Decimal] = None,
    base_premium_10l: Optional[Decimal] = None,
    base_premium_20l: Optional[Decimal] = None,
) -> InsurancePlan:
    """Create a new insurance plan."""

    plan = InsurancePlan(
        plan_name=plan_name.strip(),
        description=description,
        base_premium_5l=base_premium_5l,
        base_premium_10l=base_premium_10l,
        base_premium_20l=base_premium_20l,
    )

    db.add(plan)
    db.commit()
    db.refresh(plan)

    return plan


def get_plan_by_id(
    db: Session,
    plan_id: uuid.UUID,
) -> Optional[InsurancePlan]:
    """Retrieve an insurance plan by UUID."""

    statement = select(InsurancePlan).where(
        InsurancePlan.id == plan_id
    )
    return db.scalar(statement)


def get_plan_by_name(
    db: Session,
    plan_name: str,
) -> Optional[InsurancePlan]:
    """Retrieve an insurance plan by name."""

    statement = select(InsurancePlan).where(
        InsurancePlan.plan_name == plan_name.strip()
    )
    return db.scalar(statement)


def list_active_plans(
    db: Session,
) -> list[InsurancePlan]:
    """Return all active insurance plans."""

    statement = (
        select(InsurancePlan)
        .where(InsurancePlan.is_active.is_(True))
        .order_by(InsurancePlan.plan_name)
    )

    return list(db.scalars(statement).all())


def update_insurance_plan(
    db: Session,
    plan_id: uuid.UUID,
    **updates,
) -> Optional[InsurancePlan]:
    """Update permitted insurance plan fields."""

    allowed_fields = {
        "plan_name",
        "description",
        "base_premium_5l",
        "base_premium_10l",
        "base_premium_20l",
        "is_active",
    }

    plan = get_plan_by_id(db, plan_id)

    if plan is None:
        return None

    for field, value in updates.items():
        if field not in allowed_fields:
            raise ValueError(f"Field cannot be updated: {field}")

        if field == "plan_name":
            value = value.strip()

        setattr(plan, field, value)

    db.commit()
    db.refresh(plan)

    return plan
