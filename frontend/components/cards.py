
import streamlit as st


def render_metric_card(title: str, value: str, description: str = ""):
    """Display a metric using Streamlit's native metric component."""

    st.metric(
        label=title,
        value=value,
        help=description if description else None,
    )


def render_plan_card(
    plan_name: str,
    insurer: str,
    sum_insured: str,
    room_rent: str,
    copay: str,
    waiting_period: str,
):
    """Display a reusable insurance plan card."""

    with st.container(border=True):
        st.subheader(plan_name)
        st.caption(f"Insurer: {insurer}")

        st.markdown(f"**Coverage:** {sum_insured}")

        st.write(f"Room rent: {room_rent}")
        st.write(f"Co-payment: {copay}")
        st.write(f"Waiting period: {waiting_period}")
