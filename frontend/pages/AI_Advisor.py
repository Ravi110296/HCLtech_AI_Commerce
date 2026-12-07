from __future__ import annotations

import streamlit as st

from utils.backend import ensure_repo_packages

ensure_repo_packages()

from ai.advisor.advisor_service import AdvisorService
from ai.advisor.schemas import AdvisorRequest
from app.repositories.advisor_repository import (
    PostgresInteractionRepository,
    PostgresPlanCatalogueRepository,
)
from backend.services.rating_engine import PostgresPremiumCalculator
from components.sidebar import render_sidebar
from utils.session import initialize_session

initialize_session()
render_sidebar()

st.title("🤖 AI Insurance Plan Advisor")
st.write(
    "Describe your family's health insurance needs in plain language. "
    "Plans come from PostgreSQL and premiums are calculated by the SecureShield rating engine."
)


@st.cache_resource
def _get_advisor_service() -> AdvisorService:
    return AdvisorService(
        catalogue_repo=PostgresPlanCatalogueRepository(),
        premium_calculator=PostgresPremiumCalculator(),
        interaction_repo=PostgresInteractionRepository(),
    )


default_query = (
    "I'm 35 and live in Pune. My wife is 33 and our son is 6. "
    "We need INR 10 lakh cover, short waiting period as the first priority, "
    "annual budget below INR 25,000, and no maternity requirement."
)

with st.form("ai_advisor_form"):
    query = st.text_area("Describe your needs", value=default_query, height=110)
    submitted = st.form_submit_button("Recommend Plans", type="primary", use_container_width=True)

if submitted and query.strip():
    with st.spinner("Analyzing requirements, filtering catalogue, and calculating premiums..."):
        try:
            service = _get_advisor_service()
            profile = st.session_state.get("customer_profile") or {}
            res = service.recommend_plans(
                AdvisorRequest(
                    query=query.strip(),
                    customer_id=st.session_state.get("customer_id"),
                    profile_city=profile.get("city") or None,
                    profile_pin_code=profile.get("pin_code") or None,
                )
            )
            st.session_state["advisor_last_response"] = res.model_dump(mode="json")
        except Exception as exc:
            st.error(f"AI Advisor error: {exc}")

res_data = st.session_state.get("advisor_last_response")
if res_data:
    st.divider()
    st.markdown(f"**Understood requirement:** {res_data['interpretedRequirement']}")
    st.caption(
        f"Method: `{res_data['recommendationMethod']}` | "
        f"Members: `{res_data['members']}` | Cover: `{res_data['coverAmount']}` | "
        f"Budget: `{res_data['budget']}`"
    )

    if res_data.get("clarifyingQuestion"):
        st.warning(res_data["clarifyingQuestion"])

    if res_data.get("guidanceNote"):
        st.info(res_data["guidanceNote"])

    for rec in res_data.get("recommendations", []):
        with st.container(border=True):
            badge = "✅ Within Budget" if rec["withinBudget"] else "⚠️ ABOVE BUDGET"
            st.subheader(f"{rec['planName']} ({rec['insurer']}) — ₹{rec['annualPremium']:,}/yr  [{badge}]")
            st.write(rec["reason"])
            st.caption(
                f"Content Score: `{rec['contentScore']:.3f}` | "
                f"Collaborative Score: `{rec['collaborativeScore']:.3f}` | "
                f"Hybrid Score: `{rec['hybridScore']:.3f}`"
            )
            if rec.get("matchedBenefits"):
                st.write("**Matched:** " + " · ".join(rec["matchedBenefits"]))
            if rec.get("tradeOffs"):
                st.write("**Trade-offs:** " + " · ".join(rec["tradeOffs"]))

            if st.button(f"Get Quote for {rec['planName']}", key=f"adv_quote_{rec['planId']}"):
                st.session_state["selected_plan"] = {"id": rec["planName"], "name": rec["planName"]}
                st.switch_page("pages/Quote.py")

    if res_data.get("plansLeftOut"):
        st.markdown("### Plans Left Out")
        for ex in res_data["plansLeftOut"]:
            st.write(f"- **{ex['planName']}** ({ex['reasonCode']}): {ex['why']}")

    st.caption(res_data["disclaimer"])
