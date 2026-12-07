"""Customer & KYC repository backed by PostgreSQL with in-memory fallback."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Optional

from sqlalchemy import select

from backend.schemas.auth import CustomerProfile


def mask_pan(pan: str) -> str:
    """Return masked Indian PAN (e.g. ABCDE****F)."""
    cleaned = pan.strip().upper()
    if len(cleaned) != 10:
        return "**********"
    return f"{cleaned[:5]}****{cleaned[-1]}"


@dataclass
class StoredCustomerRecord:
    """Internal customer auth + KYC record."""

    customer_id: str
    full_name: str
    email: str
    mobile: str
    role: str
    masked_pan: str
    encrypted_pan: str
    password_hash: str
    pin_code: str
    city: str
    date_of_birth: date
    kyc_status: str = "PENDING"
    mobile_verified: bool = False
    otp_code: str | None = None
    firebase_uid: str | None = None
    extra_metadata: dict = field(default_factory=dict)

    def to_profile(self) -> CustomerProfile:
        return CustomerProfile(
            customer_id=self.customer_id,
            full_name=self.full_name,
            email=self.email,
            mobile=self.mobile,
            role=self.role,
            masked_pan=self.masked_pan,
            kyc_status=self.kyc_status,
            pin_code=self.pin_code,
            city=self.city,
            date_of_birth=self.date_of_birth,
            mobile_verified=self.mobile_verified,
        )


class InMemoryCustomerRepository:
    """Customer repository persisting to PostgreSQL `customers` & `kyc_details` when available."""

    def __init__(self, use_postgres: bool = True) -> None:
        self._records: dict[str, StoredCustomerRecord] = {}
        self._by_email: dict[str, str] = {}
        self._by_mobile: dict[str, str] = {}
        self._use_postgres = use_postgres

    def _get_session(self):
        if not self._use_postgres:
            return None
        try:
            from app.db.database import SessionLocal

            return SessionLocal()
        except Exception:
            return None

    def get_by_id(self, customer_id: str) -> Optional[StoredCustomerRecord]:
        rec = self._records.get(customer_id)
        if rec is not None:
            return rec
        db = self._get_session()
        if db is None:
            return None
        try:
            from app.models.customer import Customer
            from app.models.kyc_detail import KYCDetail

            uid = uuid.UUID(customer_id)
            cust = db.scalar(select(Customer).where(Customer.id == uid))
            if cust is None:
                return None
            kyc = db.scalar(select(KYCDetail).where(KYCDetail.customer_id == cust.id))
            rec = StoredCustomerRecord(
                customer_id=str(cust.id),
                full_name=cust.full_name,
                email=cust.email,
                mobile=cust.phone,
                role="CUSTOMER",
                masked_pan=(kyc.verification_reference if kyc and kyc.verification_reference else "ABCDE****F"),
                encrypted_pan="",
                password_hash="",
                pin_code="411013",
                city="Pune",
                date_of_birth=date(1991, 3, 14),
                kyc_status=cust.kyc_status,
                mobile_verified=cust.kyc_status == "VERIFIED",
            )
            self._index_record(rec)
            return rec
        except Exception:
            return None
        finally:
            db.close()

    def get_by_email(self, email: str) -> Optional[StoredCustomerRecord]:
        key = email.strip().lower()
        cid = self._by_email.get(key)
        if cid and cid in self._records:
            return self._records[cid]
        db = self._get_session()
        if db is None:
            return None
        try:
            from app.models.customer import Customer

            cust = db.scalar(select(Customer).where(Customer.email == key))
            if cust is None:
                return None
            return self.get_by_id(str(cust.id))
        finally:
            db.close()

    def get_by_mobile(self, mobile: str) -> Optional[StoredCustomerRecord]:
        key = mobile.strip()
        cid = self._by_mobile.get(key)
        if cid and cid in self._records:
            return self._records[cid]
        db = self._get_session()
        if db is None:
            return None
        try:
            from app.models.customer import Customer

            cust = db.scalar(select(Customer).where(Customer.phone == key))
            if cust is None:
                return None
            return self.get_by_id(str(cust.id))
        finally:
            db.close()

    def _index_record(self, rec: StoredCustomerRecord) -> None:
        self._records[rec.customer_id] = rec
        self._by_email[rec.email.lower()] = rec.customer_id
        self._by_mobile[rec.mobile] = rec.customer_id

    def save(self, record: StoredCustomerRecord) -> StoredCustomerRecord:
        db = self._get_session()
        if db is not None:
            try:
                from app.models.customer import Customer
                from app.models.kyc_detail import KYCDetail

                existing = db.scalar(
                    select(Customer).where(Customer.email == record.email.lower())
                )
                if existing is None:
                    cust_uuid = uuid.uuid4()
                    try:
                        cust_uuid = uuid.UUID(record.customer_id)
                    except ValueError:
                        record.customer_id = str(cust_uuid)
                    existing = Customer(
                        id=cust_uuid,
                        full_name=record.full_name,
                        email=record.email.lower(),
                        phone=record.mobile,
                        kyc_status=record.kyc_status,
                    )
                    db.add(existing)
                    db.flush()
                    kyc = KYCDetail(
                        customer_id=existing.id,
                        verification_type="PAN",
                        verification_reference=record.masked_pan,
                        verification_status=record.kyc_status,
                        verified_at=(
                            datetime.now(timezone.utc)
                            if record.kyc_status == "VERIFIED"
                            else None
                        ),
                    )
                    db.add(kyc)
                else:
                    record.customer_id = str(existing.id)
                    existing.full_name = record.full_name
                    existing.phone = record.mobile
                    existing.kyc_status = record.kyc_status
                    kyc = db.scalar(
                        select(KYCDetail).where(KYCDetail.customer_id == existing.id)
                    )
                    if kyc is not None:
                        kyc.verification_reference = record.masked_pan
                        kyc.verification_status = record.kyc_status
                        if record.kyc_status == "VERIFIED" and kyc.verified_at is None:
                            kyc.verified_at = datetime.now(timezone.utc)
                db.commit()
            except Exception:
                db.rollback()
            finally:
                db.close()

        self._index_record(record)
        return record
