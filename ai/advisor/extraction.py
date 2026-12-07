"""Natural-language requirement extraction with LLM + safe deterministic fallback."""

from __future__ import annotations

import re

from ai.advisor.prompts import EXTRACTION_SYSTEM_PROMPT
from ai.advisor.schemas import (
    AdvisorRequest,
    ExtractedRequirement,
    FamilyMemberInput,
)
from ai.shared.exceptions import LLMUnavailableError
from ai.shared.llm_factory import LLMClientProtocol
from ai.shared.logging_utils import get_logger, mask_pii

logger = get_logger(__name__)

_LAKH_RE = re.compile(
    r"(?i)(?:inr|rs\.?|₹)?\s*(\d+(?:\.\d+)?)\s*(?:lakh|lakhs|lac|lacs|l\b)"
)
_COVER_NUMERIC_RE = re.compile(
    r"(?i)(?:cover(?:\s+amount)?|sum\s+insured)\s*(?:of|is|:)?\s*(?:inr|rs\.?|₹)?\s*([\d,]{5,})"
)
_BUDGET_RE = re.compile(
    r"(?i)(?:under|below|within|max(?:imum)?(?:\s+budget)?|budget(?:\s+of|\s+below|\s+under)?)\s*"
    r"(?:inr|rs\.?|₹)?\s*([\d,]+(?:\.\d+)?)\s*(k)?(?:\s*(?:a\s+year|per\s+year|annually|/yr))?"
)
_PIN_RE = re.compile(r"\b([1-9]\d{5})\b")
_CITY_RE = re.compile(
    r"(?i)\b(?:live\s+in|in|from|city\s*[:=]?)\s+([A-Z][a-zA-Z]{2,}(?:\s+[A-Z][a-zA-Z]{2,})?)\b"
)
_AGES_LIST_RE = re.compile(r"(?i)\bages?\s*(?:are|is|:)?\s*([\d,\s]+(?:and\s+\d+)?)")
_SELF_AGE_RE = re.compile(r"(?i)\b(?:i(?:'m|\s+am)|self|me)\s*(?:is|age|:)?\s*(\d{1,3})\b")
_SPOUSE_AGE_RE = re.compile(
    r"(?i)\b(?:my\s+)?(wife|husband|spouse)\s*(?:is|age|:)?\s*(\d{1,3})\b"
)
_CHILD_AGE_RE = re.compile(
    r"(?i)\b(?:our|my)?\s*(son|daughter|child|kid)\s*(?:is|age|:)?\s*(\d{1,3})\b"
)
_FAMILY_COUNT_RE = re.compile(r"(?i)\bfamily\s+of\s+(one|two|three|four|five|\d+)\b")
_WORD_TO_INT = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}

_GUARANTEE_RE = re.compile(
    r"(?i)\b(definitely\s+pay|guarantee(?:d)?\s+(?:pay|payout|claim|cover)|"
    r"pay\s+all\s+(?:our\s+)?claims|100%\s+claim\s+guarantee)\b"
)
_NON_CITY_WORDS = frozenset(
    {"inr", "rs", "lakh", "lakhs", "code", "pune", "a", "the", "all", "india"}
    - {"pune"}
)


def _parse_inr_value(num_str: str, k_suffix: str | None = None) -> int:
    value = float(num_str.replace(",", ""))
    if k_suffix:
        value *= 1000
    return int(round(value))


def extract_requirements_deterministic(query: str) -> ExtractedRequirement:
    """Parse explicitly stated requirements deterministically without inventing missing fields."""
    safe_query = mask_pii(query)
    lower = safe_query.lower()

    if _GUARANTEE_RE.search(safe_query):
        return ExtractedRequirement(
            coverage_guarantee_question=True,
            interpreted_summary="Question asking whether claims are guaranteed to be paid",
        )

    members: list[FamilyMemberInput] = []
    # Try structured age-list phrasing first ("ages 35, 33 and 6")
    ages_list_match = _AGES_LIST_RE.search(safe_query)
    if ages_list_match:
        nums = [int(n) for n in re.findall(r"\d+", ages_list_match.group(1))]
        for idx, age in enumerate(nums):
            rel = "self" if idx == 0 else ("spouse" if idx == 1 else "child")
            members.append(FamilyMemberInput(relationship=rel, age=age))
    else:
        self_match = _SELF_AGE_RE.search(safe_query)
        if self_match:
            members.append(
                FamilyMemberInput(relationship="self", age=int(self_match.group(1)))
            )
        for sp in _SPOUSE_AGE_RE.finditer(safe_query):
            members.append(
                FamilyMemberInput(relationship="spouse", age=int(sp.group(2)))
            )
        for ch in _CHILD_AGE_RE.finditer(safe_query):
            members.append(
                FamilyMemberInput(relationship="child", age=int(ch.group(2)))
            )

    if not members:
        fam_count_match = _FAMILY_COUNT_RE.search(safe_query)
        if fam_count_match:
            raw_count = fam_count_match.group(1).lower()
            count = _WORD_TO_INT.get(raw_count) or int(raw_count)
            members = [FamilyMemberInput(relationship="other", age=None) for _ in range(count)]

    # Cover amount
    cover_amount: int | None = None
    lakh_match = _LAKH_RE.search(safe_query)
    if lakh_match:
        cover_amount = int(round(float(lakh_match.group(1)) * 100_000))
    else:
        cov_match = _COVER_NUMERIC_RE.search(safe_query)
        if cov_match:
            cover_amount = _parse_inr_value(cov_match.group(1))

    # Annual budget
    annual_budget: int | None = None
    budget_match = _BUDGET_RE.search(safe_query)
    if budget_match:
        annual_budget = _parse_inr_value(budget_match.group(1), budget_match.group(2))

    # City & PIN
    pin_match = _PIN_RE.search(safe_query)
    pin_code = pin_match.group(1) if pin_match else None

    city: str | None = None
    for cm in _CITY_RE.finditer(safe_query):
        candidate = cm.group(1).strip()
        if candidate.lower() not in {"inr", "rs", "lakh", "lakhs", "code", "india", "year"}:
            city = candidate
            break

    # Priorities & feature preferences
    priority_order: list[str] = []
    waiting_pref: str | None = None
    if "shortest waiting" in lower or "short waiting" in lower or "low waiting" in lower:
        waiting_pref = "short"
        if "first" in lower or "most important" in lower or "matters most" in lower:
            priority_order.append("short_waiting_period (most important)")
        else:
            priority_order.append("short_waiting_period (prefer)")

    copay_pref = None
    if any(p in lower for p in ("must have no co-pay", "must have no copay", "strictly no co-pay")):
        copay_pref = "mandatory"
        priority_order.append("no_copayment (must have)")
    elif any(p in lower for p in ("no co-pay", "no copay", "zero co-pay", "zero copay", "without co-pay")):
        copay_pref = "preferred"
        priority_order.append("no_copayment (prefer)")

    maternity_pref = None
    if any(
        p in lower
        for p in (
            "no maternity",
            "maternity isn't needed",
            "maternity is not needed",
            "maternity not required",
            "without maternity",
            "don't need maternity",
        )
    ):
        maternity_pref = "not_required"
        priority_order.append("maternity (not required)")
    elif "exclude maternity" in lower:
        maternity_pref = "excluded"
        priority_order.append("maternity (excluded)")
    elif "maternity" in lower:
        maternity_pref = "required"
        priority_order.append("maternity (required)")

    restoration_pref = None
    if "must have restoration" in lower:
        restoration_pref = "mandatory"
        priority_order.append("restoration (must have)")
    elif "restoration" in lower:
        restoration_pref = "preferred"
        priority_order.append("restoration (prefer)")

    room_pref = None
    if "any room" in lower:
        room_pref = "any_room"
    elif "single private" in lower or "private room" in lower:
        room_pref = "single_private"

    summary_parts: list[str] = []
    if members:
        ages = [str(m.age) for m in members if m.age is not None]
        if ages:
            summary_parts.append(f"Family of {len(members)} (ages {', '.join(ages)})")
        else:
            summary_parts.append(f"Family of {len(members)} (ages unspecified)")
    if city:
        summary_parts.append(city)
    if cover_amount:
        if cover_amount % 100_000 == 0:
            summary_parts.append(f"INR {cover_amount // 100_000} lakh")
        else:
            summary_parts.append(f"INR {cover_amount:,}")
    if annual_budget:
        summary_parts.append(f"budget under INR {annual_budget:,}")
    if waiting_pref:
        summary_parts.append("short waiting period")
    if maternity_pref == "required":
        summary_parts.append("maternity required")
    elif maternity_pref in ("not_required", "excluded"):
        summary_parts.append("no maternity")

    return ExtractedRequirement(
        members=members,
        city=city,
        pin_code=pin_code,
        cover_amount=cover_amount,
        annual_budget=annual_budget,
        room_rent_preference=room_pref,
        copay_preference=copay_pref,
        waiting_period_preference=waiting_pref,
        restoration_preference=restoration_pref,
        maternity_preference=maternity_pref,
        priority_order=priority_order,
        interpreted_summary=", ".join(summary_parts) if summary_parts else safe_query,
    )


def extract_requirements(
    request: AdvisorRequest,
    llm_client: LLMClientProtocol | None = None,
) -> tuple[ExtractedRequirement, bool]:
    """Extract and validate ExtractedRequirement via LLM with deterministic fallback.

    Returns (extracted_requirement, fallback_used).
    """
    if request.structured_override is not None:
        return request.structured_override, False

    safe_query = mask_pii(request.query)
    fallback_used = False

    if llm_client is not None:
        try:
            extracted = llm_client.invoke_structured(
                system_prompt=EXTRACTION_SYSTEM_PROMPT,
                user_prompt=safe_query,
                schema=ExtractedRequirement,
            )
        except LLMUnavailableError as exc:
            logger.warning("Falling back to deterministic requirement extraction: %s", exc)
            extracted = extract_requirements_deterministic(safe_query)
            fallback_used = True
    else:
        extracted = extract_requirements_deterministic(safe_query)
        fallback_used = True

    # Apply non-sensitive profile location defaults only if absent from query
    updates: dict[str, str] = {}
    if not extracted.city and request.profile_city:
        updates["city"] = request.profile_city
    if not extracted.pin_code and request.profile_pin_code:
        updates["pin_code"] = request.profile_pin_code
    if updates:
        extracted = extracted.model_copy(update=updates)

    return extracted, fallback_used
