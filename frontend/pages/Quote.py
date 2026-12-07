from __future__ import annotations

import uuid
from decimal import Decimal

import streamlit as st

from utils.backend import ensure_repo_packages

ensure_repo_packages()

from app.db.database import SessionLocal
from app.repositories.advisor_repository import PostgresPlanCatalogueRepository
from app.repositories.insurance_plan_repository import get_plan_by_name
from app.repositories.quote_repository import create_quote
from backend.services.rating_engine import calculate_quote_breakdown
from components.sidebar import render_sidebar
from utils.session import initialize_session, is_authenticated

initialize_session()
render_sidebar()

st.title("🧮 Get a Premium Quote")
st.write("Premiums are calculated deterministically by the SecureShield rating engine.")

try:
    plans = PostgresPlanCatalogueRepository().list_active_plans("health")
except Exception as exc:
    st.error(f"Database unavailable: {exc}")
    st.stop()

plan_names = [p.plan_name for p in plans]
preselected = st.session_state.get("selected_plan") or {}
default_idx = plan_names.index(preselected["name"]) if preselected.get("name") in plan_names else 0

with st.form("quote_form"):
    col1, col2 = st.columns(2)
    with col1:
        plan_name = st.selectbox("Select Plan", options=plan_names, index=default_idx)
        cover_label = st.selectbox("Cover Amount (Sum Insured)", options=["INR 5 Lakh", "INR 10 Lakh", "INR 20 Lakh"], index=1)
        pin_code = st.text_input("PIN Code", value="411013", max_chars=6)
    with col2:
        self_age = st.number_input("Self Age", min_value=18, max_value=65, value=35)
        include_spouse = st.checkbox("Include Spouse", value=True)
        spouse_age = st.number_input("Spouse Age", min_value=18, max_value=65, value=33, disabled=not include_spouse)
        num_children = st.selectbox("Children", options=[0, 1, 2], index=1)
        child1_age = st.number_input("Child 1 Age", min_value=1, max_value=25, value=6, disabled=num_children < 1)
        child2_age = st.number_input("Child 2 Age", min_value=1, max_value=25, value=4, disabled=num_children < 2)

    addons = st.multiselect(
        "Optional Add-ons",
        options=["Critical Illness", "Personal Accident", "OPD"],
        default=["Critical Illness", "Personal Accident"],
    )
    submitted = st.form_submit_button("Calculate Premium", type="primary", use_container_width=True)

cover_map = {"INR 5 Lakh": 500_000, "INR 10 Lakh": 1_000_000, "INR 20 Lakh": 2_000_000}

if submitted:
    ages = [int(self_age)]
    rels = ["self"]
    if include_spouse:
        ages.append(int(spouse_age))
        rels.append("spouse")
    if num_children >= 1:
        ages.append(int(child1_age))
        rels.append("child")
    if num_children >= 2:
        ages.append(int(child2_age))
        rels.append("child")

    try:
        breakdown = calculate_quote_breakdown(
            plan_identifier=plan_name,
            cover_amount=cover_map[cover_label],
            member_ages=ages,
            relationships=rels,
            addons=addons,
        )
    except ValueError as exc:
        st.error(str(exc))
    else:
        db = SessionLocal()
        try:
            plan_row = get_plan_by_name(db, plan_name)
            cust_uuid = (
                uuid.UUID(st.session_state["customer_id"])
                if is_authenticated() and st.session_state.get("customer_id")
                else None
            )
            quote_row = create_quote(
                db=db,
                plan_id=plan_row.id,
                sum_insured=Decimal(breakdown.sum_insured),
                pincode=pin_code or "411013",
                base_premium=Decimal(breakdown.base_premium),
                discount_amount=Decimal(breakdown.online_discount),
                addon_amount=Decimal(breakdown.addons_total),
                tax_amount=Decimal(breakdown.taxes),
                total_premium=Decimal(breakdown.total_payable),
                customer_id=cust_uuid,
            )
            st.session_state["quote"] = {
                "quote_id": str(quote_row.id),
                "breakdown": breakdown.model_dump(mode="json"),
                "member_ages": ages,
                "relationships": rels,
            }
            st.session_state["selected_plan"] = {"id": plan_name, "name": plan_name}
        finally:
            db.close()

quote_state = st.session_state.get("quote")
if quote_state:
    bd = quote_state["breakdown"]
    st.divider()
    st.subheader(f"Premium Breakdown — {bd['plan_name']} (₹{bd['sum_insured'] // 100_000} Lakh)")
    c1, c2, c3 = st.columns(3)
    c1.metric("Plan Premium", f"₹{bd['plan_premium']:,}")
    c2.metric("Online Discount (5%)", f"- ₹{bd['online_discount']:,}")
    c3.metric("Total Payable (1 Year)", f"₹{bd['total_payable']:,}", f"~₹{bd['monthly_equivalent']:,}/mo")

    st.table(
        [
            {"Item": "Base Premium", "Amount / Factor": f"₹{bd['base_premium']:,}"},
            {"Item": f"Family Factor ({bd['family_type']})", "Amount / Factor": f"× {bd['family_factor']:.2f}"},
            {"Item": f"Age Band Factor (Eldest {bd['eldest_age']}, {bd['age_band']})", "Amount / Factor": f"× {bd['age_factor']:.2f}"},
            {"Item": "Plan Premium (rounded half-up)", "Amount / Factor": f"₹{bd['plan_premium']:,}"},
            {"Item": "Online Discount (5%)", "Amount / Factor": f"- ₹{bd['online_discount']:,}"},
            {"Item": f"Add-ons ({', '.join(bd['selected_addons']) or 'None'})", "Amount / Factor": f"+ ₹{bd['addons_total']:,}"},
            {"Item": f"Taxes ({bd['tax_rate']*100:.0f}%)", "Amount / Factor": f"₹{bd['taxes']:,}"},
            {"Item": "Total Payable", "Amount / Factor": f"₹{bd['total_payable']:,}"},
        ]
    )
    st.page_link("pages/Proposal.py", label="Proceed to Proposal & Underwriting", icon="📄")
