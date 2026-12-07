from __future__ import annotations

from datetime import date

import streamlit as st

from utils.backend import ensure_repo_packages, require_verified_customer

ensure_repo_packages()

from backend.services.claims_service import (
    REQUIRED_CASHLESS_DOCS,
    list_customer_claims,
    submit_claim,
)
from backend.services.policy_service import list_customer_policies
from components.sidebar import render_sidebar
from utils.session import initialize_session

initialize_session()
render_sidebar()

st.title("🩺 Claims & Tracker")
profile = require_verified_customer()

policies = [p for p in list_customer_policies(profile.customer_id) if p["status"] == "ACTIVE"]

with st.expander("Raise a New Claim", expanded=True):
    if not policies:
        st.info("You need an active policy to raise a claim.")
    else:
        with st.form("claim_form"):
            pol_map = {p["policy_number"]: p for p in policies}
            sel_pol_no = st.selectbox("Select Policy", options=list(pol_map.keys()))
            sel_pol = pol_map[sel_pol_no]
            mem_map = {f"{m['full_name']} ({m['relationship']})": m["id"] for m in sel_pol["members"]}
            sel_mem_label = st.selectbox("Insured Member", options=list(mem_map.keys()))
            hospital = st.text_input("Hospital Name", value="Sunrise Care Hospital, Pune")
            admission_dt = st.date_input("Admission Date", value=date.today())
            claim_type = st.selectbox("Claim Mode", options=["CASHLESS", "REIMBURSEMENT"])
            estimate = st.number_input("Estimated Amount (INR)", min_value=500, max_value=5_000_000, value=125_000)
            docs = st.multiselect(
                "Documents Uploaded",
                options=REQUIRED_CASHLESS_DOCS,
                default=["Health Card / ID", "Doctor's Advice", "Cost Estimate"],
            )
            submit_btn = st.form_submit_button("Submit Claim", type="primary")

        if submit_btn:
            try:
                res = submit_claim(
                    customer_id=profile.customer_id,
                    policy_id=sel_pol["policy_id"],
                    policy_member_id=mem_map[sel_mem_label],
                    hospital_name=hospital,
                    admission_date=admission_dt,
                    claim_type=claim_type,
                    estimated_amount=int(estimate),
                    uploaded_doc_types=docs,
                )
                st.success(f"Claim `{res['claim_number']}` submitted (Status: `{res['status']}`).")
                for note in res["eligibility_notes"]:
                    st.info(note)
                if res["missing_documents"]:
                    st.warning("Documents still due: " + ", ".join(res["missing_documents"]))
            except Exception as exc:
                st.error(str(exc))

st.divider()
st.subheader("My Claims Tracker")
claims = list_customer_claims(profile.customer_id)
if not claims:
    st.info("No claims submitted yet.")
else:
    for cl in claims:
        with st.container(border=True):
            st.markdown(
                f"**{cl['claim_number']}** | Policy `{cl['policy_number']}` | "
                f"{cl['hospital_name']} | Estimate: **₹{cl['estimated_amount']:,}** | Status: `{cl['status']}`"
            )
            st.write("Received documents: " + (", ".join(cl["received_documents"]) or "None"))
            if cl["due_documents"]:
                st.warning("Due documents: " + ", ".join(cl["due_documents"]))
            for step in cl["tracker"]:
                st.caption(f"[{step['at']}] **{step['status']}** — {step['remarks']}")
            st.caption("Claims are always decided by an authorized human Claims Officer / Senior Claims Manager.")
