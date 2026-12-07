import streamlit as st

from components.sidebar import render_sidebar
from utils.session import initialize_session

initialize_session()
render_sidebar()

st.title("🧮 Get a Premium Quote")
st.info(
    "This page is wired into navigation and will be implemented in the Quote & Premium Breakdown step."
)
