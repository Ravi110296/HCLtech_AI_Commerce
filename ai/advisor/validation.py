"""Deterministic validation and clarification checks for AI-A requests."""

from __future__ import annotations

from dataclasses import dataclass, field

from ai.advisor.schemas import ExtractedRequirement


@dataclass(frozen=True)
class ValidationOutcome:
    """Outcome of validating extracted requirements prior to catalogue ranking."""

    is_valid: bool
    needs_clarification: bool = False
    clarifying_question: str | None = None
    is_guarantee_question: bool = False
    guidance_note: str | None = None
    underwriting_notices: list[str] = field(default_factory=list)


def validate_extracted_requirement(
    extracted: ExtractedRequirement,
    *,
    require_city: bool = False,
) -> ValidationOutcome:
    """Validate member ages, required quote inputs, and regulatory guardrails."""
    if extracted.coverage_guarantee_question:
        return ValidationOutcome(
            is_valid=False,
            is_guarantee_question=True,
            guidance_note=(
                "No health insurance plan can guarantee that every claim will be paid. "
                "Claims are assessed against the applicable policy wording, waiting periods, "
                "sum insured, co-payment, non-payable items, and underwriting disclosures. "
                "You can ask the SecureShield Policy Knowledge Assistant (AI-B) to inspect "
                "the exact exclusions and waiting periods in the approved wording."
            ),
        )

    missing: list[str] = []

    if not extracted.members:
        missing.append("who needs cover and their ages")
    else:
        if any(m.age is None for m in extracted.members):
            missing.append("the age of each family member")
        for m in extracted.members:
            if m.age is not None and (m.age < 0 or m.age > 120):
                return ValidationOutcome(
                    is_valid=False,
                    needs_clarification=True,
                    clarifying_question=(
                        f"Age {m.age} is not valid. Please share valid ages (0 to 120) "
                        "for each family member to be covered."
                    ),
                )

    if extracted.cover_amount is None or extracted.cover_amount <= 0:
        missing.append("your desired cover amount (for example INR 5, 10 or 20 lakh)")

    if require_city and not (extracted.city or extracted.pin_code):
        missing.append("your city or 6-digit PIN code")

    if missing:
        joined = (
            missing[0]
            if len(missing) == 1
            else ", ".join(missing[:-1]) + f" and {missing[-1]}"
        )
        return ValidationOutcome(
            is_valid=False,
            needs_clarification=True,
            clarifying_question=(
                f"To find matching plans and calculate exact premiums, please share {joined}."
            ),
        )

    # Non-decisional underwriting notices (underwriting rules belong to core services)
    notices: list[str] = []
    adult_ages = [
        m.age
        for m in extracted.members
        if m.age is not None and m.relationship != "child"
    ]
    if any(age > 65 or age < 18 for age in adult_ages):
        notices.append(
            "One or more adult members may fall outside standard entry-age bounds (18-65) "
            "and could be referred or declined during core underwriting review."
        )
    if extracted.cover_amount and extracted.cover_amount > 2_000_000:
        notices.append(
            "Cover amounts above INR 20 lakh typically require medical tests and "
            "underwriter review at proposal time."
        )

    return ValidationOutcome(is_valid=True, underwriting_notices=notices)
