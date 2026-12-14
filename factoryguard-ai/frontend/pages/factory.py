import pandas as pd
import plotly.express as px
import streamlit as st

from frontend.api_client import request_json
from frontend.components import page_header, show_table


def render(token: str, role: str = "") -> None:
    page_header(
        "Factory monitoring",
        "Live machine, line, production, maintenance, quality, and material signals.",
    )
    rows = request_json("GET", "/machines", token)
    frame = pd.DataFrame(rows)
    if frame.empty:
        st.info("No machine records are available.")
        return
    columns = st.columns(3)
    lines = ["All lines"] + sorted(frame["line_id"].dropna().unique().tolist())
    line = columns[0].selectbox("Production line", lines)
    risk = columns[1].selectbox("Risk", ["All", "high", "medium", "low"])
    search = columns[2].text_input("Find machine")
    filtered = frame.copy()
    if line != "All lines":
        filtered = filtered.loc[filtered["line_id"] == line]
    if risk != "All":
        filtered = filtered.loc[filtered["risk_level"] == risk]
    if search.strip():
        filtered = filtered.loc[
            filtered["machine_id"].str.contains(search.strip(), case=False, na=False)
        ]
    show_table(filtered)
    if not filtered.empty:
        st.plotly_chart(
            px.scatter(
                filtered,
                x="temperature_c",
                y="vibration_mm_s",
                size="downtime_minutes",
                color="risk_level",
                hover_name="machine_id",
                hover_data=["line_id", "scrap_rate", "available_quantity", "state"],
                title="Equipment condition and risk",
            ),
            use_container_width=True,
        )
        selected = st.selectbox("Machine detail", filtered["machine_id"].tolist())
        detail = request_json("GET", f"/machines/{selected}", token)
        with st.expander(f"Latest condition — {selected}", expanded=False):
            st.json(detail)
    trends = request_json("GET", "/production/trends", token)
    trend_frame = pd.DataFrame(trends)
    if not trend_frame.empty:
        st.plotly_chart(
            px.line(
                trend_frame,
                x="timestamp",
                y="downtime_minutes",
                color="line_id",
                title="Downtime trend by line",
            ),
            use_container_width=True,
        )
    with st.expander("Maintenance work orders", expanded=False):
        maintenance = request_json("GET", "/maintenance", token)
        maintenance_frame = pd.DataFrame(maintenance)
        show_table(maintenance_frame)
        if role in {"maintenance_supervisor", "maintenance", "plant_manager"} and not maintenance_frame.empty:
            maintenance_id = st.selectbox(
                "Work order",
                maintenance_frame["maintenance_id"].tolist(),
            )
            work_order_status = st.selectbox(
                "Update status",
                ["scheduled", "in_progress", "completed"],
                key="maintenance_status",
            )
            if st.button("Save maintenance status", type="primary"):
                updated = request_json(
                    "PATCH",
                    f"/maintenance/{maintenance_id}",
                    token,
                    json={"work_order_status": work_order_status},
                )
                st.success(
                    f'{updated["maintenance_id"]} is now {updated["work_order_status"]}.'
                )


if __name__ == "__main__":
    st.switch_page("app.py")
