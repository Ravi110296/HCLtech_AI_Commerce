from __future__ import annotations

import uuid

import streamlit as st

from utils.backend import ensure_repo_packages, require_verified_customer

ensure_repo_packages()

from app.db.database import SessionLocal
from app.repositories.quote_repository import get_customer_quotes
from backend.services.claims_service import list_customer_claims
from backend.services.policy_service import list_customer_policies
from components.cards import render_metric_card
from components.sidebar import render_sidebar
from utils.session import initialize_session, logout

initialize_session()
render_sidebar()

st.title("📊 Customer Dashboard")

verified_profile = require_verified_customer()
st.subheader(f"Welcome, {verified_profile.full_name}!")
st.write("Manage your insurance journey from your dashboard.")

with st.container(border=True):
    info_col1, info_col2, info_col3, info_col4 = st.columns(4)
    info_col1.markdown(f"**Role:** `{verified_profile.role}`")
    info_col2.markdown(f"**Masked PAN:** `{verified_profile.masked_pan}`")
    info_col3.markdown(f"**KYC Status:** `{verified_profile.kyc_status}`")
    info_col4.markdown(f"**Auth Provider:** `{st.session_state.get('auth_provider', 'firebase')}`")

policies = list_customer_policies(verified_profile.customer_id)
claims = list_customer_claims(verified_profile.customer_id)
saved_quotes = 0
db = SessionLocal()
try:
    saved_quotes = len(get_customer_quotes(db, uuid.UUID(verified_profile.customer_id)))
except Exception:
    saved_quotes = 0
finally:
    db.close()

active_count = sum(1 for p in policies if p["status"] == "ACTIVE")
open_claims = sum(1 for c in claims if c["status"] not in ("APPROVED", "REJECTED", "CLOSED"))

col1, col2, col3 = st.columns(3)
with col1:
    render_metric_card("Active Policies", str(active_count), "Policies currently active")
with col2:
    render_metric_card("Open Claims", str(open_claims), "Claims awaiting resolution")
with col3:
    render_metric_card("Saved Quotes", str(saved_quotes), "Quotes available for review")

st.divider()
st.markdown("### Quick Actions")
col1, col2, col3 = st.columns(3)
with col1:
    st.page_link("pages/Plans.py", label="Explore Insurance Plans", icon="🏥", use_container_width=True)
with col2:
    st.page_link("pages/AI_Advisor.py", label="Ask AI Plan Advisor", icon="🤖", use_container_width=True)
with col3:
    st.page_link("pages/Policy_Assistant.py", label="Policy Knowledge Assistant", icon="📚", use_container_width=True)

st.divider()
if st.button("Logout"):
    logout()
    home_page = st.session_state.get("_home_page")
    if home_page is not None:
        st.switch_page(home_page)
    else:
        st.rerun()
