"""Idempotent sandbox payment, policy issuance, and free-look cancellation service."""

from __future__ import annotations

import secrets
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.database import SessionLocal
from app.models.claim import Claim
from app.models.payment import Payment
from app.models.policy import Policy
from app.models.policy_document import PolicyDocument
from app.models.policy_member import PolicyMember
from app.models.proposal import Proposal
from app.models.proposal_member import ProposalMember


class PaymentIssuanceResult(BaseModel):
    payment_id: str
    payment_reference: str
    payment_status: str
    policy_id: str | None = None
    policy_number: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    free_look_end_date: date | None = None
    idempotent_replay: bool = False
    message: str


def process_sandbox_payment_and_issue_policy(
    *,
    proposal_id: str,
    amount: int,
    payment_method: str,
    idempotency_key: str,
    simulate_failure: bool = False,
    start_date: date | None = None,
    db: Session | None = None,
) -> PaymentIssuanceResult:
    """Execute idempotent payment and issue policy strictly after payment success."""
    own_session = db is None
    session = db or SessionLocal()
    try:
        # 1. Idempotency check
        existing_pay = session.scalar(
            select(Payment).where(Payment.idempotency_key == idempotency_key)
        )
        if existing_pay is not None:
            existing_pol = session.scalar(
                select(Policy).where(Policy.payment_id == existing_pay.id)
            )
            return PaymentIssuanceResult(
                payment_id=str(existing_pay.id),
                payment_reference=existing_pay.payment_reference,
                payment_status=existing_pay.status,
                policy_id=str(existing_pol.id) if existing_pol else None,
                policy_number=existing_pol.policy_number if existing_pol else None,
                start_date=existing_pol.start_date if existing_pol else None,
                end_date=existing_pol.end_date if existing_pol else None,
                free_look_end_date=existing_pol.free_look_end_date if existing_pol else None,
                idempotent_replay=True,
                message="Existing payment processed earlier (idempotent replay; no duplicate charge).",
            )

        prop_uuid = uuid.UUID(proposal_id)
        proposal = session.scalar(select(Proposal).where(Proposal.id == prop_uuid))
        if proposal is None:
            raise ValueError("Proposal not found.")
        if proposal.underwriting_status != "ACCEPTED":
            raise ValueError(
                f"Proposal underwriting status is {proposal.underwriting_status}; payment is not permitted."
            )

        pay_ref = f"PAY-{secrets.token_hex(4).upper()}"
        if simulate_failure:
            failed = Payment(
                proposal_id=proposal.id,
                payment_reference=pay_ref,
                amount=Decimal(amount),
                payment_method=payment_method,
                status="FAILED",
                idempotency_key=idempotency_key,
                transaction_id=None,
            )
            session.add(failed)
            session.commit()
            return PaymentIssuanceResult(
                payment_id=str(failed.id),
                payment_reference=pay_ref,
                payment_status="FAILED",
                message="Sandbox payment was declined. No policy was issued; you may retry.",
            )

        payment = Payment(
            proposal_id=proposal.id,
            payment_reference=pay_ref,
            amount=Decimal(amount),
            payment_method=payment_method,
            status="SUCCEEDED",
            idempotency_key=idempotency_key,
            transaction_id=f"TXN-{secrets.token_hex(5).upper()}",
            paid_at=datetime.now(timezone.utc),
        )
        session.add(payment)
        session.flush()

        eff_start = start_date or date.today()
        eff_end = eff_start + timedelta(days=364)
        free_look_end = eff_start + timedelta(days=29)
        policy_no = f"POL-HF-{eff_start.strftime('%y')}-{secrets.randbelow(900000) + 100000}"

        policy = Policy(
            policy_number=policy_no,
            customer_id=proposal.customer_id,
            proposal_id=proposal.id,
            payment_id=payment.id,
            sum_insured=proposal.sum_insured,
            premium_amount=Decimal(amount),
            status="ACTIVE",
            start_date=eff_start,
            end_date=eff_end,
            free_look_end_date=free_look_end,
        )
        session.add(policy)
        session.flush()

        prop_members = list(
            session.scalars(
                select(ProposalMember).where(ProposalMember.proposal_id == proposal.id)
            ).all()
        )
        for pm in prop_members:
            session.add(
                PolicyMember(
                    policy_id=policy.id,
                    full_name=pm.full_name,
                    relationship=pm.relationship,
                    date_of_birth=pm.date_of_birth,
                    member_status="ACTIVE",
                )
            )

        session.add(
            PolicyDocument(
                policy_id=policy.id,
                document_type="POLICY_SCHEDULE",
                document_name=f"{policy_no}_Schedule.pdf",
                file_path=f"generated/{policy_no}_Schedule.pdf",
            )
        )
        proposal.status = "ISSUED"
        session.commit()

        return PaymentIssuanceResult(
            payment_id=str(payment.id),
            payment_reference=pay_ref,
            payment_status="SUCCEEDED",
            policy_id=str(policy.id),
            policy_number=policy_no,
            start_date=eff_start,
            end_date=eff_end,
            free_look_end_date=free_look_end,
            message=f"Payment succeeded and policy {policy_no} has been issued.",
        )
    except Exception:
        session.rollback()
        raise
    finally:
        if own_session:
            session.close()


def list_customer_policies(customer_id: str, db: Session | None = None) -> list[dict]:
    """Return policies strictly belonging to `customer_id`."""
    own_session = db is None
    session = db or SessionLocal()
    try:
        uid = uuid.UUID(customer_id)
        policies = list(
            session.scalars(
                select(Policy)
                .where(Policy.customer_id == uid)
                .order_by(Policy.issued_at.desc())
            ).all()
        )
        results = []
        for pol in policies:
            members = list(
                session.scalars(
                    select(PolicyMember).where(PolicyMember.policy_id == pol.id)
                ).all()
            )
            results.append(
                {
                    "policy_id": str(pol.id),
                    "policy_number": pol.policy_number,
                    "sum_insured": int(pol.sum_insured),
                    "premium_amount": int(pol.premium_amount),
                    "status": pol.status,
                    "start_date": pol.start_date,
                    "end_date": pol.end_date,
                    "free_look_end_date": pol.free_look_end_date,
                    "members": [
                        {
                            "id": str(m.id),
                            "full_name": m.full_name,
                            "relationship": m.relationship,
                            "date_of_birth": m.date_of_birth,
                        }
                        for m in members
                    ],
                }
            )
        return results
    finally:
        if own_session:
            session.close()


def cancel_policy_within_freelook(
    *,
    customer_id: str,
    policy_id: str,
    as_of_date: date | None = None,
    db: Session | None = None,
) -> dict:
    """Cancel within 30-day free-look and calculate proportionate refund."""
    own_session = db is None
    session = db or SessionLocal()
    try:
        pol = session.scalar(
            select(Policy).where(
                Policy.id == uuid.UUID(policy_id),
                Policy.customer_id == uuid.UUID(customer_id),
            )
        )
        if pol is None:
            raise PermissionError("Policy not found for this customer.")
        if pol.status == "CANCELLED":
            return {"status": "CANCELLED", "refund_amount": 0, "reason": "Policy already cancelled."}

        today = as_of_date or date.today()
        if today > pol.free_look_end_date:
            raise ValueError("Free-look cancellation period (30 days) has expired.")

        existing_claim = session.scalar(select(Claim).where(Claim.policy_id == pol.id))
        if existing_claim is not None:
            pol.status = "CANCELLED"
            session.commit()
            return {
                "status": "CANCELLED",
                "refund_amount": 0,
                "reason": "Policy cancelled; no refund because a claim has been made.",
            }

        days_in_force = max(0, (today - pol.start_date).days + 1)
        proportionate_risk = (
            Decimal(pol.premium_amount) * Decimal(days_in_force) / Decimal("365")
        ).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        refund = max(0, int(pol.premium_amount) - int(proportionate_risk))
        pol.status = "CANCELLED"
        session.commit()
        return {
            "status": "CANCELLED",
            "days_in_force": days_in_force,
            "proportionate_risk_deducted": int(proportionate_risk),
            "refund_amount": refund,
            "reason": f"Cancelled within free-look ({days_in_force} day(s) in force).",
        }
    except Exception:
        session.rollback()
        raise
    finally:
        if own_session:
            session.close()
