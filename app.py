"""Entry point for the classroom attendance app.

Run with:

    streamlit run app.py
"""

from __future__ import annotations

import textwrap
from pathlib import Path

import streamlit as st

import db
from components import sidebar
from pages_ import (
    accounts,
    attendance,
    dashboard,
    exams,
    grades,
    login,
    my_attendance,
    schedule,
    scores,
    students,
    subjects,
)

APP_DIR = Path(__file__).resolve().parent
STYLES_PATH = APP_DIR / "styles.css"

ROLE_PAGES: dict[str, str] = {
    "admin": "dashboard",
    "teacher": "dashboard",
    "student": "dashboard",
}


st.set_page_config(
    page_title="Roll Call · Student Attendance",
    page_icon="📷",
    layout="wide",
    initial_sidebar_state="expanded",
)


def _bootstrap_database() -> None:
    # Intentionally uncached: an already-running server keeps its cache after a
    # code update, which can skip schema migrations on an older database.
    db.init_db()


def _inject_styles() -> None:
    css = STYLES_PATH.read_text(encoding="utf-8")
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)


def _init_session() -> None:
    defaults = {
        "logged_in": False,
        "username": "",
        "full_name": "",
        "role": "admin",
        "user_id": None,
        "student_id": None,
        "page": "login",
        "students_revision": 0,
        "attendance_stage": "scan",
        "student_page": 0,
    }
    for key, value in defaults.items():
        st.session_state.setdefault(key, value)


def _current_user() -> dict[str, object]:
    return {
        "id": st.session_state.get("user_id"),
        "username": st.session_state.get("username", ""),
        "role": st.session_state.get("role", "admin"),
        "full_name": st.session_state.get("full_name", ""),
        "student_id": st.session_state.get("student_id"),
    }


def main() -> None:
    _inject_styles()
    _init_session()

    try:
        _bootstrap_database()
    except Exception:
        st.markdown(
            textwrap.dedent(
                """
                <div class="fatal-card">
                    <h1>We couldn’t open the attendance database.</h1>
                    <div class="fatal-copy">Check that the app can write to its <code>data/</code> folder, then refresh.</div>
                </div>
                """
            ),
            unsafe_allow_html=True,
        )
        st.stop()

    if not st.session_state.logged_in:
        st.session_state.page = "login"
        # There is intentionally no sidebar on the login screen.
        st.markdown(
            textwrap.dedent(
                """
                <style>
                    section[data-testid="stSidebar"],
                    [data-testid="stSidebarCollapsedControl"],
                    [data-testid="collapsedControl"] { display: none !important; }
                </style>
                """
            ),
            unsafe_allow_html=True,
        )
        login.render()
        return

    role = st.session_state.get("role", "admin")
    if role not in ROLE_PAGES:
        role = "admin"
        st.session_state.role = role

    if role == "student" and not st.session_state.get("student_id"):
        st.markdown(
            '<div class="inline-alert inline-alert--error">'
            "Your student record is no longer available. Ask an administrator "
            "to restore it, then sign in again.</div>",
            unsafe_allow_html=True,
        )
        if st.button("Sign out", key="missing_student_logout"):
            st.session_state.clear()
            st.session_state["logged_in"] = False
            st.session_state["page"] = "login"
            st.rerun()
        return

    allowed = {slug for slug, _label in sidebar.nav_items(role)}
    page = st.session_state.get("page", ROLE_PAGES[role])
    if page not in allowed:
        page = ROLE_PAGES[role]
        st.session_state.page = page

    sidebar.render()

    user = _current_user()
    renderers = {
        "dashboard": lambda: dashboard.render(user),
        "students": lambda: students.render(user),
        "accounts": accounts.render,
        "subjects": lambda: subjects.render(user),
        "attendance": lambda: attendance.render(user),
        "grades": lambda: grades.render(user),
        "schedule": lambda: schedule.render(user),
        "exams": lambda: exams.render(user),
        "my_attendance": lambda: my_attendance.render(user),
        "scores": lambda: scores.render(user),
    }
    renderers[page]()


if __name__ == "__main__":
    main()
