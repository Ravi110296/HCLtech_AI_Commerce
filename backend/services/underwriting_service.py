"""Deterministic proposal & underwriting rules engine (SS-D1, SS-D2, SS-D3)."""

from __future__ import annotations

import secrets
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.database import SessionLocal
from app.models.health_declaration import HealthDeclaration
from app.models.nominee import Nominee
from app.models.proposal import Proposal
from app.models.proposal_member import ProposalMember
from app.models.underwriting_decision import UnderwritingDecision

_REFERRAL_CONDITIONS = ("cancer", "heart", "cardiac", "kidney", "renal", "hiv")


class ProposalMemberInput(BaseModel):
    full_name: str = Field(..., min_length=1)
    relationship: Literal["self", "spouse", "child"]
    date_of_birth: date
    gender: str = "Unspecified"
    has_pre_existing_condition: bool = False
    condition_details: str = ""
    since_year: str = ""


class ProposalSubmission(BaseModel):
    customer_id: str
    quote_id: str
    plan_id: str
    sum_insured: int
    members: list[ProposalMemberInput] = Field(..., min_length=1)
    nominee_name: str = Field(..., min_length=2)
    nominee_relationship: str = Field(..., min_length=2)
    nominee_share: float = Field(default=100.0, gt=0.0, le=100.0)
    address: str = Field(..., min_length=5)
    truth_declaration: bool
    wording_acknowledged: bool


class UnderwritingOutcome(BaseModel):
    proposal_id: str
    proposal_number: str
    decision: Literal["ACCEPTED", "REFERRED", "DECLINED"]
    reasons: list[str]
    can_proceed_to_payment: bool


def _age_on(dob: date, ref: date | None = None) -> int:
    today = ref or date.today()
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))


def evaluate_underwriting_rules(submission: ProposalSubmission) -> tuple[Literal["ACCEPTED", "REFERRED", "DECLINED"], list[str]]:
    """Evaluate SS-D2 deterministic underwriting rules without LLM involvement."""
    reasons: list[str] = []
    today = date.today()

    for member in submission.members:
        age = _age_on(member.date_of_birth, today)
        if member.relationship == "child":
            days_old = (today - member.date_of_birth).days
            if days_old < 91 or age > 25:
                return (
                    "DECLINED",
                    [
                        f"Child member '{member.full_name}' (age {age}) is outside entry age limits (91 days to 25 years)."
                    ],
                )
        else:
            if age < 18 or age > 65:
                return (
                    "DECLINED",
                    [
                        f"Adult member '{member.full_name}' (age {age}) is outside entry age limits (18 to 65 years)."
                    ],
                )

    if submission.sum_insured > 2_000_000:
        reasons.append(
            "Sum insured above INR 20 lakh requires medical tests and underwriter review."
        )

    for member in submission.members:
        if member.has_pre_existing_condition:
            details_lower = (member.condition_details or "").lower()
            if any(term in details_lower for term in _REFERRAL_CONDITIONS):
                reasons.append(
                    f"Declared condition '{member.condition_details}' for {member.full_name} requires underwriter referral."
                )

    if reasons:
        return "REFERRED", reasons

    accepted_notes = [
        "All member entry ages are within limits (adults 18-65, children 91 days-25 years).",
        f"Cover amount INR {submission.sum_insured:,} is within standard non-medical limit (<= INR 20 lakh).",
    ]
    for member in submission.members:
        if member.has_pre_existing_condition and member.condition_details:
            accepted_notes.append(
                f"{member.full_name}'s declared condition ({member.condition_details}) is accepted with the plan's standard waiting period and no extra premium."
            )
    return "ACCEPTED", accepted_notes


def submit_proposal(
    submission: ProposalSubmission, db: Session | None = None
) -> UnderwritingOutcome:
    """Evaluate underwriting rules and persist proposal + decision to PostgreSQL."""
    if not submission.truth_declaration or not submission.wording_acknowledged:
        raise ValueError("Both declarations must be ticked before submitting a proposal.")

    decision, reasons = evaluate_underwriting_rules(submission)
    own_session = db is None
    session = db or SessionLocal()
    try:
        prop_num = f"PROP-{date.today().strftime('%y%m')}-{secrets.randbelow(9000) + 1000}"
        prop = Proposal(
            proposal_number=prop_num,
            customer_id=uuid.UUID(submission.customer_id),
            quote_id=uuid.UUID(submission.quote_id),
            plan_id=uuid.UUID(submission.plan_id),
            sum_insured=Decimal(submission.sum_insured),
            status="SUBMITTED" if decision != "DECLINED" else "DECLINED",
            underwriting_status=decision,
            health_declaration=submission.address,
            submitted_at=datetime.now(timezone.utc),
        )
        session.add(prop)
        session.flush()

        for m in submission.members:
            pm = ProposalMember(
                proposal_id=prop.id,
                full_name=m.full_name,
                relationship=m.relationship,
                date_of_birth=m.date_of_birth,
                gender=m.gender,
            )
            session.add(pm)
            session.flush()

            cond_lower = (m.condition_details or "").lower()
            hd = HealthDeclaration(
                proposal_member_id=pm.id,
                has_pre_existing_condition=m.has_pre_existing_condition,
                condition_details=m.condition_details or None,
                has_hypertension="hypertension" in cond_lower,
                has_diabetes="diabetes" in cond_lower,
                other_declarations=f"Since: {m.since_year}" if m.since_year else None,
                declaration_status=decision,
            )
            session.add(hd)

        nominee = Nominee(
            proposal_id=prop.id,
            full_name=submission.nominee_name,
            relationship=submission.nominee_relationship,
            share_percentage=Decimal(str(submission.nominee_share)),
        )
        session.add(nominee)

        uw = UnderwritingDecision(
            proposal_id=prop.id,
            decision=decision,
            reason=" | ".join(reasons),
            reviewed_by="SYSTEM_RULE_ENGINE",
        )
        session.add(uw)
        session.commit()

        return UnderwritingOutcome(
            proposal_id=str(prop.id),
            proposal_number=prop_num,
            decision=decision,
            reasons=reasons,
            can_proceed_to_payment=(decision == "ACCEPTED"),
        )
    except Exception:
        session.rollback()
        raise
    finally:
        if own_session:
            session.close()
