import pandas as pd
import plotly.express as px
import streamlit as st

from frontend.api_client import request_json
from frontend.components import page_header, show_table


def render(token: str, role: str) -> None:
    page_header(
        "What-if simulation",
        "Compare no intervention, maintenance, rescheduling, and available alternative capacity.",
    )
    if role not in {"ceo", "executive", "plant_manager", "planner", "admin"}:
        st.warning("Your role can view analyses but cannot create management simulations.")
        return
    risks = request_json("GET", "/risks", token)
    if not risks:
        st.info("No machine risk assessments are available.")
        return
    with st.form("simulation"):
        machine_id = st.selectbox("Machine", [item["machine_id"] for item in risks])
        disruption = st.selectbox(
            "Scenario",
            ["current_risk", "machine_failure"],
            format_func=lambda value: {
                "current_risk": "Current risk profile",
                "machine_failure": "Machine failure / 8-hour outage",
            }[value],
        )
        submitted = st.form_submit_button("Compare scenarios", type="primary")
    if submitted:
        result = request_json(
            "POST",
            "/simulate",
            token,
            json={"machine_id": machine_id, "disruption_type": disruption},
        )
        st.session_state["latest_simulation"] = result
    result = st.session_state.get("latest_simulation")
    if result:
        st.success(f'Best modelled feasible outcome: {result["recommended_scenario"]}')
        frame = pd.DataFrame(result["scenarios"])
        st.plotly_chart(
            px.bar(
                frame,
                x="scenario_name",
                y="expected_financial_exposure",
                color="feasible",
                hover_data=["risk_score", "estimated_downtime_hours", "delivery_orders_at_risk"],
                title="Expected exposure by intervention scenario (synthetic USD)",
                color_discrete_map={True: "#2875d2", False: "#a8b2c1"},
            ),
            use_container_width=True,
        )
        show_table(frame)
        st.warning(result["decision_note"])


if __name__ == "__main__":
    st.switch_page("app.py")
