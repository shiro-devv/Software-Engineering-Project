"""Student view of quiz/exam scores and period grades."""

from __future__ import annotations

from typing import Any

import streamlit as st

import db
from components import cards, ui


def render(user: dict[str, Any] | None = None) -> None:
    """Show the signed-in student's results."""
    user = user or {"student_id": None}
    student_id = int(user["student_id"])
    with st.container(key="scores_page"):
        st.markdown(cards.page_header("My Scores"), unsafe_allow_html=True)

        scores = db.scores_for_student(student_id)
        grades = db.grades_for_student(student_id)

        score_tab, grade_tab = st.tabs(["Quizzes & Exams", "Period grades"])

        with score_tab:
            if not scores:
                ui.empty_state(
                    "No scores yet",
                    "Quiz and exam results will appear here once your teacher records them.",
                )
            else:
                ui.data_table(
                    [
                        {
                            "Type": row["kind"],
                            "Subject": f'{row["subject_code"]} · {row["subject_name"]}',
                            "Title": row["title"],
                            "Date": row["date"],
                            "Score": f'{row["score"]:g}/{row["max_score"]:g}',
                            "Grade": db.letter_grade(row["score"], row["max_score"]),
                        }
                        for row in scores
                    ],
                    ["Type", "Subject", "Title", "Date", "Score", "Grade"],
                )

        with grade_tab:
            if not grades:
                ui.empty_state(
                    "No period grades yet",
                    "Your Prelim, Midterm, and Final grades will appear here.",
                )
            else:
                ui.data_table(
                    [
                        {
                            "Subject": f'{row["subject_code"]} · {row["subject_name"]}',
                            "Period": row["period"],
                            "Score": f'{row["score"]:g}/{row["max_score"]:g}',
                            "Grade": db.letter_grade(row["score"], row["max_score"]),
                        }
                        for row in grades
                    ],
                    ["Subject", "Period", "Score", "Grade"],
                )
