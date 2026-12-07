from __future__ import annotations

from datetime import date

import streamlit as st
from pydantic import ValidationError

from backend.schemas.auth import RegisterRequest
from backend.services.firebase_auth_client import (
    AuthConfigurationError,
    AuthProviderUnavailableError,
    AuthServiceError,
    DuplicateAccountError,
)
from components.sidebar import render_sidebar
from utils.backend import get_auth_service, get_settings
from utils.session import initialize_session, set_authenticated_session

initialize_session()
render_sidebar()

st.title("📝 Customer Registration")
st.write("Create your SecureShield customer account (Customer role only).")

settings = get_settings()
if settings.auth_mode == "firebase" and not settings.is_firebase_configured:
    st.warning(
        "Firebase Web API Key is not configured yet. Create a `.env` file in the "
        "repository root from `.env.example` and set `FIREBASE_WEB_API_KEY` "
        "(or set `AUTH_MODE=local_demo` for offline testing)."
    )

with st.form("registration_form"):
    full_name = st.text_input("Full name")

    date_of_birth = st.date_input(
        "Date of birth",
        value=date(1995, 1, 1),
        min_value=date(1920, 1, 1),
        max_value=date.today(),
    )

    mobile = st.text_input(
        "Mobile number",
        max_chars=10,
        placeholder="10-digit mobile number",
    )

    email = st.text_input("Email address")

    pan = st.text_input(
        "PAN",
        max_chars=10,
        placeholder="ABCDE1234F",
    )

    pin_code = st.text_input(
        "PIN code",
        max_chars=6,
    )

    password = st.text_input(
        "Password",
        type="password",
    )

    confirm_password = st.text_input(
        "Confirm password",
        type="password",
    )

    consent = st.checkbox(
        "I consent to the use of my information for this demonstration."
    )

    submitted = st.form_submit_button(
        "Create Account",
        type="primary",
        use_container_width=True,
    )

if submitted:
    if password != confirm_password:
        st.error("Passwords do not match.")
    else:
        try:
            payload = RegisterRequest(
                full_name=full_name,
                date_of_birth=date_of_birth,
                mobile=mobile,
                email=email,
                pan=pan,
                pin_code=pin_code,
                password=password,
                consent=consent,
            )
            auth_service = get_auth_service()
            result = auth_service.register_customer(payload)
        except ValidationError as exc:
            for err in exc.errors():
                msg = err.get("msg", "Invalid input.")
                st.error(msg.replace("Value error, ", ""))
        except (
            AuthConfigurationError,
            DuplicateAccountError,
            AuthProviderUnavailableError,
            AuthServiceError,
        ) as exc:
            st.error(str(exc))
        else:
            st.session_state["pending_registration"] = {
                "customer_id": result.customer.customer_id,
                "full_name": result.customer.full_name,
                "masked_pan": result.customer.masked_pan,
                "simulated_otp_hint": result.simulated_otp_hint,
                "auth_provider": result.auth_provider,
                "id_token": result.id_token,
                "refresh_token": result.refresh_token,
                "kyc_verified": False,
            }
            st.success(result.message)

pending = st.session_state.get("pending_registration")
if pending:
    st.divider()
    st.subheader("Simulated OTP & KYC Verification")
    st.write(f"**Customer:** {pending['full_name']}")
    st.write(f"**Masked PAN:** `{pending['masked_pan']}`")
    st.write(f"**Auth Provider:** `{pending['auth_provider']}`")

    if not pending.get("kyc_verified"):
        st.info(
            f"Simulated Hackathon OTP: **{pending['simulated_otp_hint']}** "
            "(no real SMS or real KYC is performed)."
        )

        with st.form("otp_verification_form"):
            otp_input = st.text_input(
                "Enter 6-digit simulated OTP",
                max_chars=6,
                placeholder="6-digit OTP",
            )
            verify_clicked = st.form_submit_button(
                "Verify OTP & Complete KYC",
                type="primary",
                use_container_width=True,
            )

        if verify_clicked:
            auth_service = get_auth_service()
            otp_result = auth_service.verify_simulated_otp(
                customer_id=pending["customer_id"],
                otp_code=otp_input,
            )
            if otp_result.success and otp_result.customer:
                pending["kyc_verified"] = True
                # Preserve tokens issued during Firebase signup so user is signed in immediately.
                otp_result.id_token = pending.get("id_token")
                otp_result.refresh_token = pending.get("refresh_token")
                set_authenticated_session(otp_result)
                st.success(otp_result.message)
                st.page_link(
                    "pages/Dashboard.py",
                    label="Go to Dashboard",
                    icon="📊",
                )
            else:
                st.error(otp_result.message)
    else:
        st.success("KYC verification complete.")
        st.page_link(
            "pages/Login.py",
            label="Continue to Login",
            icon="🔐",
        )
