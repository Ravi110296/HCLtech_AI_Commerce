"""PII-safe logging and payload sanitization utilities."""

from __future__ import annotations

import logging
import re
from typing import Any

# Indian PAN: 5 letters, 4 digits, 1 letter (also mask lowercase/spaced variants)
_PAN_RE = re.compile(r"\b([A-Za-z]{5})(\d{4})([A-Za-z])\b")
# Aadhaar: 12 digits grouped as 4-4-4 or continuous
_AADHAAR_RE = re.compile(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b")
# Indian mobile numbers: optional +91/0 followed by 10 digits starting with 6-9
_MOBILE_RE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{9}(?!\d)")
# Email addresses
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
# Labeled full DOB patterns (e.g. "DOB: 14-03-1991" or "born 14 Mar 1991")
_DOB_RE = re.compile(
    r"(?i)\b(dob|date of birth|born)\s*[:=-]?\s*(\d{1,2}[-/\s](?:\d{1,2}|[A-Za-z]{3,9})[-/\s]\d{2,4})"
)

_SENSITIVE_KEYS = frozenset(
    {
        "pan",
        "pan_number",
        "pan_encrypted",
        "aadhaar",
        "aadhaar_number",
        "mobile",
        "phone",
        "email",
        "password",
        "password_hash",
        "dob",
        "date_of_birth",
        "health_declaration",
        "declared_conditions",
        "diagnoses",
        "claim_history",
        "otp",
    }
)


def mask_pii(text: str) -> str:
    """Mask PAN, Aadhaar, mobile numbers, emails, and labeled DOBs before logging or LLM calls."""
    if not text:
        return text

    masked = _EMAIL_RE.sub("[REDACTED_EMAIL]", text)
    masked = _PAN_RE.sub(lambda m: f"{m.group(1).upper()}****{m.group(3).upper()}", masked)
    masked = _AADHAAR_RE.sub("[REDACTED_AADHAAR]", masked)
    masked = _MOBILE_RE.sub("[REDACTED_MOBILE]", masked)
    masked = _DOB_RE.sub(r"\1 [REDACTED_DOB]", masked)
    return masked


def sanitize_payload(payload: Any) -> Any:
    """Recursively redact sensitive keys and mask PII strings in log/LLM payloads."""
    if isinstance(payload, dict):
        sanitized: dict[str, Any] = {}
        for key, value in payload.items():
            if str(key).lower() in _SENSITIVE_KEYS:
                sanitized[key] = "[REDACTED]"
            else:
                sanitized[key] = sanitize_payload(value)
        return sanitized
    if isinstance(payload, list):
        return [sanitize_payload(item) for item in payload]
    if isinstance(payload, tuple):
        return tuple(sanitize_payload(item) for item in payload)
    if isinstance(payload, str):
        return mask_pii(payload)
    return payload


def get_logger(name: str) -> logging.Logger:
    """Return a module logger with a clean default format if none is configured."""
    logger = logging.getLogger(name)
    if not logger.handlers and not logging.getLogger().handlers:
        handler = logging.StreamHandler()
        formatter = logging.Formatter(
            "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
    return logger
