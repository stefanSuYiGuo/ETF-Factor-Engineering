"""Hidden viewer for an already-generated standalone HTML portfolio report."""

from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.offline_commentary import (  # noqa: E402
    OfflineCommentaryError,
    read_html_report,
)


st.set_page_config(
    page_title="Portfolio Report",
    layout="wide",
    initial_sidebar_state="collapsed",
)

report_identifier = st.query_params.get("report", "")
if isinstance(report_identifier, list):
    report_identifier = report_identifier[0] if report_identifier else ""

try:
    _, report_html = read_html_report(str(report_identifier))
except OfflineCommentaryError as exc:
    st.title("Portfolio Report Unavailable")
    st.error(str(exc))
    st.stop()

# Render the exact saved document. This page never converts Markdown, selects a
# template, runs the factor model, or creates a report file.
components.html(report_html, height=1600, scrolling=True)
