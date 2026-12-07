import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.quote import Quote


def create_quote(
    db: Session,
    plan_id: uuid.UUID,
    sum_insured: Decimal,
    pincode: str,
    base_premium: Decimal,
    total_premium: Decimal,
    customer_id: Optional[uuid.UUID] = None,
    discount_amount: Decimal = Decimal("0.00"),
    addon_amount: Decimal = Decimal("0.00"),
    tax_amount: Decimal = Decimal("0.00"),
    validity_days: int = 7,
) -> Quote:
    """Create and persist an insurance quote."""

    if validity_days <= 0:
        raise ValueError("Quote validity must be positive")

    quote = Quote(
        customer_id=customer_id,
        plan_id=plan_id,
        sum_insured=sum_insured,
        pincode=pincode.strip(),
        base_premium=base_premium,
        discount_amount=discount_amount,
        addon_amount=addon_amount,
        tax_amount=tax_amount,
        total_premium=total_premium,
        status="GENERATED",
        expires_at=datetime.now(timezone.utc) + timedelta(days=validity_days),
    )

    db.add(quote)
    db.commit()
    db.refresh(quote)

    return quote


def get_quote_by_id(
    db: Session,
    quote_id: uuid.UUID,
) -> Optional[Quote]:
    """Retrieve a quote by UUID."""

    statement = select(Quote).where(Quote.id == quote_id)
    return db.scalar(statement)


def get_customer_quotes(
    db: Session,
    customer_id: uuid.UUID,
    limit: int = 100,
    offset: int = 0,
) -> list[Quote]:
    """Retrieve quotes belonging to a customer."""

    if limit < 1 or offset < 0:
        raise ValueError("Invalid pagination parameters")

    statement = (
        select(Quote)
        .where(Quote.customer_id == customer_id)
        .order_by(Quote.created_at.desc())
        .limit(limit)
        .offset(offset)
    )

    return list(db.scalars(statement).all())


def update_quote_status(
    db: Session,
    quote_id: uuid.UUID,
    status: str,
) -> Optional[Quote]:
    """Update the status of a quote."""

    allowed_statuses = {
        "GENERATED",
        "ACCEPTED",
        "EXPIRED",
        "CONVERTED",
        "CANCELLED",
    }

    if status not in allowed_statuses:
        raise ValueError(f"Invalid quote status: {status}")

    quote = get_quote_by_id(db, quote_id)

    if quote is None:
        return None

    quote.status = status

    db.commit()
    db.refresh(quote)

    return quote


def get_valid_quote(
    db: Session,
    quote_id: uuid.UUID,
) -> Optional[Quote]:
    """Retrieve a quote only if it is generated and not expired."""

    statement = select(Quote).where(
        Quote.id == quote_id,
        Quote.status == "GENERATED",
        Quote.expires_at > datetime.now(timezone.utc),
    )

    return db.scalar(statement)
