"""Subject administration (admin) and enrollment management (student)."""

from __future__ import annotations

from typing import Any

import streamlit as st

import db
from components import cards, ui


@st.dialog("Add subject", width="small")
def _add_subject_dialog() -> None:
    teachers = db.list_teachers()
    teacher_options = [None] + [int(item["id"]) for item in teachers]
    teacher_labels = {
        None: "Unassigned",
        **{
            int(item["id"]): f'{item["full_name"]} ({item["username"]})'
            for item in teachers
        },
    }
    with st.form("add_subject_form", border=False):
        code = st.text_input("Subject code", placeholder="e.g. MATH-101")
        name = st.text_input("Subject name", placeholder="e.g. Algebra I")
        description = st.text_area("Description", height=80)
        teacher = st.selectbox(
            "Teacher",
            options=teacher_options,
            format_func=lambda value: teacher_labels.get(value, "Unassigned"),
        )
        save = st.form_submit_button("Add subject", type="primary", width="stretch")
    if not save:
        return
    try:
        db.add_subject(code, name, description, teacher)
    except db.DuplicateSubjectCode as exc:
        ui.notice(f"That subject code ({exc}) is already used.", tone="error")
        return
    except db.AccountError as exc:
        ui.notice(str(exc), tone="error")
        return
    st.session_state["subjects_notice"] = "Subject added."
    st.rerun()


@st.dialog("Edit subject", width="small")
def _edit_subject_dialog(subject: dict) -> None:
    teachers = db.list_teachers()
    teacher_options = [None] + [int(item["id"]) for item in teachers]
    teacher_labels = {
        None: "Unassigned",
        **{
            int(item["id"]): f'{item["full_name"]} ({item["username"]})'
            for item in teachers
        },
    }
    current = subject.get("teacher_id")
    if current not in teacher_options:
        teacher_options.append(current)
        teacher_labels[current] = subject.get("teacher_name") or "Current teacher"
    with st.form(f"edit_subject_{subject['id']}", border=False):
        st.text_input("Subject code", value=subject["code"], disabled=True)
        name = st.text_input("Subject name", value=subject["name"])
        description = st.text_area("Description", value=subject["description"], height=80)
        teacher = st.selectbox(
            "Teacher",
            options=teacher_options,
            index=teacher_options.index(current),
            format_func=lambda value: teacher_labels.get(value, "Unassigned"),
        )
        save = st.form_submit_button("Save changes", type="primary", width="stretch")
    if not save:
        return
    db.update_subject(int(subject["id"]), name, description, teacher)
    st.session_state["subjects_notice"] = "Subject updated."
    st.rerun()


@st.dialog("Delete subject", width="small")
def _delete_subject_dialog(subject: dict) -> None:
    st.markdown(
        cards.html_block(
            f"""
            <div class="dialog-warning">
                Delete <strong>{cards.escape(subject['name'])}</strong>?
            </div>
            <div class="dialog-warning-copy">
                enrollments, announcements, quizzes, exams, grades, and scores for
                this subject will also be removed.
            </div>
            """
        ),
        unsafe_allow_html=True,
    )
    cancel_col, delete_col = st.columns(2, gap="small")
    with cancel_col:
        cancel = st.button("Cancel", key=f"cancel_subject_delete_{subject['id']}", width="stretch")
    with delete_col:
        confirm = st.button("Delete", key=f"confirm_subject_delete_{subject['id']}", width="stretch")
    if cancel:
        st.rerun()
    if confirm:
        db.delete_subject(int(subject["id"]))
        st.session_state["subjects_notice"] = "Subject deleted."
        st.rerun()


def _admin_view() -> None:
    subjects = db.list_subjects()
    manage_tab, enrol_tab = st.tabs(["Subjects", "enrollments"])

    with manage_tab:
        if st.button("Add subject", key="add_subject_btn", type="secondary"):
            _add_subject_dialog()
        if not subjects:
            ui.empty_state("No subjects yet", "Create a subject to get started.")
            return
        ui.data_table(
            [
                {
                    "Code": row["code"],
                    "Subject": row["name"],
                    "Teacher": row["teacher_name"] or "Unassigned",
                    "Students": row["student_count"],
                }
                for row in subjects
            ],
            ["Code", "Subject", "Teacher", "Students"],
        )
        choices = {
            int(row["id"]): f'{row["code"]} · {row["name"]}' for row in subjects
        }
        selected = st.selectbox(
            "Choose a subject",
            options=list(choices),
            format_func=lambda value: choices[int(value)],
            key="admin_subject_select",
        )
        subject = next(row for row in subjects if int(row["id"]) == int(selected))
        edit_col, delete_col, _ = st.columns([1, 1, 2])
        with edit_col:
            if st.button("Edit", key="subject_edit", width="stretch"):
                _edit_subject_dialog(subject)
        with delete_col:
            if st.button("Delete", key="subject_delete", width="stretch"):
                _delete_subject_dialog(subject)

    with enrol_tab:
        if not subjects:
            ui.empty_state("No subjects yet", "Create a subject first.")
            return
        subject_id = ui.subject_selector(subjects, key="enrol_subject_select")
        roster = db.list_roster()
        if not roster:
            ui.empty_state("No students yet", "Add students on the Students page first.")
            return
        labels = {
            int(row["id"]): f'{row["student_code"]} · {row["name"]}' for row in roster
        }
        current = db.enrolled_student_ids(int(subject_id))
        selected_students = st.multiselect(
            "Enrolled students",
            options=[int(row["id"]) for row in roster],
            default=current,
            format_func=lambda value: labels.get(int(value), str(value)),
            key="enrol_students_multiselect",
        )
        if st.button("Save enrollment", key="save_enrollment", type="primary"):
            db.replace_enrollment(int(subject_id), selected_students)
            st.session_state["subjects_notice"] = "enrollment updated."
            st.rerun()


def _student_view(user: dict[str, Any]) -> None:
    student_id = int(user["student_id"])
    enrolled = db.list_subjects(user)
    available = db.list_available_subjects(student_id)

    st.markdown(
        cards.page_header(
            "My Subjects",
            f"{len(enrolled)} enrolled",
        ),
        unsafe_allow_html=True,
    )

    if enrolled:
        for subject in enrolled:
            with st.container(key=f"enrolled_subject_{subject['id']}"):
                info_col, action_col = st.columns([4, 1], gap="small")
                with info_col:
                    st.markdown(
                        cards.html_block(
                            f"""
                            <div class="subject-card">
                                <div class="subject-code">{cards.escape(subject['code'])}</div>
                                <div class="subject-name">{cards.escape(subject['name'])}</div>
                                <div class="subject-meta">
                                    {cards.escape(subject.get('teacher_name') or 'Teacher not assigned')}
                                </div>
                            </div>
                            """
                        ),
                        unsafe_allow_html=True,
                    )
                with action_col:
                    if st.button(
                        "Drop",
                        key=f"drop_subject_{subject['id']}",
                        width="stretch",
                    ):
                        db.drop_subject(student_id, int(subject["id"]))
                        st.session_state["subjects_notice"] = (
                            f'You left {subject["name"]}.'
                        )
                        st.rerun()
    else:
        ui.empty_state("No subjects yet", "Enroll in a subject below to get started.")

    if available:
        st.markdown('<div class="section-title">Available subjects</div>', unsafe_allow_html=True)
        for subject in available:
            info_col, action_col = st.columns([4, 1], gap="small")
            with info_col:
                st.markdown(
                    cards.html_block(
                        f"""
                        <div class="subject-card subject-card--available">
                            <div class="subject-code">{cards.escape(subject['code'])}</div>
                            <div class="subject-name">{cards.escape(subject['name'])}</div>
                            <div class="subject-meta">
                                {cards.escape(subject.get('teacher_name') or 'Teacher not assigned')}
                            </div>
                        </div>
                        """
                    ),
                    unsafe_allow_html=True,
                )
            with action_col:
                if st.button(
                    "Enroll",
                    key=f"enroll_subject_{subject['id']}",
                    type="primary",
                    width="stretch",
                ):
                    db.enroll_student(student_id, int(subject["id"]))
                    st.session_state["subjects_notice"] = (
                        f'You enrolled in {subject["name"]}.'
                    )
                    st.rerun()


def render(user: dict[str, Any] | None = None) -> None:
    """Show subject administration or the student's own enrollments."""
    user = user or {"role": "admin"}
    notice = st.session_state.pop("subjects_notice", None)

    if user.get("role") == "student":
        if notice:
            with st.container(key="subjects_page"):
                ui.notice(notice)
        _student_view(user)
        return

    with st.container(key="subjects_page"):
        st.markdown(cards.page_header("Subjects"), unsafe_allow_html=True)
        if notice:
            ui.notice(notice)
        _admin_view()
