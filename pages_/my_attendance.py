"""Student's personal attendance record."""

from __future__ import annotations

from typing import Any

import streamlit as st

import db
from components import cards, ui


def render(user: dict[str, Any] | None = None) -> None:
    """Show the signed-in student's attendance history."""
    user = user or {"student_id": None}
    student_id = int(user["student_id"])
    with st.container(key="my_attendance_page"):
        st.markdown(cards.page_header("My Attendance"), unsafe_allow_html=True)

        summary = db.student_summary(student_id)
        with st.container(key="my_attendance_stats"):
            columns = st.columns(3, gap="medium")
            for column, (label, value) in zip(
                columns,
                (
                    ("Present Days", summary["present"]),
                    ("Recorded Days", summary["marked"]),
                    ("Attendance Rate", f"{summary['rate']}%"),
                ),
            ):
                with column:
                    st.markdown(
                        cards.stat_card(label, cards.format_count(value)),
                        unsafe_allow_html=True,
                    )

        history = db.attendance_history(student_id, limit=60)
        if not history:
            ui.empty_state(
                "No attendance yet",
                "Once you are marked present, your check-ins will appear here.",
            )
            return

        ui.data_table(
            [
                {
                    "Date": row["date"],
                    "Time": db.format_time(row["time"]),
                    "Status": row["status"].title(),
                }
                for row in history
            ],
            ["Date", "Time", "Status"],
        )
