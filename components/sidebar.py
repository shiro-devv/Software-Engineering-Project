"""Role-aware navigation: desktop rail plus a scrollable phone bottom bar."""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Final

import streamlit as st

NAV_BY_ROLE: Final[dict[str, tuple[tuple[str, str], ...]]] = {
    "admin": (
        ("dashboard", "Overview"),
        ("students", "Students"),
        ("accounts", "Accounts"),
        ("subjects", "Subjects"),
        ("attendance", "Attendance"),
    ),
    "teacher": (
        ("dashboard", "Dashboard"),
        ("students", "Students"),
        ("grades", "Grades"),
        ("attendance", "Attendance"),
        ("schedule", "Schedule"),
        ("exams", "Exams"),
    ),
    "student": (
        ("dashboard", "Dashboard"),
        ("my_attendance", "Attendance"),
        ("scores", "Scores"),
        ("subjects", "Subjects"),
    ),
}

# Short labels keep the phone bar readable; the desktop rail uses full labels.
MOBILE_LABELS: Final[dict[str, str]] = {
    "dashboard": "Home",
    "students": "Students",
    "accounts": "Accounts",
    "subjects": "Subjects",
    "attendance": "Scan",
    "grades": "Grades",
    "schedule": "Schedule",
    "exams": "Exams",
    "my_attendance": "Records",
    "scores": "Scores",
}

# Drop a square/oval logo at assets/logo.png (or .jpg / .svg) to replace the
# cream placeholder without editing this module.
_ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
_LOGO_CANDIDATES = (
    _ASSETS_DIR / "logo.png",
    _ASSETS_DIR / "logo.jpg",
    _ASSETS_DIR / "logo.jpeg",
    _ASSETS_DIR / "logo.svg",
)


def _logo_markup() -> str:
    for path in _LOGO_CANDIDATES:
        if path.exists():
            mime = {
                ".png": "image/png",
                ".jpg": "image/jpeg",
                ".jpeg": "image/jpeg",
                ".svg": "image/svg+xml",
            }[path.suffix.lower()]
            data = base64.b64encode(path.read_bytes()).decode("ascii")
            return (
                f'<div class="sidebar-logo-wrap">'
                f'<img class="sidebar-logo-image" src="data:{mime};base64,{data}" '
                f'alt="Attendance app logo" /></div>'
            )

    return (
        '<div class="sidebar-logo-wrap">'
        '<div class="sidebar-logo" role="img" aria-label="Roll Call">'
        "<span>ROLL CALL</span>"
        "</div>"
        "</div>"
    )


def nav_items(role: str) -> tuple[tuple[str, str], ...]:
    return NAV_BY_ROLE.get(role, NAV_BY_ROLE["admin"])


def _go_to(slug: str) -> None:
    if st.session_state.get("page") != slug:
        st.session_state.page = slug
        st.rerun()


def _logout() -> None:
    st.session_state.clear()
    st.session_state["logged_in"] = False
    st.session_state["page"] = "login"
    st.rerun()


def render() -> None:
    """Draw the desktop rail and the mobile bottom bar for this role."""
    role = st.session_state.get("role", "admin")
    page = st.session_state.get("page", "dashboard")
    items = nav_items(role)

    with st.sidebar:
        st.markdown(_logo_markup(), unsafe_allow_html=True)

        for slug, label in items:
            if st.button(
                label,
                key=f"nav_{slug}",
                width="stretch",
                type="primary" if slug == page else "secondary",
            ):
                _go_to(slug)

        st.markdown(
            f'<div class="sidebar-user">'
            f'<span class="sidebar-user-name">{st.session_state.get("full_name", "")}</span>'
            f'<span class="sidebar-user-role">{role.title()}</span></div>',
            unsafe_allow_html=True,
        )

        if st.button("Logout", key="logout_nav", width="stretch", type="secondary"):
            _logout()

    with st.container(key="mobile_nav"):
        columns = st.columns([1] * len(items) + [0.8], gap="small")
        for column, (slug, _label) in zip(columns, items):
            with column:
                if st.button(
                    MOBILE_LABELS.get(slug, slug.title()),
                    key=f"mobile_nav_{slug}",
                    width="stretch",
                    type="primary" if slug == page else "secondary",
                ):
                    _go_to(slug)
        with columns[-1]:
            if st.button("Exit", key="mobile_logout", width="stretch"):
                _logout()
