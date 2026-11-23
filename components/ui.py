"""Small shared UI helpers for the role-based pages."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

import pandas as pd
import streamlit as st

from components import cards


def subject_selector(
    subjects: Sequence[Mapping[str, Any]], key: str, label: str = "Subject"
) -> int | None:
    """Pick a subject from a list of subject dicts, returning its ID."""
    if not subjects:
        return None
    options = [int(item["id"]) for item in subjects]
    labels = {
        int(item["id"]): f'{item["code"]} · {item["name"]}' for item in subjects
    }
    return int(
        st.selectbox(
            label,
            options,
            format_func=lambda value: labels.get(int(value), str(value)),
            key=key,
        )
    )


def data_table(rows: Sequence[Mapping[str, Any]], columns: Sequence[str]) -> None:
    """Show rows in a themed dataframe, or a friendly empty card."""
    if not rows:
        return
    frame = pd.DataFrame(list(rows), columns=list(columns))
    st.dataframe(frame, hide_index=True, width="stretch")


def empty_state(title: str, copy: str) -> None:
    st.markdown(cards.html_block(f"""
        <div class="students-empty">
            <span class="students-empty-mark" aria-hidden="true">◎</span>
            <div class="students-empty-title">{cards.escape(title)}</div>
            <span class="students-empty-copy">{cards.escape(copy)}</span>
        </div>
    """), unsafe_allow_html=True)


def notice(message: str, tone: str = "info") -> None:
    st.markdown(cards.inline_alert(message, tone=tone), unsafe_allow_html=True)
