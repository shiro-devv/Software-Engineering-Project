"""Role-aware dashboard: overview, teaching scope, or student summary."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Mapping

import streamlit as st

import db
from components import cards


def _stat_row(items: tuple[tuple[str, Any], ...]) -> None:
    with st.container(key="dashboard_stats"):
        columns = st.columns(len(items), gap="medium")
        for column, (label, value) in zip(columns, items):
            with column:
                st.markdown(
                    cards.stat_card(label, cards.format_count(value)),
                    unsafe_allow_html=True,
                )


def _list_card(title: str, rows: list[Mapping[str, Any]]) -> str:
    if rows:
        body = "".join(
            f"""
            <div class="info-row">
                <span class="info-copy">{cards.escape(row.get("title", ""))}</span>
                <span class="info-meta">{cards.escape(row.get("date", ""))}</span>
            </div>
            """
            for row in rows
        )
    else:
        body = '<div class="info-empty">Nothing scheduled right now.</div>'
    return cards.html_block(
        f"""
        <section class="info-card">
            <h2>{cards.escape(title)}</h2>
            {body}
        </section>
        """
    )


def _render_student(user: dict[str, Any]) -> None:
    student_id = int(user["student_id"])
    try:
        summary = db.student_summary(student_id)
        subjects = db.list_subjects(user)
        quizzes, exams = db.upcoming_for_student(student_id)
        announcements = db.list_announcements(user, limit=4)
    except Exception:
        st.markdown(
            cards.inline_alert(
                "We couldn’t load your summary right now. Please refresh."
            ),
            unsafe_allow_html=True,
        )
        return

    first_name = str(user.get("full_name") or "Student").split()[0]
    st.markdown(
        cards.page_header(f"Hi, {first_name}", datetime.now().strftime("%m/%d/%y")),
        unsafe_allow_html=True,
    )
    _stat_row(
        (
            ("Present Days", summary["present"]),
            ("Attendance Rate", f"{summary['rate']}%"),
            ("My Subjects", len(subjects)),
        )
    )

    with st.container(key="student_dashboard_info"):
        left, right = st.columns(2, gap="medium")
        with left:
            upcoming = [
                {"title": f"{row['subject_name']} · {row['title']}", "date": row["date"]}
                for row in [*quizzes, *exams]
            ]
            st.markdown(_list_card("Upcoming", upcoming), unsafe_allow_html=True)
        with right:
            notice_rows = [
                {"title": f"{row['subject_code']} · {row['title']}", "date": row["created_at"][:10]}
                for row in announcements
            ]
            st.markdown(_list_card("Announcements", notice_rows), unsafe_allow_html=True)

    history = db.attendance_history(student_id, limit=5)
    if history:
        with st.container(key="student_recent_attendance"):
            st.markdown(
                cards.html_block(
                    """
                    <section class="info-card">
                        <h2>Recent attendance</h2>
                        <div class="info-list">
                    """
                    + "".join(
                        f"""
                        <div class="info-row">
                            <span class="info-copy">{cards.escape(row['date'])}</span>
                            <span class="info-meta">{cards.escape(db.format_time(row['time']))}</span>
                        </div>
                        """
                        for row in history
                    )
                    + "</div></section>"
                ),
                unsafe_allow_html=True,
            )


def render(user: dict[str, Any] | None = None) -> None:
    """Show the right overview for the signed-in role."""
    user = user or {"role": "admin", "id": None, "student_id": None}
    role = user.get("role", "admin")

    if role == "student":
        _render_student(user)
        return

    with st.container(key="dashboard_page"):
        st.markdown(
            cards.page_header(
                "Overview" if role == "admin" else "Dashboard",
                datetime.now().strftime("%m/%d/%y"),
            ),
            unsafe_allow_html=True,
        )

        try:
            metrics = db.dashboard_metrics_for(user)
            events = db.recent_activity_for(user)
        except Exception:
            metrics = {"total": 0, "present": 0, "absent": 0}
            events = []
            st.markdown(
                cards.inline_alert(
                    "We couldn’t load today’s figures. Refresh the page to try again."
                ),
                unsafe_allow_html=True,
            )

        with st.container(key="dashboard_stats"):
            stat_columns = st.columns(3, gap="medium")
            values = (
                ("Total Students", metrics["total"]),
                ("Present Today", metrics["present"]),
                ("Absent Today", metrics["absent"]),
            )
            for column, (label, value) in zip(stat_columns, values):
                with column:
                    st.markdown(
                        cards.stat_card(label, cards.format_count(value)),
                        unsafe_allow_html=True,
                    )

        if role == "teacher":
            try:
                subject_count = len(db.list_subjects(user))
            except Exception:
                subject_count = 0
            st.markdown(
                cards.html_block(
                    f'<div class="scope-note">Teaching {subject_count} '
                    f"subject{'s' if subject_count != 1 else ''}. Students shown "
                    "below are enrolled in your subjects.</div>"
                ),
                unsafe_allow_html=True,
            )

        st.markdown(cards.activity_card(events), unsafe_allow_html=True)
