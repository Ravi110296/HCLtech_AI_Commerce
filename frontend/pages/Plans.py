from __future__ import annotations

import pandas as pd
import streamlit as st

from utils.backend import ensure_repo_packages

ensure_repo_packages()

from app.repositories.advisor_repository import PostgresPlanCatalogueRepository
from components.cards import render_plan_card
from components.sidebar import render_sidebar
from utils.session import initialize_session

initialize_session()
render_sidebar()

st.title("🏥 Insurance Plans")
st.write("Compare SecureShield health insurance plans loaded from PostgreSQL.")

try:
    plans = PostgresPlanCatalogueRepository().list_active_plans("health")
except Exception as exc:
    st.error(f"Unable to load plans from PostgreSQL: {exc}")
    st.stop()

if not plans:
    st.warning("No active insurance plans found in the database. Run the seed script first.")
    st.stop()

for start in range(0, len(plans), 2):
    col1, col2 = st.columns(2)
    for column, plan in zip([col1, col2], plans[start : start + 2]):
        si_label = ", ".join(f"₹{s // 100_000}L" for s in plan.available_sum_insured)
        copay_label = "None" if plan.copay_pct == 0 else f"{plan.copay_pct:g}%"
        wait_label = f"{plan.ped_waiting_months // 12} year(s)"
        with column:
            render_plan_card(
                plan_name=plan.plan_name,
                insurer=plan.insurer,
                sum_insured=si_label,
                room_rent=plan.room_rent_rule,
                copay=copay_label,
                waiting_period=wait_label,
            )
            if st.button(
                f"Select {plan.plan_name}",
                key=f"select_{plan.plan_id}",
                use_container_width=True,
            ):
                st.session_state["selected_plan"] = {
                    "id": plan.plan_id,
                    "name": plan.plan_name,
                    "insurer": plan.insurer,
                }
                st.success(f"{plan.plan_name} selected.")
                st.page_link("pages/Quote.py", label="Proceed to Quote", icon="🧮")

st.divider()
st.subheader("Side-by-Side Plan Comparison (up to 3 plans)")
selected_names = st.multiselect(
    "Choose plans to compare",
    options=[p.plan_name for p in plans],
    default=[p.plan_name for p in plans[:3]],
    max_selections=3,
)

if selected_names:
    chosen = [p for p in plans if p.plan_name in selected_names]
    rows = []
    for p in chosen:
        rows.append(
            {
                "Plan": p.plan_name,
                "Insurer": p.insurer,
                "Room Rent": p.room_rent_rule,
                "Co-payment": "None" if p.copay_pct == 0 else f"{p.copay_pct:g}%",
                "PED Waiting": f"{p.ped_waiting_months} months",
                "Restoration": p.restoration,
                "Maternity": p.maternity_cover,
                "Cashless Hospitals": f"{p.cashless_hospitals:,}" if p.cashless_hospitals else "N/A",
                "Claim Settlement Ratio": f"{p.claim_settlement_ratio:g}%" if p.claim_settlement_ratio else "N/A",
            }
        )
    st.dataframe(pd.DataFrame(rows).set_index("Plan").T, use_container_width=True)
