from __future__ import annotations

import streamlit as st


def initialize_session() -> None:
    """Initialize default frontend session values."""
    defaults = {
        "authenticated": False,
        "customer_id": None,
        "customer_name": None,
        "customer_role": None,
        "customer_profile": None,
        "id_token": None,
        "refresh_token": None,
        "auth_provider": None,
        "pending_registration": None,
        "selected_plan": None,
        "quote": None,
        "proposal": None,
        "payment_status": None,
    }

    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def is_authenticated() -> bool:
    """Return the current session authentication state."""
    return bool(
        st.session_state.get("authenticated", False)
        and st.session_state.get("customer_id")
        and st.session_state.get("id_token")
    )


def set_authenticated_session(auth_result) -> None:
    """Populate Streamlit session state from a verified backend AuthResult."""
    customer = auth_result.customer
    if not customer:
        return

    st.session_state["authenticated"] = True
    st.session_state["customer_id"] = customer.customer_id
    st.session_state["customer_name"] = customer.full_name
    st.session_state["customer_role"] = customer.role
    st.session_state["customer_profile"] = customer.model_dump(mode="json")
    st.session_state["id_token"] = auth_result.id_token
    st.session_state["refresh_token"] = auth_result.refresh_token
    st.session_state["auth_provider"] = auth_result.auth_provider
    st.session_state["pending_registration"] = None


def logout() -> None:
    """Clear the current authenticated customer session."""
    st.session_state["authenticated"] = False
    st.session_state["customer_id"] = None
    st.session_state["customer_name"] = None
    st.session_state["customer_role"] = None
    st.session_state["customer_profile"] = None
    st.session_state["id_token"] = None
    st.session_state["refresh_token"] = None
    st.session_state["auth_provider"] = None
    st.session_state["pending_registration"] = None
    st.session_state["selected_plan"] = None
    st.session_state["quote"] = None
    st.session_state["proposal"] = None
    st.session_state["payment_status"] = None
