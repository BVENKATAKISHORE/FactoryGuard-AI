import pandas as pd
import plotly.express as px
import streamlit as st

from frontend.api_client import request_json
from frontend.components import page_header, show_table


def render(token: str) -> None:
    page_header(
        "Executive overview",
        "Plant continuity, delivery exposure, and the next management decisions.",
    )
    summary = request_json("GET", "/dashboard", token)
    risks = request_json("GET", "/risks", token)
    impacts = request_json("GET", "/impact", token)
    trends = request_json("GET", "/production/trends", token)

    metrics = st.columns(4)
    metrics[0].metric("Machines", summary["machine_count"])
    metrics[1].metric("High risk", summary["machines_at_risk"])
    metrics[2].metric("Orders at risk", summary["orders_at_risk"])
    metrics[3].metric(
        "Expected exposure",
        f'{summary["estimated_financial_exposure"]:,.0f} {impacts[0]["currency"] if impacts else ""}',
    )
    metrics = st.columns(4)
    metrics[0].metric("Healthy machines", summary["healthy_machines"])
    metrics[1].metric("Active disruptions", summary["active_disruptions"])
    metrics[2].metric("Open alerts", summary["open_alerts"])
    metrics[3].metric("Output attainment", f'{summary["average_output_attainment_pct"]:.1f}%')
    st.caption(
        f'Last operational record: {summary["latest_data_at"] or "unavailable"} · '
        "All demonstration data and estimates are synthetic."
    )

    left, right = st.columns(2)
    risk_frame = pd.DataFrame(risks)
    with left:
        if not risk_frame.empty:
            st.plotly_chart(
                px.bar(
                    risk_frame,
                    x="machine_id",
                    y="risk_score",
                    color="risk_level",
                    hover_data=["line_id", "disruption_probability", "reasons"],
                    title="Machine risk register",
                    range_y=[0, 100],
                    color_discrete_map={"low": "#27956b", "medium": "#d99b24", "high": "#c3424b"},
                ),
                use_container_width=True,
            )
    with right:
        impact_frame = pd.DataFrame(impacts)
        if not impact_frame.empty:
            impact_by_line = impact_frame.groupby("line_id", as_index=False)[
                "expected_financial_exposure"
            ].sum()
            st.plotly_chart(
                px.bar(
                    impact_by_line,
                    x="line_id",
                    y="expected_financial_exposure",
                    title="Expected exposure by line (synthetic USD)",
                    color_discrete_sequence=["#2875d2"],
                ),
                use_container_width=True,
            )
    trend_frame = pd.DataFrame(trends)
    if not trend_frame.empty:
        output_column, quality_column = st.columns(2)
        with output_column:
            st.plotly_chart(
                px.line(
                    trend_frame,
                    x="timestamp",
                    y=["actual_output", "target_output"],
                    color="line_id",
                    title="Output trend versus target",
                ),
                use_container_width=True,
            )
        with quality_column:
            st.plotly_chart(
                px.line(
                    trend_frame,
                    x="timestamp",
                    y="average_scrap_rate",
                    color="line_id",
                    title="Quality deviation trend",
                ),
                use_container_width=True,
            )
    if not risk_frame.empty:
        health_mix = risk_frame.assign(
            machine_health=risk_frame["risk_level"].map(
                {"low": "Healthy", "medium": "Watch", "high": "At risk"}
            )
        )
        st.plotly_chart(
            px.pie(
                health_mix,
                names="machine_health",
                title="Machine health distribution",
                color="machine_health",
                color_discrete_map={
                    "Healthy": "#27956b",
                    "Watch": "#d99b24",
                    "At risk": "#c3424b",
                },
            ),
            use_container_width=True,
        )
    st.subheader("Priority decisions")
    show_table(risk_frame.sort_values("risk_score", ascending=False).head(6))


if __name__ == "__main__":
    st.switch_page("app.py")
