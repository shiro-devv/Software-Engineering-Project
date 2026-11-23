"""Administrator screen for creating teacher and student accounts."""

from __future__ import annotations

import streamlit as st

import db
from components import cards, ui


@st.dialog("Reset password", width="small")
def _reset_dialog(account: dict) -> None:
    st.markdown(
        f'<div class="dialog-hint">New password for '
        f"<strong>{cards.escape(account['full_name'])}</strong>.</div>",
        unsafe_allow_html=True,
    )
    with st.form(f"reset_password_{account['id']}", border=False):
        password = st.text_input("New password", type="password", autocomplete="new-password")
        confirm = st.text_input("Confirm password", type="password", autocomplete="new-password")
        save = st.form_submit_button("Save password", type="primary", width="stretch")
    if not save:
        return
    if password != confirm:
        ui.notice("The passwords don’t match.", tone="error")
        return
    try:
        db.reset_password(int(account["id"]), password)
    except db.AccountError as exc:
        ui.notice(str(exc), tone="error")
        return
    st.session_state["accounts_notice"] = "Password updated."
    st.rerun()


@st.dialog("Delete account", width="small")
def _delete_dialog(account: dict) -> None:
    st.markdown(
        cards.html_block(
            f"""
            <div class="dialog-warning">
                Delete <strong>{cards.escape(account['full_name'])}</strong>’s account?
            </div>
            <div class="dialog-warning-copy">
                Their login will stop working. Student records, grades, and scores are kept.
            </div>
            """
        ),
        unsafe_allow_html=True,
    )
    cancel_col, delete_col = st.columns(2, gap="small")
    with cancel_col:
        cancel = st.button("Cancel", key=f"cancel_account_delete_{account['id']}", width="stretch")
    with delete_col:
        confirm = st.button("Delete", key=f"confirm_account_delete_{account['id']}", width="stretch")
    if cancel:
        st.rerun()
    if confirm:
        db.delete_account(int(account["id"]))
        st.session_state["accounts_notice"] = "Account removed."
        st.rerun()


def _create_form() -> None:
    with st.container(key="create_account_form"):
        with st.form("create_account", border=False):
            role = st.selectbox(
                "Account type",
                options=["teacher", "student"],
                format_func=lambda value: value.title(),
            )
            if role == "student":
                student_id = None
                username = st.text_input(
                    "Student ID number (login)",
                    placeholder="e.g. 2026-001",
                    help="This becomes the student's login ID and roster ID. "
                    "If the student is not on the roster yet, a record is created "
                    "automatically — add their face photo later on the Students page.",
                )
            else:
                student_id = None
                username = st.text_input("Teacher ID number (login)", placeholder="e.g. T-001")

            full_name = st.text_input("Full name", placeholder="e.g. Ana Reyes")
            password = st.text_input("Personal password", type="password", autocomplete="new-password")
            confirm = st.text_input("Confirm password", type="password", autocomplete="new-password")
            submitted = st.form_submit_button("Create account", type="primary", width="stretch")

        if not submitted:
            return
        if password != confirm:
            ui.notice("The passwords don’t match.", tone="error")
            return
        try:
            db.create_account(username, password, role, full_name, student_id)
        except (db.AccountError, db.DuplicateUserId) as exc:
            ui.notice(str(exc), tone="error")
            return
        st.session_state["accounts_notice"] = (
            f'{role.title()} account created for {full_name.strip()}.'
        )
        st.rerun()


def _pending_students_markup() -> str | None:
    """List roster students who do not have a login yet."""
    linked = {
        int(account["student_id"])
        for account in db.list_accounts()
        if account["student_id"]
    }
    pending = [
        row for row in db.list_roster() if int(row["id"]) not in linked
    ]
    if not pending:
        return None
    rows = "".join(
        f'<div class="info-row">'
        f'<span class="info-copy">{cards.escape(row["name"])}</span>'
        f'<span class="info-meta">{cards.escape(row["student_code"])}</span>'
        f"</div>"
        for row in pending
    )
    return cards.html_block(
        f"""
        <section class="info-card">
            <h2>Students without a login</h2>
            {rows}
            <div class="info-empty">
                Use their student ID number in the Create account tab to give them a login.
            </div>
        </section>
        """
    )


def render() -> None:
    """Render the account administration page."""
    with st.container(key="accounts_page"):
        st.markdown(cards.page_header("Accounts"), unsafe_allow_html=True)

        notice = st.session_state.pop("accounts_notice", None)
        if notice:
            ui.notice(notice)

        create_tab, manage_tab = st.tabs(["Create account", "Manage accounts"])

        with create_tab:
            st.markdown(
                '<div class="scope-note">Teacher and student accounts sign in with '
                "their ID number and the personal password you set here.</div>",
                unsafe_allow_html=True,
            )
            _create_form()

        with manage_tab:
            accounts = [row for row in db.list_accounts() if row["role"] != "admin"]
            pending_markup = _pending_students_markup()
            if not accounts:
                ui.empty_state(
                    "No teacher or student accounts",
                    "Use the Create account tab to add the first one.",
                )
                if pending_markup:
                    st.markdown(
                        '<div class="section-title">Not signed up yet</div>',
                        unsafe_allow_html=True,
                    )
                    st.markdown(pending_markup, unsafe_allow_html=True)
                return
            ui.data_table(
                [
                    {
                        "Name": row["full_name"],
                        "ID number": row["username"],
                        "Role": row["role"].title(),
                        "Linked student": row["student_name"] or "—",
                        "Created": (row["created_at"] or "")[:10],
                    }
                    for row in accounts
                ],
                ["Name", "ID number", "Role", "Linked student", "Created"],
            )

            choices = {
                int(row["id"]): f'{row["full_name"]} · {row["username"]} ({row["role"]})'
                for row in accounts
            }
            selected = st.selectbox(
                "Choose an account",
                options=list(choices),
                format_func=lambda value: choices[int(value)],
                key="manage_account_select",
            )
            account = next(row for row in accounts if int(row["id"]) == int(selected))
            action_col, _ = st.columns([1, 2])
            with action_col:
                if st.button("Reset password", key="account_reset", width="stretch"):
                    _reset_dialog(account)
                if st.button("Delete account", key="account_delete", width="stretch"):
                    _delete_dialog(account)

            if pending_markup:
                st.markdown(
                    '<div class="section-title">Not signed up yet</div>',
                    unsafe_allow_html=True,
                )
                st.markdown(pending_markup, unsafe_allow_html=True)
