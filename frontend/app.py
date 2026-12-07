import sys
from pathlib import Path

import streamlit as st

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) in sys.path:
    sys.path.remove(str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT))

from components.sidebar import render_sidebar
from utils.session import initialize_session

st.set_page_config(
    page_title="SecureShield | Health Insurance",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded",
)

initialize_session()


def render_home():
    """Render the SecureShield landing page."""
    render_sidebar()

    st.markdown(
        """
        <style>
            .block-container {
                padding-top: 2rem;
                padding-bottom: 2rem;
            }

            h1, h2, h3 {
                color: #17324D;
            }
        </style>
        """,
        unsafe_allow_html=True,
    )

    st.title("🛡️ SecureShield")
    st.subheader("Health insurance made simpler.")

    st.write(
        """
        Compare health insurance plans, understand your premium,
        manage your policies, and track your claims from one place.
        """
    )

    st.divider()

    col1, col2, col3 = st.columns(3)

    with col1:
        st.metric("Available Plans", "4")

    with col2:
        st.metric("Coverage Options", "₹5L – ₹20L")

    with col3:
        st.metric("Online Discount", "5%")

    st.markdown("### Get started")

    left, right = st.columns(2)

    with left:
        st.info("New to SecureShield? Create your customer account.")

        st.page_link(
            "pages/Register.py",
            label="Create Account",
            icon="📝",
            use_container_width=True,
        )

    with right:
        st.info("Already registered? Sign in to continue.")

        st.page_link(
            "pages/Login.py",
            label="Customer Login",
            icon="🔐",
            use_container_width=True,
        )

    st.caption(
        "SecureShield is a hackathon demonstration using synthetic data. "
        "It does not provide real insurance or perform real KYC."
    )


home_page = st.Page(
    render_home,
    title="Home",
    icon="🏠",
    default=True,
)

pages = {
    "General": [
        home_page,
        st.Page("pages/Plans.py", title="Insurance Plans", icon="🏥"),
    ],
    "Account": [
        st.Page("pages/Register.py", title="Register", icon="📝"),
        st.Page("pages/Login.py", title="Login", icon="🔐"),
        st.Page("pages/Dashboard.py", title="Dashboard", icon="📊"),
    ],
    "Buy Policy": [
        st.Page("pages/Quote.py", title="Get Quote", icon="🧮"),
        st.Page("pages/Proposal.py", title="Proposal & Underwriting", icon="📄"),
        st.Page("pages/Payment.py", title="Payment", icon="💳"),
    ],
    "Policies & Claims": [
        st.Page("pages/My_Policies.py", title="My Policies", icon="🛡️"),
        st.Page("pages/Claims.py", title="Claims", icon="🩺"),
    ],
    "AI Assistants": [
        st.Page("pages/AI_Advisor.py", title="AI Advisor", icon="🤖"),
        st.Page("pages/Policy_Assistant.py", title="Policy Assistant", icon="📚"),
    ],
}

pg = st.navigation(pages, position="hidden")
st.session_state["_home_page"] = home_page
pg.run()
