import streamlit as st

from components.sidebar import render_sidebar
from utils.backend import require_verified_customer
from utils.session import initialize_session

initialize_session()
render_sidebar()

st.title("📄 Proposal & Underwriting")
require_verified_customer()

st.info(
    "This page is wired into navigation and will be implemented in the Proposal & Underwriting step."
)
