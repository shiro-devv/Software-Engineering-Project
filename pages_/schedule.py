"""Teacher schedule: class announcements and quiz schedules."""

from __future__ import annotations

from typing import Any

import streamlit as st

import db
from components import cards, ui


def render(user: dict[str, Any] | None = None) -> None:
    """Render announcement posting and quiz schedule management."""
    user = user or {"role": "teacher", "id": None}
    with st.container(key="schedule_page"):
        st.markdown(cards.page_header("Manage Schedule"), unsafe_allow_html=True)

        notice = st.session_state.pop("schedule_notice", None)
        if notice:
            ui.notice(notice)

        subjects = db.list_subjects(user)
        if not subjects:
            ui.empty_state(
                "No subjects assigned",
                "Ask an administrator to assign a subject before posting announcements.",
            )
            return

        subject_id = ui.subject_selector(
            subjects, key="schedule_subject_select", label="Subject"
        )
        announcements_tab, quiz_tab, quiz_scores_tab = st.tabs(
            ["Announcements", "Quiz schedule", "Quiz scores"]
        )

        with announcements_tab:
            with st.container(key="announcement_form"):
                with st.form("add_announcement_form", border=False):
                    title = st.text_input("Announcement title", placeholder="e.g. Review session")
                    body = st.text_area("Message", height=100)
                    post = st.form_submit_button(
                        "Post announcement", type="primary", width="stretch"
                    )
                if post:
                    try:
                        db.add_announcement(
                            int(subject_id), title, body, created_by=user.get("id")
                        )
                    except db.AccountError as exc:
                        ui.notice(str(exc), tone="error")
                    else:
                        st.session_state["schedule_notice"] = "Announcement posted."
                        st.rerun()

            st.markdown('<div class="section-title">Recent announcements</div>', unsafe_allow_html=True)
            notices = db.list_announcements(user, limit=25, subject_id=int(subject_id))
            if not notices:
                ui.empty_state("No announcements", "Post the first message for this class.")
            else:
                for item in notices:
                    with st.container(key=f"announcement_{item['id']}"):
                        st.markdown(
                            cards.html_block(
                                f"""
                                <div class="notice-card">
                                    <div class="notice-title">{cards.escape(item['title'])}</div>
                                    <div class="notice-body">{cards.escape(item['body'])}</div>
                                    <div class="notice-meta">{cards.escape(item['created_at'][:10])}</div>
                                </div>
                                """
                            ),
                            unsafe_allow_html=True,
                        )
                        if st.button(
                            "Remove",
                            key=f"delete_announcement_{item['id']}",
                            type="secondary",
                        ):
                            db.delete_announcement(int(item["id"]))
                            st.session_state["schedule_notice"] = "Announcement removed."
                            st.rerun()

        with quiz_tab:
            with st.container(key="quiz_form"):
                with st.form("add_quiz_form", border=False):
                    title = st.text_input("Quiz title", placeholder="e.g. Chapter 3 quiz")
                    date_col, time_col = st.columns(2, gap="small")
                    with date_col:
                        quiz_date = st.date_input("Schedule date")
                    with time_col:
                        quiz_time = st.time_input("Time")
                    announcement = st.text_area(
                        "Announcement (optional)",
                        height=80,
                        help="Post this message to the class together with the schedule.",
                    )
                    save = st.form_submit_button(
                        "Schedule quiz", type="primary", width="stretch"
                    )
                if save:
                    try:
                        db.add_quiz(
                            int(subject_id),
                            title,
                            quiz_date.isoformat(),
                            quiz_time.strftime("%H:%M"),
                            announcement,
                            created_by=user.get("id"),
                        )
                    except db.AccountError as exc:
                        ui.notice(str(exc), tone="error")
                    else:
                        st.session_state["schedule_notice"] = (
                            "Quiz scheduled"
                            + (" and announced." if announcement.strip() else ".")
                        )
                        st.rerun()

            st.markdown('<div class="section-title">Quiz schedule</div>', unsafe_allow_html=True)
            quizzes = db.list_quizzes(user, subject_id=int(subject_id))
            if not quizzes:
                ui.empty_state("No quizzes scheduled", "Add a quiz to publish its schedule.")
            else:
                rows = [
                    {
                        "ID": row["id"],
                        "Quiz": row["title"],
                        "Date": row["scheduled_date"],
                        "Time": row["scheduled_time"] or "—",
                    }
                    for row in quizzes
                ]
                ui.data_table(rows, ["ID", "Quiz", "Date", "Time"])
                choices = {int(row["id"]): row["title"] for row in quizzes}
                selected = st.selectbox(
                    "Quiz to remove",
                    options=list(choices),
                    format_func=lambda value: choices[int(value)],
                    key="quiz_delete_select",
                )
                if st.button("Delete quiz", key="delete_quiz_btn"):
                    db.delete_quiz(int(selected))
                    st.session_state["schedule_notice"] = "Quiz removed."
                    st.rerun()

        with quiz_scores_tab:
            quizzes = db.list_quizzes(user, subject_id=int(subject_id))
            if not quizzes:
                ui.empty_state("No quizzes yet", "Schedule a quiz first, then record its scores.")
                return

            quiz_choices = {int(row["id"]): row["title"] for row in quizzes}
            quiz_id = st.selectbox(
                "Quiz",
                options=list(quiz_choices),
                format_func=lambda value: quiz_choices[int(value)],
                key="quiz_score_select",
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
                key="quiz_score_student_select",
            )
            score_col, max_col = st.columns(2, gap="small")
            with score_col:
                score = st.number_input("Score", min_value=0.0, step=0.5, key="quiz_score")
            with max_col:
                max_score = st.number_input(
                    "Maximum", min_value=1.0, value=10.0, step=0.5, key="quiz_max"
                )
            if st.button("Save score", key="save_quiz_score", type="primary"):
                try:
                    db.save_score("quiz", int(quiz_id), int(student_id), score, max_score)
                except db.AccountError as exc:
                    ui.notice(str(exc), tone="error")
                else:
                    st.session_state["schedule_notice"] = "Quiz score saved."
                    st.rerun()

            st.markdown('<div class="section-title">Recorded scores</div>', unsafe_allow_html=True)
            scores = db.list_scores("quiz", int(quiz_id))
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
