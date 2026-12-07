import streamlit as st

from components.sidebar import render_sidebar
from utils.session import initialize_session, is_authenticated

initialize_session()
render_sidebar()

st.title("💳 Simulated Payment")

if not is_authenticated():
    st.warning("Please log in to complete payment.")
    st.page_link("pages/Login.py", label="Go to Login", icon="🔐")
    st.stop()

st.info(
    "This page is wired into navigation and will be implemented in the Payment Simulation step."
)
