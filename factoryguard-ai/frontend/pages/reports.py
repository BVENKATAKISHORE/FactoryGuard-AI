from io import StringIO

import pandas as pd
import streamlit as st

from frontend.api_client import request_csv, request_json
from frontend.components import page_header, show_table


def render(token: str) -> None:
    page_header(
        "Reports and analytics",
        "Downloadable, timestamped CSV reports backed by operational records and decision history.",
    )
    report_types = request_json("GET", "/reports/types", token)
    selected = st.selectbox("Report", report_types)
    if st.button("Prepare CSV report", type="primary"):
        content, filename = request_csv(f"/reports?report_type={selected}", token)
        st.session_state["report_download"] = (content, filename)
    report = st.session_state.get("report_download")
    if report:
        content, filename = report
        st.download_button(
            "Download report",
            data=content,
            file_name=filename,
            mime="text/csv",
        )
        st.caption("Report rows include UTC generation timestamp and synthetic-data provenance.")
        try:
            show_table(pd.read_csv(StringIO(content)), height=400)
        except (ValueError, pd.errors.EmptyDataError):
            st.info("The selected report currently contains no rows.")
    with st.expander("ML evaluation report"):
        st.json(request_json("GET", "/reports/model-evaluation", token))


if __name__ == "__main__":
    st.switch_page("app.py")
