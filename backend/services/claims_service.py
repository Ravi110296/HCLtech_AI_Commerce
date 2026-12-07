"""Claims submission, document tracking, and deterministic eligibility checks."""

from __future__ import annotations

import secrets
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.database import SessionLocal
from app.models.claim import Claim
from app.models.claim_document import ClaimDocument
from app.models.claim_status_history import ClaimStatusHistory
from app.models.policy import Policy

REQUIRED_CASHLESS_DOCS = ["Health Card / ID", "Doctor's Advice", "Cost Estimate", "Discharge Summary"]


def submit_claim(
    *,
    customer_id: str,
    policy_id: str,
    policy_member_id: str,
    hospital_name: str,
    admission_date: date,
    claim_type: str,
    estimated_amount: int,
    description: str = "",
    uploaded_doc_types: list[str] | None = None,
    db: Session | None = None,
) -> dict:
    """Create a claim with ownership verification, initial tracker steps, and doc checks."""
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
        if pol.status != "ACTIVE":
            raise ValueError(f"Claims cannot be raised on policy with status {pol.status}.")

        claim_no = f"CL-{date.today().strftime('%y')}-{secrets.randbelow(9000) + 1000}"
        docs = uploaded_doc_types or []
        pre_admission_ready = all(
            req in docs for req in ("Health Card / ID", "Doctor's Advice", "Cost Estimate")
        )
        eligibility_notes: list[str] = []
        in_force = pol.start_date <= admission_date <= pol.end_date
        within_cover = Decimal(estimated_amount) <= pol.sum_insured
        if not in_force:
            eligibility_notes.append("Admission date is outside policy coverage dates.")
        if not within_cover:
            eligibility_notes.append(
                f"Estimate INR {estimated_amount:,} exceeds sum insured INR {int(pol.sum_insured):,}."
            )
        if in_force and within_cover:
            eligibility_notes.append(
                "Preliminary deterministic check passed (policy in force & within sum insured). Pending Claims Officer decision."
            )

        status = "ELIGIBILITY_CHECK" if pre_admission_ready else "INTIMATED"

        claim = Claim(
            claim_number=claim_no,
            policy_id=pol.id,
            policy_member_id=uuid.UUID(policy_member_id),
            hospital_name=hospital_name.strip(),
            admission_date=admission_date,
            claim_type=claim_type,
            estimated_amount=Decimal(estimated_amount),
            status=status,
            description=description or " | ".join(eligibility_notes),
        )
        session.add(claim)
        session.flush()

        for doc_type in docs:
            session.add(
                ClaimDocument(
                    claim_id=claim.id,
                    document_name=f"{claim_no}_{doc_type.replace(' ', '_')}.pdf",
                    document_type=doc_type,
                    file_path=f"uploads/claims/{claim_no}/{doc_type}.pdf",
                )
            )

        session.add(
            ClaimStatusHistory(
                claim_id=claim.id,
                previous_status=None,
                new_status="INTIMATED",
                remarks="Claim intimated by customer.",
                changed_by=customer_id,
            )
        )
        if pre_admission_ready:
            session.add(
                ClaimStatusHistory(
                    claim_id=claim.id,
                    previous_status="INTIMATED",
                    new_status="DOCUMENTS_COMPLETE",
                    remarks="Pre-admission documents received (Discharge Summary due after discharge).",
                    changed_by="SYSTEM",
                )
            )
            session.add(
                ClaimStatusHistory(
                    claim_id=claim.id,
                    previous_status="DOCUMENTS_COMPLETE",
                    new_status="ELIGIBILITY_CHECK",
                    remarks=" | ".join(eligibility_notes) + " Human claims officer decides final payout.",
                    changed_by="SYSTEM_ELIGIBILITY_CHECK",
                )
            )

        session.commit()
        return {
            "claim_id": str(claim.id),
            "claim_number": claim_no,
            "status": status,
            "eligibility_notes": eligibility_notes,
            "missing_documents": [d for d in REQUIRED_CASHLESS_DOCS if d not in docs],
        }
    except Exception:
        session.rollback()
        raise
    finally:
        if own_session:
            session.close()


def list_customer_claims(customer_id: str, db: Session | None = None) -> list[dict]:
    """List all claims and tracker history strictly belonging to `customer_id`."""
    own_session = db is None
    session = db or SessionLocal()
    try:
        uid = uuid.UUID(customer_id)
        policies = list(session.scalars(select(Policy).where(Policy.customer_id == uid)).all())
        pol_map = {p.id: p.policy_number for p in policies}
        if not pol_map:
            return []

        claims = list(
            session.scalars(
                select(Claim)
                .where(Claim.policy_id.in_(list(pol_map.keys())))
                .order_by(Claim.submitted_at.desc())
            ).all()
        )
        out = []
        for cl in claims:
            docs = list(
                session.scalars(select(ClaimDocument).where(ClaimDocument.claim_id == cl.id)).all()
            )
            history = list(
                session.scalars(
                    select(ClaimStatusHistory)
                    .where(ClaimStatusHistory.claim_id == cl.id)
                    .order_by(ClaimStatusHistory.changed_at.asc())
                ).all()
            )
            received = [d.document_type for d in docs]
            out.append(
                {
                    "claim_id": str(cl.id),
                    "claim_number": cl.claim_number,
                    "policy_number": pol_map.get(cl.policy_id, ""),
                    "hospital_name": cl.hospital_name,
                    "admission_date": cl.admission_date,
                    "claim_type": cl.claim_type,
                    "estimated_amount": int(cl.estimated_amount),
                    "status": cl.status,
                    "received_documents": received,
                    "due_documents": [d for d in REQUIRED_CASHLESS_DOCS if d not in received],
                    "tracker": [
                        {
                            "status": h.new_status,
                            "remarks": h.remarks,
                            "at": h.changed_at.strftime("%Y-%m-%d %H:%M"),
                        }
                        for h in history
                    ],
                }
            )
        return out
    finally:
        if own_session:
            session.close()
