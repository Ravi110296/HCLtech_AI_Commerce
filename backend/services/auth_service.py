"""Authentication, KYC, PAN encryption, and session verification service."""

from __future__ import annotations

import secrets
import uuid

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from cryptography.fernet import Fernet

from backend.config.settings import Settings, load_settings
from backend.repositories.memory_customer_repo import (
    InMemoryCustomerRepository,
    StoredCustomerRecord,
    mask_pan,
)
from backend.schemas.auth import AuthResult, CustomerProfile, LoginRequest, RegisterRequest
from backend.services.firebase_auth_client import (
    AuthConfigurationError,
    AuthenticationError,
    AuthProviderUnavailableError,
    DuplicateAccountError,
    FirebaseAuthClient,
)

_PIN_CITY_MAP = {
    "411013": "Pune",
    "411001": "Pune",
    "400001": "Mumbai",
    "560001": "Bengaluru",
    "110001": "New Delhi",
    "600001": "Chennai",
    "500001": "Hyderabad",
}


class AuthService:
    """Customer-only registration, simulated OTP/KYC, and Firebase/local login service."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        customer_repo: InMemoryCustomerRepository | None = None,
    ) -> None:
        self.settings = settings or load_settings()
        self.customer_repo = customer_repo or InMemoryCustomerRepository()
        self._hasher = PasswordHasher()
        self._fernet = self._build_fernet(self.settings.pan_encryption_key)
        self._firebase = (
            FirebaseAuthClient(
                api_key=self.settings.firebase_web_api_key,
                timeout_seconds=self.settings.firebase_timeout_seconds,
            )
            if self.settings.is_firebase_configured
            else None
        )

    @staticmethod
    def _build_fernet(configured_key: str) -> Fernet:
        if configured_key:
            try:
                return Fernet(configured_key.encode("utf-8"))
            except Exception:
                pass
        return Fernet(Fernet.generate_key())

    def _encrypt_pan(self, pan: str) -> str:
        return self._fernet.encrypt(pan.strip().upper().encode("utf-8")).decode("utf-8")

    def register_customer(self, payload: RegisterRequest) -> AuthResult:
        if self.customer_repo.get_by_email(payload.email) is not None:
            raise DuplicateAccountError(
                "An account with this email address already exists."
            )
        if self.customer_repo.get_by_mobile(payload.mobile) is not None:
            raise DuplicateAccountError(
                "An account with this mobile number already exists."
            )

        id_token = None
        refresh_token = None
        firebase_uid = None
        provider = self.settings.auth_mode

        if provider == "firebase":
            if self._firebase is None:
                raise AuthConfigurationError(
                    "Firebase API key is not configured. Set FIREBASE_API_KEY or AUTH_MODE=local_demo."
                )
            token = self._firebase.sign_up(email=payload.email, password=payload.password)
            id_token = token.id_token
            refresh_token = token.refresh_token
            firebase_uid = token.local_id
        else:
            id_token = f"local-token-{secrets.token_urlsafe(16)}"
            refresh_token = f"local-refresh-{secrets.token_urlsafe(16)}"

        otp_hint = f"{secrets.randbelow(900000) + 100000}"
        city = _PIN_CITY_MAP.get(payload.pin_code, "")
        record = StoredCustomerRecord(
            customer_id=str(uuid.uuid4()),
            full_name=payload.full_name,
            email=payload.email,
            mobile=payload.mobile,
            role="CUSTOMER",
            masked_pan=mask_pan(payload.pan),
            encrypted_pan=self._encrypt_pan(payload.pan),
            password_hash=self._hasher.hash(payload.password),
            pin_code=payload.pin_code,
            city=city,
            date_of_birth=payload.date_of_birth,
            kyc_status="PENDING",
            mobile_verified=False,
            otp_code=otp_hint,
            firebase_uid=firebase_uid,
        )
        saved = self.customer_repo.save(record)
        return AuthResult(
            success=True,
            message="Account created. Please complete simulated OTP & KYC verification.",
            customer=saved.to_profile(),
            id_token=id_token,
            refresh_token=refresh_token,
            auth_provider=provider,
            simulated_otp_hint=otp_hint,
        )

    def verify_simulated_otp(self, *, customer_id: str, otp_code: str) -> AuthResult:
        record = self.customer_repo.get_by_id(customer_id)
        if record is None:
            return AuthResult(success=False, message="Customer record not found.")

        cleaned = otp_code.strip()
        if not cleaned or (record.otp_code and cleaned != record.otp_code):
            return AuthResult(
                success=False,
                message="Invalid OTP. Please enter the 6-digit simulated OTP shown above.",
            )

        record.kyc_status = "VERIFIED"
        record.mobile_verified = True
        record.otp_code = None
        saved = self.customer_repo.save(record)
        return AuthResult(
            success=True,
            message="OTP and simulated PAN KYC verified successfully.",
            customer=saved.to_profile(),
            auth_provider=self.settings.auth_mode,
        )

    def login(self, payload: LoginRequest) -> AuthResult:
        ident = payload.identifier.strip()
        if "@" in ident:
            record = self.customer_repo.get_by_email(ident.lower())
            email = ident.lower()
        else:
            record = self.customer_repo.get_by_mobile(ident)
            email = record.email if record else ""

        if self.settings.auth_mode == "firebase":
            if self._firebase is None:
                raise AuthConfigurationError("Firebase API key is not configured.")
            if not email:
                raise AuthenticationError("Invalid email/mobile or password.")
            token = self._firebase.sign_in_with_password(
                email=email, password=payload.password
            )
            if record is None:
                # Rehydrate profile from DB or Firebase login
                record = StoredCustomerRecord(
                    customer_id=str(uuid.uuid4()),
                    full_name=token.display_name or email.split("@")[0].title(),
                    email=email,
                    mobile="9000000000",
                    role="CUSTOMER",
                    masked_pan="ABCDE****F",
                    encrypted_pan="",
                    password_hash="",
                    pin_code="411013",
                    city="Pune",
                    date_of_birth=__import__("datetime").date(1991, 3, 14),
                    kyc_status="VERIFIED",
                    mobile_verified=True,
                    firebase_uid=token.local_id,
                )
                record = self.customer_repo.save(record)

            return AuthResult(
                success=True,
                message=f"Welcome back, {record.full_name}!",
                customer=record.to_profile(),
                id_token=token.id_token,
                refresh_token=token.refresh_token,
                auth_provider="firebase",
            )

        # local_demo mode
        if record is None or not record.password_hash:
            raise AuthenticationError("Invalid email/mobile or password.")
        try:
            self._hasher.verify(record.password_hash, payload.password)
        except VerifyMismatchError as exc:
            raise AuthenticationError("Invalid email/mobile or password.") from exc

        return AuthResult(
            success=True,
            message=f"Welcome back, {record.full_name}!",
            customer=record.to_profile(),
            id_token=f"local-token-{secrets.token_urlsafe(16)}",
            refresh_token=f"local-refresh-{secrets.token_urlsafe(16)}",
            auth_provider="local_demo",
        )

    def request_password_reset(self, email: str) -> str:
        cleaned = email.strip().lower()
        if not cleaned or "@" not in cleaned:
            raise AuthenticationError("Please enter a valid email address.")
        if self.settings.auth_mode == "firebase":
            if self._firebase is None:
                raise AuthConfigurationError("Firebase API key is not configured.")
            self._firebase.send_password_reset_email(email=cleaned)
            return f"Password reset email requested for {cleaned}."
        return f"Password reset simulated for {cleaned} (local_demo mode)."

    def verify_or_refresh_session(
        self, *, id_token: str | None, refresh_token: str | None
    ) -> tuple[CustomerProfile | None, str | None, str | None]:
        if not id_token:
            return None, None, None

        if id_token.startswith("local-token-") or self.settings.auth_mode == "local_demo":
            return self._current_profile_from_state(), id_token, refresh_token

        if self._firebase is None:
            raise AuthProviderUnavailableError("Firebase client is not configured.")

        try:
            user_info = self._firebase.lookup_user(id_token)
            email = str(user_info.get("email", "")).lower()
            rec = self.customer_repo.get_by_email(email) if email else None
            if rec is None:
                return self._current_profile_from_state(), id_token, refresh_token
            return rec.to_profile(), id_token, refresh_token
        except AuthenticationError:
            if not refresh_token:
                return None, None, None
            try:
                refreshed = self._firebase.refresh_token(refresh_token)
                user_info = self._firebase.lookup_user(refreshed.id_token)
                email = str(user_info.get("email", "")).lower()
                rec = self.customer_repo.get_by_email(email) if email else None
                profile = rec.to_profile() if rec else self._current_profile_from_state()
                return profile, refreshed.id_token, refreshed.refresh_token
            except AuthenticationError:
                return None, None, None

    @staticmethod
    def _current_profile_from_state() -> CustomerProfile | None:
        try:
            import streamlit as st

            raw = st.session_state.get("customer_profile")
            if raw:
                return CustomerProfile.model_validate(raw)
        except Exception:
            pass
        return None
