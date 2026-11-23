"""Teacher exam management and student score entry."""

from __future__ import annotations

from typing import Any

import streamlit as st

import db
from components import cards, ui


def render(user: dict[str, Any] | None = None) -> None:
    """Render exam scheduling and score entry."""
    user = user or {"role": "teacher", "id": None}
    with st.container(key="exams_page"):
        st.markdown(cards.page_header("Manage Exams"), unsafe_allow_html=True)

        notice = st.session_state.pop("exams_notice", None)
        if notice:
            ui.notice(notice)

        subjects = db.list_subjects(user)
        if not subjects:
            ui.empty_state(
                "No subjects assigned",
                "Ask an administrator to assign a subject before managing exams.",
            )
            return

        subject_id = ui.subject_selector(
            subjects, key="exams_subject_select", label="Subject"
        )
        exams = db.list_exams(user, subject_id=int(subject_id))
        exams_tab, scores_tab = st.tabs(["Exams", "Student scores"])

        with exams_tab:
            with st.container(key="exam_form"):
                with st.form("add_exam_form", border=False):
                    title = st.text_input("Exam title", placeholder="e.g. Midterm exam")
                    exam_date = st.date_input("Exam date")
                    announcement = st.text_area(
                        "Announcement (optional)",
                        height=80,
                        help="Post this message to the class together with the exam.",
                    )
                    save = st.form_submit_button(
                        "Add exam", type="primary", width="stretch"
                    )
                if save:
                    try:
                        db.add_exam(
                            int(subject_id),
                            title,
                            exam_date.isoformat(),
                            announcement,
                            created_by=user.get("id"),
                        )
                    except db.AccountError as exc:
                        ui.notice(str(exc), tone="error")
                    else:
                        st.session_state["exams_notice"] = (
                            "Exam added" + (" and announced." if announcement.strip() else ".")
                        )
                        st.rerun()

            if not exams:
                ui.empty_state("No exams scheduled", "Add an exam to begin recording scores.")
            else:
                ui.data_table(
                    [
                        {"ID": row["id"], "Exam": row["title"], "Date": row["exam_date"]}
                        for row in exams
                    ],
                    ["ID", "Exam", "Date"],
                )
                choices = {int(row["id"]): row["title"] for row in exams}
                selected = st.selectbox(
                    "Exam to remove",
                    options=list(choices),
                    format_func=lambda value: choices[int(value)],
                    key="exam_delete_select",
                )
                if st.button("Delete exam", key="delete_exam_btn"):
                    db.delete_exam(int(selected))
                    st.session_state["exams_notice"] = "Exam removed."
                    st.rerun()

        with scores_tab:
            if not exams:
                ui.empty_state("No exams yet", "Add an exam first, then enter its scores.")
                return

            exam_choices = {int(row["id"]): row["title"] for row in exams}
            exam_id = st.selectbox(
                "Exam",
                options=list(exam_choices),
                format_func=lambda value: exam_choices[int(value)],
                key="exam_score_select",
            )
            students = db.students_in_subject(int(subject_id))
            if not students:
                ui.empty_state("No enrolled students", "Enrol students in this subject first.")
                return

            student_choices = {
                int(row["id"]): f'{row["student_code"]} · {row["name"]}'
                for row in students
            }
            student_id = st.selectbox(
                "Student",
                options=list(student_choices),
                format_func=lambda value: student_choices[int(value)],
                key="exam_score_student_select",
            )
            score_col, max_col = st.columns(2, gap="small")
            with score_col:
                score = st.number_input("Score", min_value=0.0, step=0.5, key="exam_score")
            with max_col:
                max_score = st.number_input(
                    "Maximum", min_value=1.0, value=100.0, step=0.5, key="exam_max"
                )
            if st.button("Save score", key="save_exam_score", type="primary"):
                try:
                    db.save_score("exam", int(exam_id), int(student_id), score, max_score)
                except db.AccountError as exc:
                    ui.notice(str(exc), tone="error")
                else:
                    st.session_state["exams_notice"] = "Exam score saved."
                    st.rerun()

            st.markdown('<div class="section-title">Recorded scores</div>', unsafe_allow_html=True)
            scores = db.list_scores("exam", int(exam_id))
            ui.data_table(
                [
                    {
                        "Student ID": row["student_code"],
                        "Name": row["student_name"],
                        "Score": f'{row["score"]:g}/{row["max_score"]:g}',
                        "Grade": db.letter_grade(row["score"], row["max_score"]),
                    }
                    for row in scores
                ],
                ["Student ID", "Name", "Score", "Grade"],
            )
