import streamlit as st

from components.sidebar import render_sidebar
from utils.session import initialize_session

initialize_session()
render_sidebar()

st.title("🤖 AI Insurance Advisor")
st.info(
    "This page is wired into navigation and will integrate with Person 3's AI Advisor module."
)
