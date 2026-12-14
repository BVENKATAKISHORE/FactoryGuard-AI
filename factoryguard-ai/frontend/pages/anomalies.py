import pandas as pd
import plotly.express as px
import streamlit as st

from frontend.api_client import request_json
from frontend.components import page_header, show_table


def render(token: str) -> None:
    page_header(
        "Anomaly detection",
        "Unusual sensor/process observations relative to the generated baseline.",
    )
    anomalies = request_json("GET", "/anomalies", token)
    frame = pd.DataFrame(anomalies)
    if frame.empty:
        st.info("No anomaly scores are available.")
        return
    st.caption("An anomaly indicates unusual readings, not a confirmed fault.")
    st.plotly_chart(
        px.bar(
            frame,
            x="machine_id",
            y="anomaly_score",
            color="is_anomaly",
            hover_data=["temperature_c", "vibration_mm_s", "scrap_rate", "evidence"],
            title="Relative anomaly severity",
            range_y=[0, 100],
            color_discrete_map={True: "#c3424b", False: "#2875d2"},
        ),
        use_container_width=True,
    )
    show_table(frame)


if __name__ == "__main__":
    st.switch_page("app.py")
