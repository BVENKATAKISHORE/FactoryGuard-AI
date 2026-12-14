"""Executive Streamlit workspace for the FactoryGuard AI REST API."""

from html import escape

import streamlit as st

from frontend.api_client import ApiError, backend_health, login
from frontend.components import apply_theme, show_error
from frontend.pages import (
    alerts,
    anomalies,
    executive,
    factory,
    impact,
    predictions,
    recommendations,
    reports,
    simulation,
    users,
)

PAGES = {
    "Executive Overview": executive.render,
    "Factory Monitoring": factory.render,
    "AI Risk Predictions": predictions.render,
    "Anomaly Detection": anomalies.render,
    "Business Impact Analysis": impact.render,
    "AI Recommendations": recommendations.render,
    "Smart Alerts": alerts.render,
    "What-If Simulation": simulation.render,
    "Reports and Analytics": reports.render,
    "User Management": users.render,
}

NAV_SECTIONS = {
    "Overview": ("Executive Overview",),
    "Operations": (
        "Factory Monitoring",
        "AI Risk Predictions",
        "Anomaly Detection",
        "Smart Alerts",
    ),
    "Decision support": (
        "Business Impact Analysis",
        "AI Recommendations",
        "What-If Simulation",
    ),
    "Management": ("Reports and Analytics", "User Management"),
}


def _login_screen() -> None:
    st.title("FactoryGuard AI")
    st.caption("AI-enabled production disruption early warning and decision intelligence")
    with st.container(border=True):
        st.subheader("Sign in")
        with st.form("login"):
            username = st.text_input("Username")
            password = st.text_input("Password", type="password")
            submitted = st.form_submit_button("Continue", type="primary")
        if submitted:
            try:
                result = login(username, password)
            except ApiError as error:
                show_error(error)
            else:
                st.session_state["access_token"] = result["access_token"]
                st.session_state["username"] = result["username"]
                st.session_state["role"] = result["role"]
                st.rerun()
    st.caption("Use the administrator-created local demo account configured for this installation.")


def main() -> None:
    st.set_page_config(
        page_title="FactoryGuard AI",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    apply_theme()
    st.sidebar.markdown(
        '<div class="fg-brand"><div class="fg-brand-mark">FG</div>'
        '<div class="fg-brand-copy"><strong>FactoryGuard AI</strong>'
        "<small>PRODUCTION INTELLIGENCE</small></div></div>",
        unsafe_allow_html=True,
    )

    try:
        health = backend_health()
    except ApiError as error:
        st.sidebar.markdown(
            '<div class="fg-sidebar-status offline"><span class="fg-status-dot"></span>'
            "<div><strong>API OFFLINE</strong><small>Start the FastAPI service and refresh.</small></div></div>",
            unsafe_allow_html=True,
        )
        st.error(str(error))
        st.info("Start the API with `python -m uvicorn backend.main:app --reload`.")
        return

    if health["status"] == "ok":
        status_state = "online"
        status_title = "API ONLINE"
        status_detail = (
            f'{health["machine_count"]} machines · '
            f'{health["production_observation_count"]:,} observations'
        )
    else:
        status_state = "attention"
        status_title = "DATA NEEDS ATTENTION"
        status_detail = escape(
            str(health.get("data_error") or "Synthetic factory data is incomplete.")
        )
    st.sidebar.markdown(
        f'<div class="fg-sidebar-status {status_state}"><span class="fg-status-dot"></span>'
        f"<div><strong>{status_title}</strong><small>{status_detail}</small></div></div>",
        unsafe_allow_html=True,
    )

    token = st.session_state.get("access_token")
    if not token:
        _login_screen()
        return

    try:
        from frontend.api_client import request_json

        profile = request_json("GET", "/auth/me", token)
    except ApiError as error:
        if error.status_code == 401:
            st.session_state.clear()
            st.warning("Your session expired. Please sign in again.")
            st.rerun()
            return
        show_error(error)
        return

    st.session_state["username"] = profile["username"]
    st.session_state["role"] = profile["role"]
    st.sidebar.caption(f'{profile["username"]} · {profile["role"].replace("_", " ").title()}')
    selected_page = st.session_state.get("current_page", "Executive Overview")
    if selected_page not in PAGES:
        selected_page = "Executive Overview"
    for section, page_names in NAV_SECTIONS.items():
        st.sidebar.markdown(
            f'<div class="fg-nav-heading">{section}</div>',
            unsafe_allow_html=True,
        )
        for page_name in page_names:
            button_type = "primary" if page_name == selected_page else "secondary"
            if st.sidebar.button(
                page_name,
                key=f"navigation-{page_name}",
                type=button_type,
                use_container_width=True,
            ) and page_name != selected_page:
                st.session_state["current_page"] = page_name
                st.rerun()
    st.sidebar.caption(f"Currently viewing · {selected_page}")
    st.sidebar.divider()
    st.sidebar.caption("Decision support only · no machine-control actions")
    if st.sidebar.button("Sign out", use_container_width=True):
        st.session_state.clear()
        st.rerun()

    try:
        renderer = PAGES[selected_page]
        if selected_page in {"AI Recommendations", "Smart Alerts", "Factory Monitoring"}:
            renderer(token, profile["role"])
        elif selected_page in {"What-If Simulation", "User Management"}:
            renderer(token, profile["role"])
        else:
            renderer(token)
    except ApiError as error:
        show_error(error)


if __name__ == "__main__":
    main()
