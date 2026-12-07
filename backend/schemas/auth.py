"""Authentication, registration, and customer profile schemas."""

from __future__ import annotations

import re
from datetime import date

from pydantic import BaseModel, Field, field_validator

_PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
_PIN_RE = re.compile(r"^[1-9][0-9]{5}$")
_MOBILE_RE = re.compile(r"^[6-9][0-9]{9}$")
_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


class RegisterRequest(BaseModel):
    """Customer self-registration payload enforcing SS-A1 validation rules."""

    full_name: str = Field(..., min_length=2, max_length=150)
    date_of_birth: date
    mobile: str
    email: str
    pan: str
    pin_code: str
    password: str
    consent: bool

    @field_validator("full_name")
    @classmethod
    def _validate_name(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 2:
            raise ValueError("Please enter your full name as shown on your PAN card.")
        return cleaned

    @field_validator("date_of_birth")
    @classmethod
    def _validate_age_18(cls, v: date) -> date:
        today = date.today()
        age = today.year - v.year - ((today.month, today.day) < (v.month, v.day))
        if age < 18:
            raise ValueError("Customer must be at least 18 years old to register.")
        return v

    @field_validator("mobile")
    @classmethod
    def _validate_mobile(cls, v: str) -> str:
        cleaned = v.strip()
        if not _MOBILE_RE.match(cleaned):
            raise ValueError("Mobile number must be a valid 10-digit Indian number.")
        return cleaned

    @field_validator("email")
    @classmethod
    def _validate_email(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if not _EMAIL_RE.match(cleaned):
            raise ValueError("Please enter a valid email address.")
        return cleaned

    @field_validator("pan")
    @classmethod
    def _validate_pan(cls, v: str) -> str:
        cleaned = v.strip().upper()
        if not _PAN_RE.match(cleaned):
            raise ValueError(
                "PAN must be 10 characters: 5 letters, 4 digits, 1 letter (e.g. ABCDE1234F)."
            )
        return cleaned

    @field_validator("pin_code")
    @classmethod
    def _validate_pin(cls, v: str) -> str:
        cleaned = v.strip()
        if not _PIN_RE.match(cleaned):
            raise ValueError("PIN code must be a valid 6-digit Indian PIN code.")
        return cleaned

    @field_validator("password")
    @classmethod
    def _validate_password(cls, v: str) -> str:
        if (
            len(v) < 8
            or not any(c.isupper() for c in v)
            or not any(c.islower() for c in v)
            or not any(c.isdigit() for c in v)
        ):
            raise ValueError(
                "Password must be at least 8 characters and include uppercase, lowercase, and a digit."
            )
        return v

    @field_validator("consent")
    @classmethod
    def _validate_consent(cls, v: bool) -> bool:
        if not v:
            raise ValueError("Consent is required to create an account.")
        return v


class LoginRequest(BaseModel):
    """Customer sign-in payload."""

    identifier: str = Field(..., min_length=3)
    password: str = Field(..., min_length=1)

    @field_validator("identifier")
    @classmethod
    def _clean_identifier(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Please enter your registered email or mobile number.")
        return cleaned


class CustomerProfile(BaseModel):
    """Authenticated customer profile stored in Streamlit session state."""

    customer_id: str
    full_name: str
    email: str
    mobile: str
    role: str = "CUSTOMER"
    masked_pan: str
    kyc_status: str = "PENDING"
    pin_code: str = ""
    city: str = ""
    date_of_birth: date | None = None
    mobile_verified: bool = False


class AuthResult(BaseModel):
    """Outcome returned by AuthService registration, OTP verification, and login."""

    success: bool
    message: str
    customer: CustomerProfile | None = None
    id_token: str | None = None
    refresh_token: str | None = None
    auth_provider: str = "firebase"
    simulated_otp_hint: str | None = None
