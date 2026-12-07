from __future__ import annotations

from datetime import date

import streamlit as st

from utils.backend import ensure_repo_packages, require_verified_customer

ensure_repo_packages()

from backend.services.underwriting_service import (
    ProposalMemberInput,
    ProposalSubmission,
    submit_proposal,
)
from components.sidebar import render_sidebar
from utils.session import initialize_session

initialize_session()
render_sidebar()

st.title("📄 Proposal & Underwriting")
profile = require_verified_customer()

quote_state = st.session_state.get("quote")
if not quote_state:
    st.warning("Please calculate a quote first before completing a proposal.")
    st.page_link("pages/Quote.py", label="Go to Get Quote", icon="🧮")
    st.stop()

bd = quote_state["breakdown"]
ages = quote_state["member_ages"]
rels = quote_state["relationships"]

st.info(
    f"Selected Plan: **{bd['plan_name']}** | Cover: **₹{bd['sum_insured']:,}** | "
    f"Total Payable: **₹{bd['total_payable']:,}**"
)

with st.form("proposal_form"):
    st.subheader("Member Health Declarations")
    member_inputs: list[ProposalMemberInput] = []
    today = date.today()
    for idx, (age, rel) in enumerate(zip(ages, rels)):
        default_dob = date(today.year - age, 3, 14)
        c1, c2, c3, c4 = st.columns([2, 2, 1.5, 2.5])
        default_name = profile.full_name if idx == 0 else f"Member {idx + 1} ({rel})"
        m_name = c1.text_input("Full Name", value=default_name, key=f"pm_name_{idx}")
        m_dob = c2.date_input("Date of Birth", value=default_dob, min_value=date(1920, 1, 1), max_value=today, key=f"pm_dob_{idx}")
        has_cond = c3.checkbox("Existing condition?", key=f"pm_cond_{idx}")
        cond_text = c4.text_input("Condition & since when", placeholder="e.g. Hypertension since 2023", key=f"pm_details_{idx}")
        member_inputs.append(
            ProposalMemberInput(
                full_name=m_name,
                relationship=rel,  # type: ignore[arg-type]
                date_of_birth=m_dob,
                has_pre_existing_condition=has_cond,
                condition_details=cond_text,
            )
        )

    st.subheader("Nominee & Communication Address")
    n1, n2, n3 = st.columns(3)
    nominee_name = n1.text_input("Nominee Name", value="Aditya Kulkarni")
    nominee_rel = n2.text_input("Nominee Relationship", value="Spouse")
    nominee_share = n3.number_input("Nominee Share (%)", min_value=1, max_value=100, value=100)
    address = st.text_input("Communication Address", value="Kothrud, Pune 411013")

    truth_decl = st.checkbox("I declare that the information provided is true and complete.")
    wording_ack = st.checkbox("I confirm I have read the policy wording, exclusions, and waiting periods.")

    submitted = st.form_submit_button("Run Underwriting & Submit Proposal", type="primary", use_container_width=True)

if submitted:
    try:
        outcome = submit_proposal(
            ProposalSubmission(
                customer_id=profile.customer_id,
                quote_id=quote_state["quote_id"],
                plan_id=bd["plan_id"],
                sum_insured=bd["sum_insured"],
                members=member_inputs,
                nominee_name=nominee_name,
                nominee_relationship=nominee_rel,
                nominee_share=float(nominee_share),
                address=address,
                truth_declaration=truth_decl,
                wording_acknowledged=wording_ack,
            )
        )
        st.session_state["proposal"] = outcome.model_dump(mode="json")
    except Exception as exc:
        st.error(str(exc))

prop_state = st.session_state.get("proposal")
if prop_state:
    st.divider()
    decision = prop_state["decision"]
    if decision == "ACCEPTED":
        st.success(f"Underwriting Result: **ACCEPTED** (Proposal `{prop_state['proposal_number']}`)")
    elif decision == "REFERRED":
        st.warning(f"Underwriting Result: **REFERRED** to Underwriter (Proposal `{prop_state['proposal_number']}`)")
    else:
        st.error(f"Underwriting Result: **DECLINED** (Proposal `{prop_state['proposal_number']}`)")

    for reason in prop_state["reasons"]:
        st.write(f"- {reason}")

    if prop_state["can_proceed_to_payment"]:
        st.page_link("pages/Payment.py", label="Proceed to Payment", icon="💳")
    else:
        st.info("Referred or declined proposals cannot proceed to payment.")
