import pandas as pd
import streamlit as st

from frontend.api_client import request_json
from frontend.components import page_header, show_table

ROLES = [
    "ceo",
    "executive",
    "plant_manager",
    "maintenance_supervisor",
    "supervisor",
    "maintenance",
    "planner",
    "admin",
]


def render(token: str, current_role: str) -> None:
    page_header(
        "User management",
        "Role-based access is enforced by FastAPI; hiding a UI control is not authorization.",
    )
    if current_role != "admin":
        st.info(f"Signed in with the {current_role} role. Only an administrator can manage user accounts.")
        st.json(request_json("GET", "/auth/me", token))
        return
    with st.form("create_user"):
        username = st.text_input("Username")
        password = st.text_input("Temporary password (minimum 12 characters)", type="password")
        role = st.selectbox("Role", ROLES)
        submitted = st.form_submit_button("Create user")
    if submitted:
        user = request_json(
            "POST",
            "/users",
            token,
            json={"username": username, "password": password, "role": role},
        )
        st.success(f'Created {user["username"]} as {user["role"]}.')
    users = request_json("GET", "/users", token)
    show_table(pd.DataFrame(users))
    if users:
        selected = st.selectbox("Account to update", users, format_func=lambda user: f'{user["username"]} · {user["role"]}')
        col1, col2 = st.columns(2)
        active = col1.toggle("Account active", value=selected["is_active"])
        updated_role = col2.selectbox(
            "Role",
            ROLES,
            index=ROLES.index(selected["role"]) if selected["role"] in ROLES else 0,
            key="updated_user_role",
        )
        if st.button("Save account changes"):
            request_json(
                "PATCH",
                f'/users/{selected["id"]}',
                token,
                json={"is_active": active, "role": updated_role},
            )
            st.success("Account updated.")
            st.rerun()


if __name__ == "__main__":
    st.switch_page("app.py")
