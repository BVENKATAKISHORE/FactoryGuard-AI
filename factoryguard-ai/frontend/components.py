"""Shared enterprise styling and view helpers."""

import pandas as pd
import streamlit as st

from frontend.api_client import ApiError


def apply_theme() -> None:
    st.markdown(
        """
        <style>
        :root { --ink:#142238; --muted:#66758b; --navy:#101c2e; --blue:#2875d2; }
        .stApp { background: #f3f6fa; color: var(--ink); }
        [data-testid="stSidebar"] { background: #0d1b2b; min-width: 17rem; }
        [data-testid="stSidebarNav"] { display: none; }
        [data-testid="stSidebar"] * { color: #e8eef7; }
        [data-testid="stSidebar"] button[kind="primary"] {
            background: #1d466c !important; border: 1px solid #4476a4 !important;
            box-shadow: inset 3px 0 #5ab1ff;
            color: #fff !important; font-weight: 600;
        }
        [data-testid="stSidebar"] [data-testid="stButton"] button[kind="secondary"] {
            width: 100%; justify-content: flex-start; text-align: left;
            background: transparent !important; border: 1px solid transparent !important;
            border-radius: 8px; color: #c8d4e4 !important; font-weight: 500;
            min-height: 2.15rem; padding: .4rem .7rem; transition: background .15s ease;
        }
        [data-testid="stSidebar"] [data-testid="stButton"] button[kind="secondary"]:hover {
            background: #162b43 !important; border-color: #2a4560 !important;
            color: #fff !important;
        }
        [data-testid="stSidebar"] button[kind="primary"],
        [data-testid="stSidebar"] [data-testid="stButton"] button[kind="secondary"] {
            min-height: 2.15rem; justify-content: flex-start; text-align: left;
            border-radius: 8px; padding: .4rem .7rem;
        }
        [data-testid="stSidebar"] [data-testid="stButton"] button[kind="primary"]:hover {
            background: #25547e !important;
        }
        [data-testid="stSidebar"] .fg-nav-heading {
            color: #8295aa; font-size: .68rem; font-weight: 700;
            letter-spacing: .1em; margin: .8rem 0 .25rem; text-transform: uppercase;
        }
        [data-testid="stSidebar"] .fg-brand {
            align-items: center; display: flex; gap: .7rem; margin: .35rem 0 1rem;
        }
        [data-testid="stSidebar"] .fg-brand-mark {
            align-items: center; background: #2563eb; border-radius: 9px;
            color: #fff; display: flex; font-size: .82rem; font-weight: 800;
            height: 2.35rem; justify-content: center; width: 2.35rem;
        }
        [data-testid="stSidebar"] .fg-brand-copy strong {
            color: #f5f8fc; display: block; font-size: 1rem;
        }
        [data-testid="stSidebar"] .fg-brand-copy small {
            color: #91a4ba; display: block; font-size: .64rem;
            letter-spacing: .08em; margin-top: .12rem;
        }
        [data-testid="stSidebar"] .fg-sidebar-status {
            align-items: flex-start; background: #14283b; border: 1px solid #28435c;
            border-radius: 10px; display: flex; gap: .65rem; margin: .6rem 0 1.1rem;
            padding: .7rem .75rem;
        }
        [data-testid="stSidebar"] .fg-sidebar-status strong {
            color: #d7f7e8; display: block; font-size: .74rem; letter-spacing: .04em;
        }
        [data-testid="stSidebar"] .fg-sidebar-status small {
            color: #aec0d2; display: block; font-size: .72rem; line-height: 1.4;
            margin-top: .18rem;
        }
        [data-testid="stSidebar"] .fg-status-dot {
            background: #34d399; border-radius: 50%; flex: 0 0 .5rem;
            height: .5rem; margin-top: .2rem; width: .5rem;
        }
        [data-testid="stSidebar"] .fg-sidebar-status.attention .fg-status-dot {
            background: #fbbf24;
        }
        [data-testid="stSidebar"] .fg-sidebar-status.offline .fg-status-dot {
            background: #fb7185;
        }
        [data-testid="stSidebar"] button[kind="primary"],
        [data-testid="stSidebar"] [data-testid="stButton"] button[kind="secondary"] {
            box-sizing: border-box; width: 100%;
        }
        button[kind="primary"] {
            background: #2563eb !important; border-color: #2563eb !important;
            color: #fff !important;
        }
        button[kind="primary"]:hover {
            background: #1d4ed8 !important; border-color: #1d4ed8 !important;
        }
        [data-testid="stSidebar"] button[kind="primary"] {
            background: #1d466c !important; border-color: #4476a4 !important;
        }
        .block-container { padding-top: 1.4rem; max-width: 1500px; }
        h1, h2, h3 { color: var(--ink); letter-spacing: -.025em; }
        [data-testid="stMetric"] {
            background: #fff; border: 1px solid #e4eaf2; border-radius: 12px;
            padding: 16px 18px; box-shadow: 0 2px 8px rgba(20,34,56,.04);
        }
        [data-testid="stMetricLabel"] { color: #65748a; }
        .fg-caption { color:#64748b; font-size:.88rem; }
        .fg-badge { border-radius:999px; padding:3px 9px; font-size:.77rem; font-weight:700; }
        .fg-critical,.fg-high { color:#a51d27; background:#fff0f0; }
        .fg-medium { color:#925b00; background:#fff7e2; }
        .fg-low { color:#18704b; background:#e9f8f0; }
        </style>
        """,
        unsafe_allow_html=True,
    )


def page_header(title: str, subtitle: str) -> None:
    st.title(title)
    st.markdown(f'<div class="fg-caption">{subtitle}</div>', unsafe_allow_html=True)
    st.divider()


def show_table(rows, *, height: int = 480) -> None:
    if rows is None:
        st.info("No records are available.")
        return
    frame = rows if isinstance(rows, pd.DataFrame) else pd.DataFrame(rows)
    if frame.empty:
        st.info("No records match the current filters.")
        return
    st.dataframe(
        frame,
        use_container_width=True,
        hide_index=True,
        height=height,
    )


def show_error(error: ApiError) -> None:
    if error.status_code == 401:
        st.warning("Your login has expired. Sign out and sign in again.")
    elif error.status_code == 403:
        st.warning("This operation is not permitted for your current role.")
    else:
        st.error(f"FactoryGuard API error: {error}")
