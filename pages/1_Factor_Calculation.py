"""Streamlit page for factor results and offline commentary demonstrations."""

from __future__ import annotations

import sys
import time
import re
import os
from pathlib import Path
from urllib.parse import quote

import streamlit as st
from streamlit import config


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.factor_engine import (  # noqa: E402
    FactorDataError,
    calculate_composite_scores,
    calculate_raw_factors,
    normalize_factor_scores,
    save_factor_scores,
    save_raw_factors,
    save_selected_portfolio,
    select_top_portfolio,
)
from src.navigation import OVERVIEW_PAGE, switch_to_registered_page  # noqa: E402
from src.offline_commentary import (  # noqa: E402
    OfflineCommentaryError,
    generate_html_from_markdown,
    load_manifest,
    read_markdown,
    resolve_html_report,
    save_selected_report,
    select_report_template,
    select_stock_explanation,
)


UI_DELAY_SECONDS = 0.02  # Set to 0 to disable the small visual progress delay.
RESULTS_STATE_KEY = "factor_results"
SCORES_STATE_KEY = "factor_scores"
PORTFOLIO_STATE_KEY = "selected_portfolio"
AUDIT_STATE_KEY = "factor_quality_audit"
WARNINGS_STATE_KEY = "factor_calculation_warnings"
START_STATE_KEY = "start_factor_calculation"
COMPLETED_STATE_KEY = "calculation_completed"
LAST_REPORT_STATE_KEY = "last_report_template"
GENERATED_REPORT_STATE_KEY = "generated_report_path"
GENERATED_HTML_STATE_KEY = "generated_html_path"
REPORT_IDENTIFIER_STATE_KEY = "generated_report_identifier"
LAST_EXPLANATIONS_STATE_KEY = "last_stock_explanations"
ACTIVE_EXPLANATION_STATE_KEY = "active_explanation_ticker"
ACTIVE_EXPLANATION_PATH_STATE_KEY = "active_explanation_path"
EXPLANATION_PENDING_STATE_KEY = "explanation_generation_requested"

REPORT_ANIMATION_STEP_SECONDS = float(
    os.environ.get("OFFLINE_AI_REPORT_STEP_SECONDS", "0.12")
)
TYPEWRITER_DURATION_SCALE = float(
    os.environ.get("OFFLINE_AI_TYPEWRITER_DURATION_SCALE", "1.0")
)


st.set_page_config(page_title="Four-Factor Calculation", layout="wide")

if st.button("← Back to Overview"):
    switch_to_registered_page(OVERVIEW_PAGE)

st.title("Four-Factor Calculation")
st.markdown(
    "Calculations are performed deterministically in Python using the "
    "prepared local CSV files."
)

results_exist = (
    RESULTS_STATE_KEY in st.session_state
    and SCORES_STATE_KEY in st.session_state
    and PORTFOLIO_STATE_KEY in st.session_state
    and bool(st.session_state.get(COMPLETED_STATE_KEY, False))
)


def run_calculation() -> bool:
    st.session_state[COMPLETED_STATE_KEY] = False
    progress = st.progress(0.0)
    status = st.empty()

    def update_progress(position: int, total: int, ticker: str) -> None:
        status.text(f"Calculating raw factors for {position} of {total}: {ticker}")
        progress.progress(0.80 * position / total)
        if UI_DELAY_SECONDS:
            time.sleep(UI_DELAY_SECONDS)

    try:
        calculation = calculate_raw_factors(progress_callback=update_progress)
        raw_output_path = save_raw_factors(calculation.factors)

        status.text("Normalizing factor scores...")
        progress.progress(0.85)
        normalized = normalize_factor_scores(calculation.factors)

        status.text("Calculating composite scores...")
        progress.progress(0.90)
        scores = calculate_composite_scores(normalized)

        status.text("Selecting top 10 stocks...")
        progress.progress(0.95)
        selected_portfolio = select_top_portfolio(scores)
        scores_output_path = save_factor_scores(scores)
        portfolio_output_path = save_selected_portfolio(selected_portfolio)
    except FactorDataError as exc:
        progress.empty()
        status.empty()
        st.error(f"Calculation could not start: {exc}")
        return False
    except Exception:
        progress.empty()
        status.empty()
        st.error(
            "Calculation could not be completed because of an unexpected "
            "application error. Please verify the prepared data files."
        )
        return False

    progress.progress(1.0)
    status.text("Calculation complete")
    st.session_state[RESULTS_STATE_KEY] = calculation.factors
    st.session_state[SCORES_STATE_KEY] = scores
    st.session_state[PORTFOLIO_STATE_KEY] = selected_portfolio
    st.session_state[AUDIT_STATE_KEY] = calculation.quality_audit
    st.session_state[WARNINGS_STATE_KEY] = calculation.warnings
    st.session_state["factor_output_path"] = str(raw_output_path)
    st.session_state["factor_scores_output_path"] = str(scores_output_path)
    st.session_state["portfolio_output_path"] = str(portfolio_output_path)
    st.session_state[COMPLETED_STATE_KEY] = True
    st.success("Four-factor calculation and portfolio selection completed successfully.")
    return True


def request_recalculation() -> None:
    """Clear completed results before Streamlit's normal button rerun."""
    st.session_state.pop(RESULTS_STATE_KEY, None)
    st.session_state.pop(SCORES_STATE_KEY, None)
    st.session_state.pop(PORTFOLIO_STATE_KEY, None)
    st.session_state.pop(AUDIT_STATE_KEY, None)
    st.session_state.pop(WARNINGS_STATE_KEY, None)
    st.session_state[COMPLETED_STATE_KEY] = False
    st.session_state[START_STATE_KEY] = True


def build_report_viewer_url(report_identifier: str) -> str:
    """Build a base-path-aware URL for the hidden legacy viewer page."""
    base_path = str(config.get_option("server.baseUrlPath") or "").strip("/")
    route = "/" + "/".join(
        part for part in (base_path, "Report_Viewer") if part
    )
    return f"{route}?report={quote(report_identifier, safe='')}"


def render_circular_progress(placeholder, percent: int) -> None:
    """Render one scoped, theme-aware circular progress frame."""
    placeholder.markdown(
        f"""
        <style>
        .offline-ai-progress-shell {{
            display: flex;
            justify-content: center;
            padding: 0.35rem 0 0.7rem 0;
        }}
        .offline-ai-progress-ring {{
            width: 108px;
            height: 108px;
            border-radius: 50%;
            display: grid;
            place-items: center;
            position: relative;
            background: conic-gradient(
                var(--primary-color, #ff4b4b) {percent}%,
                rgba(128, 128, 128, 0.22) 0
            );
        }}
        .offline-ai-progress-ring::before {{
            content: "";
            position: absolute;
            width: 82px;
            height: 82px;
            border-radius: 50%;
            background: var(--background-color, rgba(255, 255, 255, 0.96));
        }}
        .offline-ai-progress-value {{
            position: relative;
            z-index: 1;
            font-size: 1.15rem;
            font-weight: 700;
            color: var(--text-color, inherit);
        }}
        </style>
        <div class="offline-ai-progress-shell">
            <div class="offline-ai-progress-ring">
                <span class="offline-ai-progress-value">{percent}%</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def animate_report_preparation() -> None:
    """Show an honest, short offline report-preparation animation."""
    ring = st.empty()
    status = st.empty()
    bar = st.progress(0.0)
    stages = [
        (25, "Preparing model context..."),
        (50, "Reviewing factor attribution..."),
        (75, "Structuring portfolio commentary..."),
        (100, "Finalizing Markdown report..."),
    ]
    for percent in range(0, 101, 5):
        stage_text = next(text for limit, text in stages if percent <= limit)
        render_circular_progress(ring, percent)
        status.caption(stage_text)
        bar.progress(percent / 100)
        time.sleep(REPORT_ANIMATION_STEP_SECONDS)
    ring.empty()
    status.empty()
    bar.empty()


def typewriter_markdown(markdown_text: str, placeholder) -> None:
    """Reveal Markdown in small word groups over roughly 1.5–4 seconds."""
    tokens = re.findall(r"\S+\s*", markdown_text)
    if not tokens:
        placeholder.markdown(markdown_text)
        return
    group_size = 5
    frame_count = (len(tokens) + group_size - 1) // group_size
    target_seconds = (
        min(4.0, max(1.5, len(tokens) * 0.025))
        * TYPEWRITER_DURATION_SCALE
    )
    frame_delay = target_seconds / frame_count
    for end in range(group_size, len(tokens) + group_size, group_size):
        placeholder.markdown("".join(tokens[: min(end, len(tokens))]))
        time.sleep(frame_delay)
    placeholder.markdown(markdown_text)


def prepare_stock_explanation(ticker: str) -> tuple[Path, str]:
    """Select and remember a non-repeating explanation for one ticker."""
    previous_by_ticker = dict(
        st.session_state.get(LAST_EXPLANATIONS_STATE_KEY, {})
    )
    selected_path = select_stock_explanation(
        ticker,
        previous_by_ticker.get(ticker),
    )
    explanation = read_markdown(selected_path)
    previous_by_ticker[ticker] = str(selected_path)
    st.session_state[LAST_EXPLANATIONS_STATE_KEY] = previous_by_ticker
    st.session_state[ACTIVE_EXPLANATION_STATE_KEY] = ticker
    st.session_state[ACTIVE_EXPLANATION_PATH_STATE_KEY] = str(selected_path)
    return selected_path, explanation


def render_explanation_content(ticker: str) -> None:
    """Render a selected non-repeating explanation in the active dialog."""
    requested = bool(st.session_state.pop(EXPLANATION_PENDING_STATE_KEY, False))

    try:
        active_path = st.session_state.get(ACTIVE_EXPLANATION_PATH_STATE_KEY)
        active_ticker = st.session_state.get(ACTIVE_EXPLANATION_STATE_KEY)
        if requested or active_ticker != ticker or not active_path:
            selected_path, explanation = prepare_stock_explanation(ticker)
            animate = True
        else:
            selected_path = Path(active_path)
            explanation = read_markdown(selected_path)
            animate = False
    except OfflineCommentaryError as exc:
        st.error(str(exc))
        return

    explanation_placeholder = st.empty()
    if animate:
        typewriter_markdown(explanation, explanation_placeholder)
    else:
        explanation_placeholder.markdown(explanation)
    # st.caption(f"Offline asset: {selected_path.name}")


def open_stock_explanation(ticker: str) -> None:
    """Open a dialog when supported, otherwise use a stable inline fallback."""
    st.session_state[ACTIVE_EXPLANATION_STATE_KEY] = ticker
    st.session_state[EXPLANATION_PENDING_STATE_KEY] = True
    if hasattr(st, "dialog"):
        dialog = st.dialog(f"{ticker} — Model Explanation", width="large")(
            lambda: render_explanation_content(ticker)
        )
        dialog()
        return

    st.warning(
        "This Streamlit version does not support modal dialogs; the explanation "
        "is shown inline."
    )
    with st.expander(f"{ticker} — Model Explanation", expanded=True):
        render_explanation_content(ticker)


calculation_requested = bool(st.session_state.get(START_STATE_KEY, False))
manual_start = False
if not calculation_requested and not results_exist:
    st.info(
        "No completed calculation is stored in this session. Start here, or "
        "return to the homepage and use Start Modeling."
    )
    manual_start = st.button("Start Modeling", type="primary")

if calculation_requested or manual_start:
    # Reset before calculation so the next ordinary rerun cannot restart it.
    st.session_state[START_STATE_KEY] = False
    run_calculation()

if (
    RESULTS_STATE_KEY in st.session_state
    and SCORES_STATE_KEY in st.session_state
    and PORTFOLIO_STATE_KEY in st.session_state
    and bool(st.session_state.get(COMPLETED_STATE_KEY, False))
):
    results = st.session_state[RESULTS_STATE_KEY]
    scores = st.session_state[SCORES_STATE_KEY]
    selected_portfolio = st.session_state[PORTFOLIO_STATE_KEY]
    warnings = st.session_state.get(WARNINGS_STATE_KEY, [])
    for warning in warnings:
        st.warning(warning)

    st.subheader("Completed Raw Factor Results")
    st.caption(
        "Values are shown as percentages. The saved calculation values remain "
        "decimal-valued and are not normalized, scored, or ranked."
    )
    display_results = results.rename(
        columns={
            "ticker": "Ticker",
            "value": "Value — Earnings Yield",
            "momentum": "Momentum — 12-1 Return",
            "quality": "Quality — Winsorized ROE",
            "low_volatility": "Low Volatility — Annualized Volatility",
        }
    )
    percentage_columns = [column for column in display_results.columns if column != "Ticker"]
    formatters = {column: "{:.2%}" for column in percentage_columns}
    st.dataframe(
        display_results.style.format(formatters, na_rep="Unavailable"),
        width="stretch",
        hide_index=True,
    )

    st.caption(
        "SpaceX / SPCX is excluded from this demo because no stock_snapshot "
        "data was provided."
    )

    st.subheader("Selected Top-10 Portfolio")
    st.markdown(
        "Each factor is ranked cross-sectionally and mapped to a score from "
        "-1 to +1. The four factor scores are equally weighted to calculate "
        "the composite score. The top 10 stocks are selected and equally "
        "weighted at 10% each."
    )
    clicked_ticker = None
    table_widths = [0.55, 0.8, 0.9, 1.05, 0.9, 0.9, 1.0, 1.05]
    with st.container(border=True):
        header_columns = st.columns(table_widths)
        for column, label in zip(
            header_columns,
            [
                "Rank",
                "Ticker",
                "Value",
                "Momentum",
                "Quality",
                "Low Vol",
                "Composite",
                "Action",
            ],
        ):
            column.markdown(f"**{label}**")
        st.divider()

        for row in selected_portfolio.itertuples(index=False):
            columns = st.columns(table_widths)
            columns[0].write(f"{int(row.rank)}")
            columns[1].markdown(f"**{row.ticker}**")
            columns[2].write(f"{row.value_score:.2f}")
            columns[3].write(f"{row.momentum_score:.2f}")
            columns[4].write(f"{row.quality_score:.2f}")
            columns[5].write(f"{row.low_volatility_score:.2f}")
            columns[6].write(f"{row.composite_score:.2f}")
            if columns[7].button(
                "Explain",
                key=f"explain_{row.ticker}",
                width="stretch",
            ):
                clicked_ticker = row.ticker

    st.info("Portfolio allocation: 10% per stock, 100% total.")

    if clicked_ticker is not None:
        open_stock_explanation(clicked_ticker)

    st.subheader("AI Portfolio Commentary")
    generate_report = st.button(
        "Generate AI Report",
        type="primary",
        width="stretch",
    )
    if generate_report:
        st.session_state.pop(GENERATED_HTML_STATE_KEY, None)
        try:
            load_manifest()
            animate_report_preparation()
            selected_template = select_report_template(
                st.session_state.get(LAST_REPORT_STATE_KEY)
            )
            generated_report = save_selected_report(selected_template)
            st.session_state[LAST_REPORT_STATE_KEY] = str(selected_template)
            st.session_state[GENERATED_REPORT_STATE_KEY] = str(generated_report)
            st.success("Portfolio commentary report generated successfully.")
        except OfflineCommentaryError as exc:
            st.error(str(exc))
        else:
            try:
                generated_html = generate_html_from_markdown(generated_report)
                st.session_state[GENERATED_HTML_STATE_KEY] = str(generated_html)
            except OfflineCommentaryError as exc:
                # Keep the Markdown report and download available even when the
                # optional HTML presentation cannot be generated.
                st.error(str(exc))

    generated_report_value = st.session_state.get(GENERATED_REPORT_STATE_KEY)
    if generated_report_value:
        try:
            generated_report_path = Path(generated_report_value)
            generated_content = read_markdown(generated_report_path)

            download_column, view_column = st.columns(2)
            with download_column:
                st.download_button(
                    "Download Markdown Report",
                    data=generated_content,
                    file_name=generated_report_path.name,
                    mime="text/markdown",
                    width="stretch",
                )
            with view_column:
                try:
                    generated_html_value = st.session_state.get(
                        GENERATED_HTML_STATE_KEY
                    )
                    generated_html_path = (
                        Path(generated_html_value)
                        if generated_html_value
                        else None
                    )
                    if (
                        generated_html_path is None
                        or not generated_html_path.is_file()
                        or generated_html_path.stem != generated_report_path.stem
                    ):
                        generated_html_path = generate_html_from_markdown(
                            generated_report_path
                        )
                        st.session_state[GENERATED_HTML_STATE_KEY] = str(
                            generated_html_path
                        )
                    generated_html_path = resolve_html_report(
                        generated_html_path.stem
                    )
                    report_identifier = generated_html_path.stem
                    st.session_state[REPORT_IDENTIFIER_STATE_KEY] = (
                        report_identifier
                    )
                    st.link_button(
                        "View Online",
                        build_report_viewer_url(report_identifier),
                        type="secondary",
                        width="stretch",
                    )
                except OfflineCommentaryError as exc:
                    st.error(str(exc))
        except OfflineCommentaryError as exc:
            st.error(str(exc))

    st.button("Recalculate", on_click=request_recalculation)
