import pandas as pd
import plotly.express as px
import streamlit as st

from frontend.api_client import request_json
from frontend.components import page_header, show_table


def render(token: str) -> None:
    page_header(
        "AI risk predictions",
        "Chronological Random Forest scoring, separate operational risk, and disclosed evidence.",
    )
    if st.button("Run prediction and save snapshot", type="primary"):
        results = request_json("POST", "/predict", token)
        st.success(f"Saved prediction snapshots for {len(results)} machines.")
    risks = request_json("GET", "/risks", token)
    frame = pd.DataFrame(risks)
    st.warning(
        "Disruption likelihood is learned from synthetic labels. It is not calibrated "
        "for a real plant; operational risk is a separate weighted decision score."
    )
    if not frame.empty:
        st.plotly_chart(
            px.bar(
                frame,
                x="machine_id",
                y="disruption_probability",
                color="risk_level",
                hover_data=["risk_score", "risk_severity", "reasons"],
                title="Estimated next-shift disruption likelihood",
                range_y=[0, 1],
            ),
            use_container_width=True,
        )
        show_table(frame)
        selected = st.selectbox("Evidence detail", frame["machine_id"].tolist())
        assessment = next(item for item in risks if item["machine_id"] == selected)
        st.json(assessment["contributing_factors"])

    st.subheader("Chronological synthetic holdout evaluation")
    evaluation = request_json("GET", "/model/evaluation", token)
    if evaluation.get("available") is False:
        st.info(evaluation["message"])
    else:
        metric_columns = st.columns(5)
        for column, metric in zip(
            metric_columns, ["accuracy", "precision", "recall", "f1", "roc_auc"]
        ):
            value = evaluation.get(metric)
            column.metric(metric.replace("_", " ").title(), "N/A" if value is None else f"{value:.3f}")
        st.caption(
            f'{evaluation["evaluation_type"]} · train {evaluation["train_rows"]} rows · '
            f'test {evaluation["test_rows"]} rows · synthetic data only.'
        )
        st.write("Confusion matrix (actual rows 0/1, predicted columns 0/1)")
        show_table(pd.DataFrame(evaluation["confusion_matrix"], columns=["predicted 0", "predicted 1"]))


if __name__ == "__main__":
    st.switch_page("app.py")
