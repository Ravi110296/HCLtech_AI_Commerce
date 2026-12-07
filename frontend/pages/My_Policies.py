from __future__ import annotations

import streamlit as st

from utils.backend import ensure_repo_packages, require_verified_customer

ensure_repo_packages()

from backend.services.policy_service import (
    cancel_policy_within_freelook,
    list_customer_policies,
)
from components.sidebar import render_sidebar
from utils.session import initialize_session

initialize_session()
render_sidebar()

st.title("🛡️ My Policies")
profile = require_verified_customer()

policies = list_customer_policies(profile.customer_id)
if not policies:
    st.info("You do not hold any issued policies yet.")
    st.page_link("pages/Plans.py", label="Explore Insurance Plans", icon="🏥")
    st.stop()

for pol in policies:
    with st.container(border=True):
        c1, c2, c3, c4 = st.columns(4)
        c1.markdown(f"**Policy No:** `{pol['policy_number']}`")
        c2.markdown(f"**Cover:** ₹{pol['sum_insured']:,}")
        c3.markdown(f"**Premium:** ₹{pol['premium_amount']:,}")
        c4.markdown(f"**Status:** `{pol['status']}`")

        st.write(
            f"Period: **{pol['start_date']}** to **{pol['end_date']}** | "
            f"Free-look ends: **{pol['free_look_end_date']}**"
        )
        st.write(
            "Insured Members: "
            + ", ".join(f"{m['full_name']} ({m['relationship']})" for m in pol["members"])
        )

        if pol["status"] == "ACTIVE":
            if st.button(
                f"Cancel within Free-Look ({pol['policy_number']})",
                key=f"cancel_{pol['policy_id']}",
            ):
                try:
                    res = cancel_policy_within_freelook(
                        customer_id=profile.customer_id,
                        policy_id=pol["policy_id"],
                    )
                    st.warning(
                        f"{res['reason']} Refund Amount: **₹{res['refund_amount']:,}**"
                    )
                    st.rerun()
                except Exception as exc:
                    st.error(str(exc))
