
import streamlit as st

from components.cards import render_plan_card
from components.sidebar import render_sidebar
from utils.session import initialize_session

initialize_session()
render_sidebar()

st.title("🏥 Insurance Plans")

st.write(
    "Compare plans and explore their key benefits."
)

plans = [
    {
        "id": "care_basic",
        "name": "Care Basic",
        "insurer": "Orion",
        "sum_insured": "₹5L, ₹10L, ₹20L",
        "room_rent": "Up to ₹5,000/day",
        "copay": "10%",
        "waiting_period": "3 years",
    },
    {
        "id": "care_plus",
        "name": "Care Plus",
        "insurer": "Orion",
        "sum_insured": "₹5L, ₹10L, ₹20L",
        "room_rent": "Single private room",
        "copay": "None",
        "waiting_period": "3 years",
    },
    {
        "id": "family_shield",
        "name": "Family Shield",
        "insurer": "Bluecrest General",
        "sum_insured": "₹5L, ₹10L, ₹20L",
        "room_rent": "Any room",
        "copay": "None",
        "waiting_period": "2 years",
    },
    {
        "id": "premier_health",
        "name": "Premier Health",
        "insurer": "Harbor Life",
        "sum_insured": "₹10L, ₹20L",
        "room_rent": "Any room",
        "copay": "None",
        "waiting_period": "1 year",
    },
]

for start in range(0, len(plans), 2):
    col1, col2 = st.columns(2)

    for column, plan in zip(
        [col1, col2],
        plans[start:start + 2],
    ):
        with column:
            render_plan_card(
                plan_name=plan["name"],
                insurer=plan["insurer"],
                sum_insured=plan["sum_insured"],
                room_rent=plan["room_rent"],
                copay=plan["copay"],
                waiting_period=plan["waiting_period"],
            )

            if st.button(
                f"Select {plan['name']}",
                key=f"select_{plan['id']}",
                use_container_width=True,
            ):
                st.session_state["selected_plan"] = plan

                st.success(
                    f"{plan['name']} selected."
                )

                st.info(
                    "The quote and premium calculation "
                    "will be connected in the next phase."
                )

                st.page_link(
                    "pages/Quote.py",
                    label="Proceed to Quote",
                    icon="🧮",
                )

st.caption(
    "Plan information is synthetic demonstration data. "
    "The final application will load plans from PostgreSQL."
)
