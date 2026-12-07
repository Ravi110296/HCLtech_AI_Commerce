from __future__ import annotations

import streamlit as st

from components.cards import render_metric_card
from components.sidebar import render_sidebar
from utils.backend import get_auth_service
from utils.session import initialize_session, is_authenticated, logout

initialize_session()
render_sidebar()

st.title("📊 Customer Dashboard")

if not is_authenticated():
    st.warning("Please log in to view your dashboard.")

    st.page_link(
        "pages/Login.py",
        label="Go to Login",
        icon="🔐",
    )

    st.stop()

# Verify active token through backend AuthService (never rely only on UI state).
auth_service = get_auth_service()
verified_profile = auth_service.verify_session(st.session_state.get("id_token"))
if not verified_profile:
    logout()
    st.warning("Your session has expired or could not be verified. Please log in again.")
    st.page_link("pages/Login.py", label="Go to Login", icon="🔐")
    st.stop()

st.session_state["customer_profile"] = verified_profile.model_dump(mode="json")

st.subheader(f"Welcome, {verified_profile.full_name}!")

st.write("Manage your insurance journey from your dashboard.")

with st.container(border=True):
    info_col1, info_col2, info_col3, info_col4 = st.columns(4)
    info_col1.markdown(f"**Role:** `{verified_profile.role}`")
    info_col2.markdown(f"**Masked PAN:** `{verified_profile.masked_pan}`")
    info_col3.markdown(f"**KYC Status:** `{verified_profile.kyc_status}`")
    info_col4.markdown(
        f"**Auth Provider:** `{st.session_state.get('auth_provider', 'firebase')}`"
    )

col1, col2, col3 = st.columns(3)

with col1:
    render_metric_card(
        "Active Policies",
        "0",
        "Policies currently active",
    )

with col2:
    render_metric_card(
        "Open Claims",
        "0",
        "Claims awaiting resolution",
    )

with col3:
    render_metric_card(
        "Saved Quotes",
        "0",
        "Quotes available for review",
    )

st.divider()

st.markdown("### Quick Actions")

col1, col2 = st.columns(2)

with col1:
    st.page_link(
        "pages/Plans.py",
        label="Explore Insurance Plans",
        icon="🏥",
        use_container_width=True,
    )

with col2:
    st.info(
        "Your policies and claims will appear here "
        "after backend integration."
    )

st.divider()

if st.button("Logout"):
    logout()
    home_page = st.session_state.get("_home_page")
    if home_page is not None:
        st.switch_page(home_page)
    else:
        st.rerun()
