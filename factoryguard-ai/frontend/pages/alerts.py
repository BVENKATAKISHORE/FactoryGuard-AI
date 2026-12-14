import pandas as pd
import streamlit as st

from frontend.api_client import request_json
from frontend.components import page_header, show_table


def render(token: str, role: str) -> None:
    page_header(
        "Smart alerts and escalations",
        "Deduplicated plant signals with role-based ownership and an auditable status lifecycle.",
    )
    if role in {"ceo", "executive", "plant_manager", "supervisor", "maintenance_supervisor", "planner", "admin"}:
        if st.button("Evaluate latest factory signals", type="primary"):
            created = request_json("POST", "/alerts/evaluate", token)
            st.success(f"Created {len(created)} new alert(s); existing open alert fingerprints are deduplicated.")
    filters = st.columns(2)
    status_filter = filters[0].selectbox("Status", ["All", "OPEN", "ACKNOWLEDGED", "IN_PROGRESS", "RESOLVED"])
    severity_filter = filters[1].selectbox("Severity", ["All", "CRITICAL", "HIGH", "MEDIUM", "LOW"])
    query = []
    if status_filter != "All":
        query.append("status=" + status_filter)
    if severity_filter != "All":
        query.append("severity=" + severity_filter)
    suffix = "?" + "&".join(query) if query else ""
    alerts = request_json("GET", f"/alerts{suffix}", token)
    show_table(pd.DataFrame(alerts))
    available = [
        row for row in alerts
        if row["status"] != "RESOLVED"
        and (role in {"ceo", "executive", "plant_manager", "admin"} or row["assigned_role"] == role)
    ]
    if available:
        selected = st.selectbox(
            "Alert action",
            available,
            format_func=lambda row: f'#{row["id"]} · {row["severity"]} · {row["description"]}',
        )
        action_col, escalate_col = st.columns(2)
        action = None
        if selected["status"] == "OPEN":
            if action_col.button("Acknowledge"):
                action = "acknowledge"
        elif selected["status"] == "ACKNOWLEDGED":
            if action_col.button("Mark in progress"):
                action = "in-progress"
        if selected["status"] in {"ACKNOWLEDGED", "IN_PROGRESS"}:
            if action_col.button("Resolve"):
                action = "resolve"
        if action:
            request_json("POST", f'/alerts/{selected["id"]}/{action}', token)
            st.success(f"Alert {selected['id']} updated.")
            st.rerun()
        if role in {"ceo", "executive", "plant_manager", "admin"} and escalate_col.button("Escalate"):
            request_json("POST", f'/alerts/{selected["id"]}/escalate', token)
            st.info("Alert escalation recorded.")
            st.rerun()


if __name__ == "__main__":
    st.switch_page("app.py")
