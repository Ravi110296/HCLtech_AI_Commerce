import streamlit as st

from utils.session import is_authenticated, logout


def render_sidebar():
    """Render the common SecureShield sidebar."""

    with st.sidebar:
        st.title("🛡️ SecureShield")
        st.caption("Health Insurance Marketplace")

        if is_authenticated():
            customer_name = st.session_state.get("customer_name") or "Customer"
            st.success(f"Signed in as {customer_name}")
        else:
            st.info("Guest session")

        st.divider()

        st.markdown("### Navigation")

        home_page = st.session_state.get("_home_page")
        if home_page is not None:
            st.page_link(home_page, label="Home", icon="🏠")

        st.page_link("pages/Register.py", label="Register", icon="📝")
        st.page_link("pages/Login.py", label="Login", icon="🔐")
        st.page_link("pages/Dashboard.py", label="Dashboard", icon="📊")
        st.page_link("pages/Plans.py", label="Insurance Plans", icon="🏥")

        st.markdown("### Purchase & Policy")
        st.page_link("pages/Quote.py", label="Get Quote", icon="🧮")
        st.page_link("pages/Proposal.py", label="Proposal", icon="📄")
        st.page_link("pages/Payment.py", label="Payment", icon="💳")
        st.page_link("pages/My_Policies.py", label="My Policies", icon="🛡️")
        st.page_link("pages/Claims.py", label="Claims", icon="🩺")

        st.markdown("### AI Assistants")
        st.page_link("pages/AI_Advisor.py", label="AI Advisor", icon="🤖")
        st.page_link("pages/Policy_Assistant.py", label="Policy Assistant", icon="📚")

        if is_authenticated():
            st.divider()
            if st.button("Logout", key="sidebar_logout", use_container_width=True):
                logout()
                if home_page is not None:
                    st.switch_page(home_page)
                else:
                    st.rerun()

        st.divider()
        st.caption("Demo application — synthetic data only")
