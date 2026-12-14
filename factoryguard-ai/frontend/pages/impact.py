import pandas as pd
import plotly.express as px
import streamlit as st

from frontend.api_client import request_json
from frontend.components import page_header, show_table


def render(token: str) -> None:
    page_header(
        "Business impact analysis",
        "Potential and probability-weighted exposure based on production, inventory, and order inputs.",
    )
    rows = request_json("GET", "/impact", token)
    frame = pd.DataFrame(rows)
    if frame.empty:
        st.info("No impact estimates are available.")
        return
    st.warning(
        "Financial inputs are generated demo order margins/penalties. Potential exposure, "
        "expected exposure, and realized losses are separate; estimates are not accounting data."
    )
    summary = st.columns(4)
    summary[0].metric("Potential exposure", f'{frame["potential_financial_exposure"].fillna(0).sum():,.0f} USD')
    summary[1].metric("Expected exposure", f'{frame["expected_financial_exposure"].fillna(0).sum():,.0f} USD')
    summary[2].metric("Orders at delivery risk", int(frame["orders_at_delivery_risk"].sum()))
    summary[3].metric("Lost units at risk", f'{frame["lost_production_units"].sum():,.0f}')
    st.plotly_chart(
        px.bar(
            frame,
            x="machine_id",
            y="expected_financial_exposure",
            color="line_id",
            hover_data=["risk_score", "estimated_downtime_hours", "orders_at_delivery_risk"],
            title="Expected financial exposure by machine",
        ),
        use_container_width=True,
    )
    show_table(frame)

    selected = st.selectbox("Recalculate a downtime scenario", frame["machine_id"].tolist())
    with st.form("impact_scenario"):
        hours = st.number_input("Assumed downtime (hours)", min_value=0.0, max_value=72.0, value=2.0, step=0.5)
        submit = st.form_submit_button("Recalculate")
    if submit:
        result = request_json(
            "POST",
            "/impact",
            token,
            json={"machine_id": selected, "estimated_downtime_hours": hours},
        )
        st.json(result)


if __name__ == "__main__":
    st.switch_page("app.py")
