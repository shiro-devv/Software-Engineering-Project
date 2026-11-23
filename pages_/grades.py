"""Teacher grade book for period grades."""

from __future__ import annotations

from typing import Any

import streamlit as st

import db
from components import cards, ui


def _grade_text(rows: list[dict[str, Any]], student_id: int, period: str) -> str:
    for row in rows:
        if int(row["student_id"]) == student_id and row["period"] == period:
            grade = f'{row["score"]:g}/{row["max_score"]:g}'
            return f'{grade} ({db.letter_grade(row["score"], row["max_score"])})'
    return "—"


def render(user: dict[str, Any] | None = None) -> None:
    """Render period-grade entry and the subject grade book."""
    user = user or {"role": "teacher", "id": None}
    with st.container(key="grades_page"):
        st.markdown(cards.page_header("Student Grades"), unsafe_allow_html=True)

        notice = st.session_state.pop("grades_notice", None)
        if notice:
            ui.notice(notice)

        subjects = db.list_subjects(user)
        if not subjects:
            ui.empty_state(
                "No subjects assigned",
                "Ask an administrator to assign a subject and enrol students before entering grades.",
            )
            return

        subject_id = ui.subject_selector(
            subjects, key="grades_subject_select", label="Subject"
        )
        students = db.students_in_subject(int(subject_id))
        if not students:
            ui.empty_state(
                "No enrolled students",
                "Enrol students in this subject from the Students page.",
            )
            return

        grade_rows = db.grades_for_subject(int(subject_id))
        enter_tab, book_tab = st.tabs(["Enter grade", "Grade book"])

        with enter_tab:
            with st.container(key="grade_entry_form"):
                student_options = [int(row["id"]) for row in students]
                student_labels = {
                    int(row["id"]): f'{row["student_code"]} · {row["name"]}'
                    for row in students
                }
                student_id = st.selectbox(
                    "Student",
                    options=student_options,
                    format_func=lambda value: student_labels.get(int(value), str(value)),
                    key="grade_student_select",
                )
                period = st.selectbox(
                    "Grading period",
                    options=list(db.GRADING_PERIODS),
                    key="grade_period_select",
                )
                score_col, max_col = st.columns(2, gap="small")
                with score_col:
                    score = st.number_input("Score", min_value=0.0, step=0.5, key="grade_score")
                with max_col:
                    max_score = st.number_input(
                        "Maximum", min_value=1.0, value=100.0, step=0.5, key="grade_max"
                    )
                if st.button("Save grade", key="save_grade", type="primary"):
                    try:
                        db.save_grade(student_id, int(subject_id), period, score, max_score)
                    except db.AccountError as exc:
                        ui.notice(str(exc), tone="error")
                    else:
                        st.session_state["grades_notice"] = "Grade saved."
                        st.rerun()

        with book_tab:
            book_rows = []
            for student in students:
                sid = int(student["id"])
                book_rows.append(
                    {
                        "Student ID": student["student_code"],
                        "Name": student["name"],
                        "Prelim": _grade_text(grade_rows, sid, "Prelim"),
                        "Midterm": _grade_text(grade_rows, sid, "Midterm"),
                        "Final": _grade_text(grade_rows, sid, "Final"),
                    }
                )
            ui.data_table(
                book_rows, ["Student ID", "Name", "Prelim", "Midterm", "Final"]
            )
