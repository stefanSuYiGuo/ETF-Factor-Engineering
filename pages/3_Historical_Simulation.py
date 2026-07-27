"""Streamlit page for the simplified quarterly historical simulation."""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pandas as pd
import streamlit as st


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.backtest_engine import (  # noqa: E402
    BacktestDataError,
    OUTPUT_DIR,
    run_quarterly_backtest,
)
from src.navigation import OVERVIEW_PAGE, switch_to_registered_page  # noqa: E402


RESULT_STATE_KEY = "historical_simulation_results"
START_STATE_KEY = "start_historical_simulation"


st.set_page_config(page_title="Historical Simulation", layout="wide")

if st.button("← Back to Overview"):
    switch_to_registered_page(OVERVIEW_PAGE)

st.title("Simplified Quarterly Historical Simulation")
st.markdown(
    "This module is a simplified quarterly historical simulation. At each "
    "formation date, the model recalculates Value, Momentum, Quality, and Low "
    "Volatility scores using the available demo data, selects the top 10 "
    "stocks, and holds the equal-weighted portfolio until the next quarterly "
    "rebalance. Performance is compared against SPY."
)
st.info(
    "This is not a production-grade point-in-time backtest. The current "
    "version uses the latest TTM ratio-table observation with period ending on "
    "or before each formation date. A production-grade version would use "
    "point-in-time fundamentals, reporting lags, historical index membership, "
    "delisted securities, transaction costs, and liquidity constraints."
)


def percent(value: object) -> str:
    numeric = pd.to_numeric(value, errors="coerce")
    return "N/A" if pd.isna(numeric) else f"{numeric:.2%}"


def number(value: object) -> str:
    numeric = pd.to_numeric(value, errors="coerce")
    return "N/A" if pd.isna(numeric) else f"{numeric:.2f}"


def output_path(name: str) -> Path:
    return OUTPUT_DIR / name


def build_nav_chart_data(daily_returns: pd.DataFrame) -> pd.DataFrame:
    chart = daily_returns[["date", "portfolio_nav", "benchmark_nav"]].copy()
    chart["date"] = pd.to_datetime(chart["date"])
    return chart.set_index("date").rename(
        columns={
            "portfolio_nav": "Portfolio NAV",
            "benchmark_nav": "SPY NAV",
        }
    )


def load_daily_returns_for_animation(results: dict[str, pd.DataFrame] | None) -> pd.DataFrame | None:
    if results and "daily_returns" in results:
        return results["daily_returns"].copy()
    path = output_path("backtest_daily_returns.csv")
    if path.is_file():
        return pd.read_csv(path)
    return None


def replay_nav_animation(
    chart_placeholder,
    status_placeholder,
    daily_returns: pd.DataFrame,
    *,
    step_size: int = 7,
    sleep_seconds: float = 0.05,
) -> None:
    chart_data = build_nav_chart_data(daily_returns).sort_index()
    if chart_data.empty:
        status_placeholder.warning("Please run the historical simulation first.")
        return

    status_placeholder.caption("Replaying historical NAV path...")
    for end in range(step_size, len(chart_data) + step_size, step_size):
        partial = chart_data.iloc[: min(end, len(chart_data))]
        latest = partial.iloc[-1]
        chart_placeholder.line_chart(partial)
        status_placeholder.caption(
            "Simulating historical path visually...\n\n"
            f"Current date: {partial.index[-1].strftime('%Y-%m-%d')}  \n"
            f"Portfolio NAV: {latest['Portfolio NAV']:.2f}  \n"
            f"SPY NAV: {latest['SPY NAV']:.2f}"
        )
        time.sleep(sleep_seconds)

    chart_placeholder.line_chart(chart_data)
    status_placeholder.success("Backtest animation complete.")


def load_existing_results() -> dict[str, pd.DataFrame] | None:
    paths = {
        "selections": output_path("backtest_rebalance_selections.csv"),
        "all_scores": output_path("backtest_all_factor_scores.csv"),
        "daily_returns": output_path("backtest_daily_returns.csv"),
        "period_summary": output_path("backtest_period_summary.csv"),
        "metrics": output_path("backtest_performance_metrics.csv"),
        "availability": output_path("backtest_data_availability_summary.csv"),
    }
    if not all(path.is_file() for path in paths.values()):
        return None
    return {name: pd.read_csv(path) for name, path in paths.items()}


def store_result(result) -> None:
    st.session_state[RESULT_STATE_KEY] = {
        "selections": result.selections_df,
        "all_scores": result.all_scores_df,
        "daily_returns": result.daily_returns_df,
        "period_summary": result.period_summary_df,
        "metrics": result.metrics_df,
        "availability": result.availability_summary_df,
    }


def run_with_progress() -> None:
    progress = st.progress(0.0)
    status = st.empty()
    messages = [
        "Loading historical fundamentals...",
        "Loading daily stock prices...",
        "Loading SPY benchmark...",
        "Processing formation date 2024-06-30...",
        "Calculating factor scores...",
        "Selecting Top 10 portfolio...",
        "Calculating quarterly holding-period returns...",
        "Calculating benchmark-relative metrics...",
        "Writing output files...",
        "Historical simulation complete.",
    ]
    seen = {"count": 0}

    def update(message: str) -> None:
        seen["count"] += 1
        status.text(message)
        progress.progress(min(seen["count"] / len(messages), 1.0))

    try:
        status.text("Loading historical fundamentals...")
        progress.progress(0.05)
        result = run_quarterly_backtest(progress_callback=update)
    except BacktestDataError as exc:
        progress.empty()
        status.empty()
        st.error(f"Historical simulation could not run: {exc}")
        return
    except Exception:
        progress.empty()
        status.empty()
        st.error(
            "Historical simulation could not be completed. Please verify the "
            "prepared input files and rerun the script."
        )
        return

    progress.progress(1.0)
    status.text("Historical simulation complete.")
    store_result(result)
    st.success("Historical simulation completed successfully.")


with st.container(border=True):
    st.subheader("Backtest Setup")
    col1, col2, col3 = st.columns(3)
    col1.metric("Universe", "49-stock demo universe")
    col1.metric("Formation Dates", "2024-06-30 to 2026-06-30")
    col1.metric("Performance Range", "2024-07-01 to 2026-06-30")
    col2.metric("Rebalance", "Quarterly")
    col2.metric("Selection", "Top 10 by composite")
    col2.metric("Weighting", "Equal weight")
    col3.metric("Holding", "Buy-and-hold")
    col3.metric("Benchmark", "SPY")
    col3.metric("Transaction Cost", "0 bps")
    st.caption(
        "Fundamental inputs are approximated using the latest TTM ratio-table "
        "observation with period ending on or before each formation date."
    )

manual_run = st.button("Run Historical Simulation", type="primary", width="stretch")
auto_start = bool(st.session_state.pop(START_STATE_KEY, False))
if manual_run or auto_start:
    run_with_progress()

if RESULT_STATE_KEY not in st.session_state:
    existing = load_existing_results()
    if existing is not None:
        st.session_state[RESULT_STATE_KEY] = existing
        st.caption("Loaded existing historical simulation outputs from disk.")

results = st.session_state.get(RESULT_STATE_KEY)
if not results:
    st.warning("Please run the historical simulation first.")
    st.stop()

metrics = results["metrics"].set_index("metric")
daily = results["daily_returns"].copy()
periods = results["period_summary"].copy()
selections = results["selections"].copy()
availability = results["availability"].copy()

st.subheader("Performance Summary")
kpi_names = [
    "Portfolio Total Return",
    "SPY Total Return",
    "Excess Return",
    "Portfolio Annualized Return",
    "Portfolio Annualized Volatility",
    "Max Drawdown",
    "Sharpe Ratio",
    "Tracking Error",
    "Information Ratio",
]
kpi_cols = st.columns(3)
for index, name in enumerate(kpi_names):
    value = metrics.loc[name, "display_value"] if name in metrics.index else "N/A"
    label = "Annualized Volatility" if name == "Portfolio Annualized Volatility" else name
    kpi_cols[index % 3].metric(label, value)

st.subheader("Portfolio NAV vs SPY NAV")
animation_col, final_col = st.columns([1, 1])
replay_animation = animation_col.button("Replay Backtest Animation")
show_final_chart = final_col.button("Show Final Chart")
chart_status = st.empty()
chart_placeholder = st.empty()
chart_data = build_nav_chart_data(daily)

if replay_animation:
    animation_daily = load_daily_returns_for_animation(results)
    if animation_daily is None:
        chart_status.warning("Please run the historical simulation first.")
    else:
        replay_nav_animation(chart_placeholder, chart_status, animation_daily)
else:
    if show_final_chart:
        chart_status.caption("Showing final Portfolio NAV vs SPY NAV chart.")
    chart_placeholder.line_chart(chart_data)

st.subheader("Quarterly Period Summary")
period_display = periods.copy()
period_display["Holding Period"] = (
    period_display["holding_start_date"].astype(str)
    + " to "
    + period_display["holding_end_date"].astype(str)
)
period_display = period_display.rename(
    columns={
        "formation_date": "Formation Date",
        "selected_tickers": "Selected Tickers",
        "portfolio_period_return": "Portfolio Return",
        "benchmark_period_return": "SPY Return",
        "excess_period_return": "Excess Return",
        "turnover": "Turnover",
    }
)
period_display = period_display[
    [
        "Formation Date",
        "Holding Period",
        "Selected Tickers",
        "Portfolio Return",
        "SPY Return",
        "Excess Return",
        "Turnover",
    ]
]
st.dataframe(
    period_display.style.format(
        {
            "Portfolio Return": "{:.2%}",
            "SPY Return": "{:.2%}",
            "Excess Return": "{:.2%}",
            "Turnover": "{:.2%}",
        },
        na_rep="N/A",
    ),
    width="stretch",
    hide_index=True,
)

st.subheader("Rebalance Detail")
formation_options = sorted(selections["formation_date"].astype(str).unique())
selected_formation = st.selectbox("Select Formation Date", formation_options)
detail = selections.loc[selections["formation_date"].astype(str).eq(selected_formation)].copy()
if selected_formation == "2026-06-30":
    st.info("2026-06-30 is shown as final/current formation detail; it has no following full holding period inside this dataset.")
detail_display = detail.rename(
    columns={
        "rank": "Rank",
        "ticker": "Ticker",
        "company_name": "Company",
        "value_score": "Value",
        "momentum_score": "Momentum",
        "quality_score": "Quality",
        "low_volatility_score": "Low Vol",
        "composite_score": "Composite",
        "target_weight": "Weight",
        "pe_status": "P/E Status",
        "roe_status": "ROE Status",
    }
)
st.dataframe(
    detail_display[
        [
            "Rank",
            "Ticker",
            "Company",
            "Value",
            "Momentum",
            "Quality",
            "Low Vol",
            "Composite",
            "Weight",
            "P/E Status",
            "ROE Status",
        ]
    ].style.format(
        {
            "Rank": "{:.0f}",
            "Value": "{:.2f}",
            "Momentum": "{:.2f}",
            "Quality": "{:.2f}",
            "Low Vol": "{:.2f}",
            "Composite": "{:.2f}",
            "Weight": "{:.2%}",
        },
        na_rep="N/A",
    ),
    width="stretch",
    hide_index=True,
)

st.subheader("Data Quality / Availability")
availability_display = availability.rename(
    columns={
        "formation_date": "Formation Date",
        "starting_universe_count": "Starting Universe",
        "eligible_universe_count": "Eligible Universe",
        "excluded_due_to_price_history_count": "Excluded Due to Price History",
        "missing_pe_count": "Missing P/E",
        "missing_roe_count": "Missing ROE",
    }
)
st.dataframe(
    availability_display[
        [
            "Formation Date",
            "Starting Universe",
            "Eligible Universe",
            "Excluded Due to Price History",
            "Missing P/E",
            "Missing ROE",
        ]
    ],
    width="stretch",
    hide_index=True,
)
st.markdown(
    """
- Stocks with insufficient price history are excluded only for that formation date.
- Missing P/E receives neutral Value score.
- Missing ROE receives neutral Quality score.
- Negative ROE is treated as valid.
- No future values are used for earlier formation dates.
- GEV and SNDK may be excluded from the first formation date due to insufficient price history.
"""
)

st.subheader("Download Outputs")
download_files = [
    ("Rebalance selections", "backtest_rebalance_selections.csv", "text/csv"),
    ("All factor scores", "backtest_all_factor_scores.csv", "text/csv"),
    ("Daily returns", "backtest_daily_returns.csv", "text/csv"),
    ("Quarterly period summary", "backtest_period_summary.csv", "text/csv"),
    ("Performance metrics", "backtest_performance_metrics.csv", "text/csv"),
    ("Data availability summary", "backtest_data_availability_summary.csv", "text/csv"),
    ("Methodology note", "backtest_methodology_note.md", "text/markdown"),
]
for label, filename, mime in download_files:
    path = output_path(filename)
    if path.is_file():
        st.download_button(
            f"Download {label}",
            data=path.read_bytes(),
            file_name=filename,
            mime=mime,
            width="stretch",
        )
