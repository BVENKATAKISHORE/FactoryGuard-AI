import pandas as pd
import streamlit as st

from frontend.api_client import request_json
from frontend.components import page_header, show_table


def render(token: str, role: str) -> None:
    page_header(
        "AI recommendations",
        "Operational actions with supporting evidence, unconfirmed root-cause hypotheses, ownership, and approvals.",
    )
    if role in {"ceo", "executive", "plant_manager", "planner", "admin"}:
        if st.button("Generate recommendations", type="primary"):
            results = request_json("POST", "/recommendations", token)
            st.success(f"Generated and saved {len(results)} recommendations.")
    results = request_json("GET", "/recommendations", token)
    frame = pd.DataFrame(results)
    show_table(frame)
    actionable = [
        item for item in results
        if item.get("id") is not None
        and item.get("approval_required")
        and item.get("approval_status") == "PENDING"
    ]
    if actionable and role in {"ceo", "executive", "plant_manager", "admin"}:
        st.subheader("Management approval")
        selected = st.selectbox(
            "Recommendation",
            actionable,
            format_func=lambda item: (
                f'#{item["id"]} · {item["machine_id"]} · {item["priority"]} · {item["action"]}'
            ),
        )
        comment = st.text_input("Decision note")
        approve, reject = st.columns(2)
        if approve.button("Approve selected action"):
            request_json(
                "POST",
                f'/recommendations/{selected["id"]}/decision',
                token,
                json={"approval_status": "APPROVED", "comment": comment},
            )
            st.success("Approval recorded. The system does not execute the action.")
            st.rerun()
        if reject.button("Reject selected action"):
            request_json(
                "POST",
                f'/recommendations/{selected["id"]}/decision',
                token,
                json={"approval_status": "REJECTED", "comment": comment},
            )
            st.info("Rejection recorded.")
            st.rerun()


if __name__ == "__main__":
    st.switch_page("app.py")
