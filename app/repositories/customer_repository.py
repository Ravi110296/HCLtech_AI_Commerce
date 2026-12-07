import uuid
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.customer import Customer


def create_customer(
    db: Session,
    full_name: str,
    email: str,
    phone: str,
) -> Customer:
    """Create and persist a new customer."""

    customer = Customer(
        full_name=full_name,
        email=email.strip().lower(),
        phone=phone.strip(),
    )

    db.add(customer)
    db.commit()
    db.refresh(customer)

    return customer


def get_customer_by_id(
    db: Session,
    customer_id: uuid.UUID,
) -> Optional[Customer]:
    """Find a customer using their UUID."""

    statement = select(Customer).where(Customer.id == customer_id)
    return db.scalar(statement)


def get_customer_by_email(
    db: Session,
    email: str,
) -> Optional[Customer]:
    """Find a customer using their email address."""

    statement = select(Customer).where(
        Customer.email == email.strip().lower()
    )
    return db.scalar(statement)


def get_customer_by_phone(
    db: Session,
    phone: str,
) -> Optional[Customer]:
    """Find a customer using their phone number."""

    statement = select(Customer).where(
        Customer.phone == phone.strip()
    )
    return db.scalar(statement)


def update_customer(
    db: Session,
    customer_id: uuid.UUID,
    **updates,
) -> Optional[Customer]:
    """Update permitted customer fields."""

    allowed_fields = {"full_name", "email", "phone", "kyc_status"}

    customer = get_customer_by_id(db, customer_id)

    if customer is None:
        return None

    for field, value in updates.items():
        if field not in allowed_fields:
            raise ValueError(f"Field cannot be updated: {field}")

        if field == "email":
            value = value.strip().lower()
        elif isinstance(value, str):
            value = value.strip()

        setattr(customer, field, value)

    db.commit()
    db.refresh(customer)

    return customer


def list_customers(
    db: Session,
    limit: int = 100,
    offset: int = 0,
) -> list[Customer]:
    """Return customers with pagination."""

    if limit < 1 or offset < 0:
        raise ValueError("Invalid pagination parameters")

    statement = (
        select(Customer)
        .order_by(Customer.created_at.desc())
        .limit(limit)
        .offset(offset)
    )

    return list(db.scalars(statement).all())
