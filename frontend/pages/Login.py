from __future__ import annotations

import streamlit as st
from pydantic import ValidationError

from components.sidebar import render_sidebar
from utils.backend import get_auth_service, get_settings
from utils.session import initialize_session, is_authenticated, set_authenticated_session

from backend.schemas.auth import LoginRequest
from backend.services.firebase_auth_client import (
    AuthConfigurationError,
    AuthenticationError,
    AuthProviderUnavailableError,
    AuthServiceError,
)

initialize_session()
render_sidebar()

st.title("🔐 Customer Login")
st.write("Sign in securely to access your SecureShield account.")

settings = get_settings()
if settings.auth_mode == "firebase" and not settings.is_firebase_configured:
    st.warning(
        "Firebase API key is not configured yet. Add `FIREBASE_API_KEY` (or "
        "`FIREBASE_WEB_API_KEY`) to `.env` in the repo root or `frontend/.env` "
        "(or set `AUTH_MODE=local_demo` for offline testing)."
    )

if is_authenticated():
    st.success(f"You are already signed in as {st.session_state.get('customer_name')}.")
    st.page_link("pages/Dashboard.py", label="Open Dashboard", icon="📊")
    st.stop()

with st.form("login_form"):
    email_or_mobile = st.text_input(
        "Email address (or registered mobile number)"
    )

    password = st.text_input(
        "Password",
        type="password",
    )

    submitted = st.form_submit_button(
        "Login",
        type="primary",
        use_container_width=True,
    )

if submitted:
    try:
        payload = LoginRequest(
            identifier=email_or_mobile,
            password=password,
        )
        auth_service = get_auth_service()
        result = auth_service.login(payload)
    except ValidationError as exc:
        for err in exc.errors():
            msg = err.get("msg", "Invalid credentials.")
            st.error(msg.replace("Value error, ", ""))
    except (
        AuthConfigurationError,
        AuthenticationError,
        AuthProviderUnavailableError,
        AuthServiceError,
    ) as exc:
        st.error(str(exc))
    else:
        set_authenticated_session(result)
        st.success(result.message)
        st.switch_page("pages/Dashboard.py")

st.divider()
with st.expander("Forgot password?"):
    with st.form("password_reset_form"):
        reset_email = st.text_input("Registered email address")
        reset_submitted = st.form_submit_button("Send Password Reset Email")

    if reset_submitted:
        try:
            msg = get_auth_service().request_password_reset(reset_email)
        except (
            AuthConfigurationError,
            AuthenticationError,
            AuthProviderUnavailableError,
            AuthServiceError,
        ) as exc:
            st.error(str(exc))
        else:
            st.success(msg)

st.page_link("pages/Register.py", label="New customer? Create an account", icon="📝")
st.caption(
    "Authentication is handled by the backend AuthService via Firebase Auth REST API. "
    "No plaintext passwords are stored."
)
