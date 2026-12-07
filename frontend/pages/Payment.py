from __future__ import annotations

import secrets

import streamlit as st

from utils.backend import ensure_repo_packages, require_verified_customer

ensure_repo_packages()

from backend.services.policy_service import process_sandbox_payment_and_issue_policy
from components.sidebar import render_sidebar
from utils.session import initialize_session

initialize_session()
render_sidebar()

st.title("💳 Sandbox Payment")
require_verified_customer()

prop_state = st.session_state.get("proposal")
quote_state = st.session_state.get("quote")
if not prop_state or not quote_state:
    st.warning("Please complete a proposal before proceeding to payment.")
    st.page_link("pages/Proposal.py", label="Go to Proposal", icon="📄")
    st.stop()

if not prop_state.get("can_proceed_to_payment"):
    st.error("Only ACCEPTED proposals can proceed to payment.")
    st.stop()

bd = quote_state["breakdown"]
prop_id = prop_state["proposal_id"]
idem_key_store = st.session_state.setdefault("payment_idem_keys", {})
if prop_id not in idem_key_store:
    idem_key_store[prop_id] = f"idem-{prop_id}-{secrets.token_hex(4)}"

st.info(
    f"Sandbox Gateway — No real money moves. Order Total: **₹{bd['total_payable']:,}** "
    f"for **{bd['plan_name']}** (Proposal `{prop_state['proposal_number']}`)."
)

with st.form("payment_form"):
    method = st.selectbox("Payment Method", options=["UPI", "Card", "Net Banking"])
    upi_id = st.text_input("Sandbox UPI ID", value="neha.kulkarni@okbank")
    simulate_fail = st.checkbox("Simulate rejected payment (test failure path)")
    ack_freelook = st.checkbox("I acknowledge the 30-day free-look period.", value=True)
    pay_btn = st.form_submit_button("Pay & Issue Policy", type="primary", use_container_width=True)

if pay_btn:
    if not ack_freelook:
        st.error("Please acknowledge the 30-day free-look period.")
    else:
        try:
            key_to_use = (
                f"fail-{secrets.token_hex(4)}"
                if simulate_fail
                else idem_key_store[prop_id]
            )
            res = process_sandbox_payment_and_issue_policy(
                proposal_id=prop_id,
                amount=int(bd["total_payable"]),
                payment_method=method,
                idempotency_key=key_to_use,
                simulate_failure=simulate_fail,
            )
            st.session_state["payment_status"] = res.model_dump(mode="json")
        except Exception as exc:
            st.error(str(exc))

pay_state = st.session_state.get("payment_status")
if pay_state:
    if pay_state["payment_status"] == "SUCCEEDED":
        st.success(
            f"{pay_state['message']} Policy Number: **{pay_state['policy_number']}** "
            f"(Free-look ends: {pay_state['free_look_end_date']})"
        )
        if pay_state.get("idempotent_replay"):
            st.info("Idempotency protected: repeated click returned existing policy without charging twice.")
        st.page_link("pages/My_Policies.py", label="Open My Policies", icon="🛡️")
    else:
        st.error(pay_state["message"])
