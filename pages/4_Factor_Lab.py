"""Standalone Factor Lab page for scenario testing and diagnostics."""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import streamlit as st


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.backtest_engine import OUTPUT_DIR  # noqa: E402
from src.factor_scenario_engine import (  # noqa: E402
    BASELINE_FACTOR_SCORE_COLUMNS,
    FACTOR_LABELS,
    FACTOR_SCORE_COLUMNS,
    OPTIONAL_FACTOR_SCORE_COLUMNS,
    SCENARIO_DIR,
    ScenarioDataError,
    create_trade_list,
    factor_contributions,
    load_baseline_outputs,
    run_factor_scenario,
    write_custom_contribution,
    write_diagnostics_outputs,
)
from src.liquidity_screen_engine import (  # noqa: E402
    LIQUIDITY_RESULTS_FILE,
    LIQUIDITY_SUMMARY_FILE,
    VOLUME_FILE,
    LiquidityDataError,
    run_liquidity_screen,
)
from src.optional_factor_engine import (  # noqa: E402
    OPTIONAL_FACTOR_INVENTORY_FILE,
    OPTIONAL_FACTOR_SCORES_FILE,
    OptionalFactorDataError,
    load_optional_inventory,
    write_optional_factor_scores,
)
from src.navigation import OVERVIEW_PAGE, switch_to_registered_page  # noqa: E402


SCENARIO_STATE_KEY = "factor_lab_scenario_results"


st.set_page_config(page_title="Factor Lab", layout="wide")

if st.button("← Back to Overview"):
    switch_to_registered_page(OVERVIEW_PAGE)

st.title("Factor Lab")
st.markdown(
    "Test different factor weights, compare scenarios, and understand what "
    "drives portfolio selection."
)


def output_path(name: str) -> Path:
    return OUTPUT_DIR / name


def percent(value: object) -> str:
    numeric = pd.to_numeric(value, errors="coerce")
    return "N/A" if pd.isna(numeric) else f"{numeric:.2%}"


def number(value: object) -> str:
    numeric = pd.to_numeric(value, errors="coerce")
    return "N/A" if pd.isna(numeric) else f"{numeric:.2f}"


def load_existing_scenario() -> dict[str, pd.DataFrame] | None:
    paths = {
        "selections": SCENARIO_DIR / "custom_factor_scenario_selections.csv",
        "daily_returns": SCENARIO_DIR / "custom_factor_scenario_daily_returns.csv",
        "period_summary": SCENARIO_DIR / "custom_factor_scenario_period_summary.csv",
        "metrics": SCENARIO_DIR / "custom_factor_scenario_metrics.csv",
        "comparison_nav": SCENARIO_DIR / "custom_factor_scenario_comparison_nav.csv",
        "overlap": SCENARIO_DIR / "custom_factor_scenario_holdings_overlap.csv",
    }
    if not all(path.is_file() for path in paths.values()):
        return None
    loaded = {name: pd.read_csv(path) for name, path in paths.items()}
    loaded["output_paths"] = paths
    return loaded


def store_scenario(result) -> None:
    st.session_state[SCENARIO_STATE_KEY] = {
        "selections": result.selections,
        "daily_returns": result.daily_returns,
        "period_summary": result.period_summary,
        "metrics": result.metrics,
        "comparison_nav": result.comparison_nav,
        "overlap": result.overlap,
        "output_paths": result.output_paths,
        "weights": st.session_state.get("factor_lab_latest_weights", {}),
    }


def current_scenario() -> dict[str, pd.DataFrame] | None:
    scenario = st.session_state.get(SCENARIO_STATE_KEY)
    if scenario is not None:
        return scenario
    loaded = load_existing_scenario()
    if loaded is not None:
        st.session_state[SCENARIO_STATE_KEY] = loaded
    return loaded


def render_factor_cards() -> None:
    st.markdown(
        """
        <style>
        .factor-reference-grid {
            display: grid;
            grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: 0.85rem;
            margin: 0.25rem 0 1rem 0;
        }
        .factor-reference-card {
            border: 1px solid rgba(49, 51, 63, 0.18);
            border-radius: 8px;
            padding: 0.95rem 1rem;
            background: rgba(255, 255, 255, 0.02);
            min-width: 0;
        }
        .factor-reference-title {
            font-size: 17px;
            font-weight: 650;
            line-height: 1.25;
            margin-bottom: 0.55rem;
        }
        .factor-reference-label {
            font-size: 13px;
            font-weight: 700;
            line-height: 1.3;
            margin-top: 0.45rem;
        }
        .factor-reference-text {
            font-size: 14px;
            line-height: 1.42;
            overflow-wrap: anywhere;
            white-space: normal;
        }
        @media (max-width: 720px) {
            .factor-reference-grid {
                grid-template-columns: 1fr;
            }
        }
        </style>
        <div class="factor-reference-grid">
            <div class="factor-reference-card">
                <div class="factor-reference-title">Value</div>
                <div class="factor-reference-label">Data:</div>
                <div class="factor-reference-text">P/E &rarr; Earnings Yield</div>
                <div class="factor-reference-label">Rewards:</div>
                <div class="factor-reference-text">Cheaper earnings relative to price.</div>
                <div class="factor-reference-label">Risk:</div>
                <div class="factor-reference-text">Value traps and sector bias.</div>
            </div>
            <div class="factor-reference-card">
                <div class="factor-reference-title">Momentum</div>
                <div class="factor-reference-label">Data:</div>
                <div class="factor-reference-text">12-minus-1 price momentum</div>
                <div class="factor-reference-label">Rewards:</div>
                <div class="factor-reference-text">Stronger intermediate-term price trends.</div>
                <div class="factor-reference-label">Risk:</div>
                <div class="factor-reference-text">Momentum reversals.</div>
            </div>
            <div class="factor-reference-card">
                <div class="factor-reference-title">Quality</div>
                <div class="factor-reference-label">Data:</div>
                <div class="factor-reference-text">ROE TTM</div>
                <div class="factor-reference-label">Rewards:</div>
                <div class="factor-reference-text">Higher profitability and capital efficiency.</div>
                <div class="factor-reference-label">Risk:</div>
                <div class="factor-reference-text">ROE can be distorted by leverage or buybacks.</div>
            </div>
            <div class="factor-reference-card">
                <div class="factor-reference-title">Low Volatility</div>
                <div class="factor-reference-label">Data:</div>
                <div class="factor-reference-text">252-day annualized volatility</div>
                <div class="factor-reference-label">Rewards:</div>
                <div class="factor-reference-text">Steadier historical price behavior.</div>
                <div class="factor-reference-label">Risk:</div>
                <div class="factor-reference-text">May lag in strong risk-on markets.</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_optional_factor_cards() -> None:
    st.markdown(
        """
        <div class="factor-reference-grid">
            <div class="factor-reference-card">
                <div class="factor-reference-title">Leverage Risk</div>
                <div class="factor-reference-label">Data:</div>
                <div class="factor-reference-text">Debt / Equity Ratio</div>
                <div class="factor-reference-label">Direction:</div>
                <div class="factor-reference-text">Lower is better.</div>
                <div class="factor-reference-label">Rationale:</div>
                <div class="factor-reference-text">Controls for balance-sheet risk and helps avoid rewarding high ROE that comes mainly from leverage.</div>
            </div>
            <div class="factor-reference-card">
                <div class="factor-reference-title">Profitability Variant</div>
                <div class="factor-reference-label">Data:</div>
                <div class="factor-reference-text">ROIC, with ROA fallback</div>
                <div class="factor-reference-label">Direction:</div>
                <div class="factor-reference-text">Higher is better.</div>
                <div class="factor-reference-label">Rationale:</div>
                <div class="factor-reference-text">Complements ROE by measuring capital efficiency and operating profitability.</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def optional_factor_ready() -> bool:
    return OPTIONAL_FACTOR_INVENTORY_FILE.is_file() and OPTIONAL_FACTOR_SCORES_FILE.is_file()


def prepare_optional_factor_data() -> bool:
    try:
        from scripts.parse_optional_factor_history import main as parse_optional_history

        parse_optional_history()
        write_optional_factor_scores()
        st.success("Optional factor data prepared successfully.")
        return True
    except (OptionalFactorDataError, Exception) as exc:
        st.error(f"Optional factor data could not be prepared: {exc}")
        return False


def render_optional_coverage() -> pd.DataFrame | None:
    inventory = load_optional_inventory()
    if inventory is None:
        st.warning(
            "Optional factor data is not prepared yet. Run: "
            "`python scripts/parse_optional_factor_history.py`"
        )
        if st.button("Prepare Optional Factor Data"):
            prepare_optional_factor_data()
            inventory = load_optional_inventory()
        return inventory

    st.subheader("Optional Factor Coverage")
    for row in inventory.itertuples(index=False):
        coverage = pd.to_numeric(getattr(row, "coverage_pct"), errors="coerce")
        label = getattr(row, "factor_name")
        status = getattr(row, "status")
        st.caption(f"{label}: Coverage: {coverage:.1%} | Status: {status}")
        if status == "usable_with_warning":
            st.warning(f"{label} has partial data coverage. Missing values receive neutral score.")
        elif status == "low_coverage":
            st.error(f"{label} has low data coverage. Use this scenario result cautiously.")
    return inventory


def inventory_status(inventory: pd.DataFrame | None, factor_label: str) -> str:
    if inventory is None or inventory.empty:
        return "missing"
    match = inventory[inventory["factor_name"].eq(factor_label)]
    if match.empty:
        return "missing"
    return str(match.iloc[0]["status"])


def parse_weight_text(text: str) -> dict[str, float]:
    reverse_labels = {label: column for column, label in FACTOR_LABELS.items()}
    weights = {column: 0.0 for column in FACTOR_SCORE_COLUMNS}
    for part in str(text).split(";"):
        if "=" not in part:
            continue
        label, value = [item.strip() for item in part.split("=", 1)]
        column = reverse_labels.get(label)
        if column is None:
            continue
        numeric = pd.to_numeric(value.replace("%", ""), errors="coerce")
        if pd.notna(numeric):
            weights[column] = float(numeric) / 100
    return weights


def scenario_weights(scenario: dict[str, pd.DataFrame]) -> dict[str, float]:
    weights = scenario.get("weights")
    if weights:
        return {column: float(weights.get(column, 0.0)) for column in FACTOR_SCORE_COLUMNS}
    return parse_weight_text(scenario_weight_text(scenario))


def selected_weight_rows(scenario: dict[str, pd.DataFrame]) -> pd.DataFrame:
    weights = scenario_weights(scenario)
    rows = []
    for column in FACTOR_SCORE_COLUMNS:
        weight = float(weights.get(column, 0.0))
        if weight > 0:
            rows.append(
                {
                    "Factor": FACTOR_LABELS[column],
                    "Weight": f"{weight:.0%}",
                }
            )
    return pd.DataFrame(rows, columns=["Factor", "Weight"])


def scenario_weight_text(scenario: dict[str, pd.DataFrame]) -> str:
    selections = scenario["selections"]
    if selections.empty or "selected_factor_weights" not in selections.columns:
        return "N/A"
    return str(selections["selected_factor_weights"].dropna().iloc[0])


def scenario_holdings_count(scenario: dict[str, pd.DataFrame]) -> str:
    periods = scenario["period_summary"]
    if "number_of_holdings" in periods.columns and not periods.empty:
        return str(int(pd.to_numeric(periods["number_of_holdings"], errors="coerce").dropna().iloc[0]))
    selections = scenario["selections"]
    if selections.empty:
        return "N/A"
    first_date = str(selections["formation_date"].iloc[0])
    return str(len(selections.loc[selections["formation_date"].astype(str).eq(first_date)]))


def compact_currency(value: object) -> str:
    numeric = pd.to_numeric(value, errors="coerce")
    if pd.isna(numeric):
        return "N/A"
    sign = "-" if numeric < 0 else ""
    absolute = abs(float(numeric))
    if absolute >= 1_000_000_000:
        return f"{sign}${absolute / 1_000_000_000:.2f}B"
    if absolute >= 1_000_000:
        return f"{sign}${absolute / 1_000_000:.2f}M"
    if absolute >= 1_000:
        return f"{sign}${absolute / 1_000:.1f}K"
    return f"{sign}${absolute:,.0f}"


def style_liquidity_flags(value: object) -> str:
    colors = {
        "Easy": "background-color: #0f7b3f; color: white; font-weight: 700;",
        "Moderate": "background-color: #4b6475; color: white; font-weight: 700;",
        "Watch": "background-color: #b26a00; color: white; font-weight: 700;",
        "High Risk": "background-color: #b42318; color: white; font-weight: 700;",
        "Data Unavailable": "background-color: #6b7280; color: white; font-weight: 700;",
    }
    return colors.get(str(value), "")


configure_tab, comparison_tab, diagnostics_tab, trades_tab = st.tabs(
    [
        "Configure Scenario",
        "Scenario Comparison",
        "Factor Diagnostics",
        "Rebalance Trade List",
    ]
)

with configure_tab:
    try:
        load_baseline_outputs()
        baseline_ready = True
    except ScenarioDataError:
        baseline_ready = False
        st.warning("Please run the historical simulation first.")

    st.subheader("Configure Custom Factor Scenario")
    st.caption(
        "Choose which factors to include, set weights that sum to 100%, and "
        "select the portfolio size."
    )
    inventory = render_optional_coverage()

    selected_weights: dict[str, float] = {}
    enabled_factors: list[str] = []
    st.markdown("**Baseline Factors**")
    cols = st.columns(4)
    for index, column in enumerate(BASELINE_FACTOR_SCORE_COLUMNS):
        with cols[index]:
            enabled = st.checkbox(FACTOR_LABELS[column], value=True, key=f"enable_{column}")
            if enabled:
                enabled_factors.append(column)
                selected_weights[column] = st.slider(
                    f"{FACTOR_LABELS[column]} Weight",
                    min_value=0,
                    max_value=100,
                    value=25,
                    step=5,
                    key=f"weight_{column}",
                ) / 100
            else:
                selected_weights[column] = 0.0

    st.markdown("**Optional Factors**")
    st.caption(
        "Optional factors are not part of the baseline model. They can be added "
        "to a custom scenario to test whether additional balance-sheet or "
        "profitability signals improve the portfolio."
    )
    optional_cols = st.columns(2)
    for index, column in enumerate(OPTIONAL_FACTOR_SCORE_COLUMNS):
        factor_status = inventory_status(inventory, FACTOR_LABELS[column])
        disabled = not optional_factor_ready()
        with optional_cols[index]:
            enabled = st.checkbox(
                FACTOR_LABELS[column],
                value=False,
                key=f"enable_{column}",
                disabled=disabled,
            )
            if factor_status == "usable_with_warning":
                st.warning("Partial data coverage; missing values receive neutral score.")
            elif factor_status == "low_coverage":
                st.error("Low data coverage; use cautiously.")
            elif factor_status == "missing":
                st.caption("Prepare optional factor data before selecting this factor.")
            if enabled:
                enabled_factors.append(column)
                selected_weights[column] = st.slider(
                    f"{FACTOR_LABELS[column]} Weight",
                    min_value=0,
                    max_value=100,
                    value=0,
                    step=5,
                    key=f"weight_{column}",
                ) / 100
            else:
                selected_weights[column] = 0.0

    holdings_count = st.radio(
        "Portfolio Size: Number of Selected Stocks",
        options=[10, 15, 20],
        horizontal=True,
        index=0,
    )
    st.caption(
        "This controls how many top-ranked stocks are selected into the "
        "portfolio. Fewer holdings create stronger factor concentration; more "
        "holdings improve diversification."
    )

    total_weight = sum(selected_weights.values())
    weight_ok = abs(total_weight - 1.0) <= 1e-6
    factor_ok = bool(enabled_factors)
    if not factor_ok:
        st.error("Select at least one factor.")
    elif not weight_ok:
        st.error(f"Selected factor weights currently sum to {total_weight:.0%}. They must sum to 100%.")
    else:
        st.success("Selected factor weights sum to 100%.")

    if st.button(
        "Run Factor Scenario",
        type="primary",
        width="stretch",
        disabled=not (baseline_ready and factor_ok and weight_ok),
    ):
        try:
            st.session_state["factor_lab_latest_weights"] = selected_weights.copy()
            result = run_factor_scenario(selected_weights, int(holdings_count))
            write_custom_contribution(result, selected_weights)
            store_scenario(result)
            st.success("Custom factor scenario completed successfully.")
        except ScenarioDataError as exc:
            st.error(str(exc))

    st.subheader("Factor Reference")
    render_factor_cards()
    st.subheader("Optional Factor Reference")
    render_optional_factor_cards()
    st.info(
        "Why not include every factor? Additional factors can improve the "
        "model only if they add distinct information. This demo adds optional "
        "Profitability and Leverage Risk factors because they directly address "
        "limitations of ROE-based Quality. Other factors are left out for now "
        "to avoid noise, redundancy, and overfitting."
    )

with comparison_tab:
    scenario = current_scenario()
    if scenario is None:
        st.info("Run a factor scenario first to compare results.")
    else:
        st.subheader("Scenario Setup")
        setup_cols = st.columns([3, 1])
        with setup_cols[0]:
            st.markdown("**Selected Factor Weights**")
            weight_display = selected_weight_rows(scenario)
            if weight_display.empty:
                st.caption("No selected factor weights found.")
            else:
                st.dataframe(
                    weight_display,
                    width="stretch",
                    hide_index=True,
                    column_config={
                        "Factor": st.column_config.TextColumn("Factor"),
                        "Weight": st.column_config.TextColumn("Weight", width="small"),
                    },
                )
        with setup_cols[1]:
            with st.container(border=True):
                st.markdown("**Portfolio Size**")
                st.markdown(f"### {scenario_holdings_count(scenario)}")
                st.caption("selected stocks")

        st.subheader("Performance Comparison")
        metrics = scenario["metrics"].copy()
        display = metrics.loc[
            metrics["metric"].isin(
                [
                    "Portfolio Total Return",
                    "Excess Return vs SPY",
                    "Annualized Return",
                    "Annualized Volatility",
                    "Max Drawdown",
                    "Sharpe Ratio",
                    "Average Quarterly Turnover",
                    "Average Holdings Overlap vs Baseline",
                ]
            ),
            ["metric", "display_baseline", "display_custom", "display_spy"],
        ].rename(
            columns={
                "metric": "Metric",
                "display_baseline": "Baseline",
                "display_custom": "Custom Scenario",
                "display_spy": "SPY",
            }
        )
        st.dataframe(display, width="stretch", hide_index=True)

        st.subheader("Baseline vs Custom Scenario NAV")
        nav = scenario["comparison_nav"].copy()
        nav["date"] = pd.to_datetime(nav["date"])
        nav = nav.set_index("date").rename(
            columns={
                "baseline_nav": "Baseline Portfolio NAV",
                "custom_nav": "Custom Scenario NAV",
                "spy_nav": "SPY NAV",
            }
        )
        st.line_chart(nav)

        st.subheader("Quarterly Custom Scenario Summary")
        periods = scenario["period_summary"].copy().rename(
            columns={
                "formation_date": "Formation Date",
                "holding_start_date": "Holding Start",
                "holding_end_date": "Holding End",
                "selected_tickers": "Selected Tickers",
                "custom_period_return": "Custom Return",
                "benchmark_period_return": "SPY Return",
                "custom_excess_period_return": "Excess Return",
                "turnover": "Turnover",
                "number_of_holdings": "Holdings",
            }
        )
        st.dataframe(
            periods[
                [
                    "Formation Date",
                    "Holding Start",
                    "Holding End",
                    "Holdings",
                    "Selected Tickers",
                    "Custom Return",
                    "SPY Return",
                    "Excess Return",
                    "Turnover",
                ]
            ].style.format(
                {
                    "Custom Return": "{:.2%}",
                    "SPY Return": "{:.2%}",
                    "Excess Return": "{:.2%}",
                    "Turnover": "{:.2%}",
                },
                na_rep="N/A",
            ),
            width="stretch",
            hide_index=True,
        )

        st.subheader("Scenario Downloads")
        for name, path in scenario["output_paths"].items():
            if path.is_file():
                st.download_button(
                    f"Download {name.replace('_', ' ').title()}",
                    data=path.read_bytes(),
                    file_name=path.name,
                    mime="text/csv",
                    width="stretch",
                )

with diagnostics_tab:
    try:
        baseline_outputs = load_baseline_outputs()
    except ScenarioDataError:
        st.warning("Please run the historical simulation first.")
    else:
        scenario = current_scenario()
        weights = scenario_weights(scenario) if scenario is not None else {
            column: 0.25 for column in BASELINE_FACTOR_SCORE_COLUMNS
        }
        selected_factor_columns = [
            column for column in FACTOR_SCORE_COLUMNS if weights.get(column, 0.0) > 0
        ] or BASELINE_FACTOR_SCORE_COLUMNS
        optional_selected = any(column in OPTIONAL_FACTOR_SCORE_COLUMNS for column in selected_factor_columns)
        diagnostics = write_diagnostics_outputs(
            baseline_outputs,
            weights=weights,
            factor_columns=selected_factor_columns if optional_selected else BASELINE_FACTOR_SCORE_COLUMNS,
        )

        st.subheader("Factor Correlation")
        if optional_selected:
            st.caption("Correlation matrix includes optional factors selected in the current custom scenario.")
        correlation_mode = st.selectbox("Correlation View", ["Average", "By Formation Date"])
        if correlation_mode == "Average":
            matrix = diagnostics.correlation_average.pivot(
                index="factor_1",
                columns="factor_2",
                values="average_correlation",
            )
        else:
            date_options = sorted(diagnostics.correlation_by_date["formation_date"].astype(str).unique())
            selected_date = st.selectbox("Formation Date", date_options, key="diagnostic_corr_date")
            frame = diagnostics.correlation_by_date.loc[
                diagnostics.correlation_by_date["formation_date"].astype(str).eq(selected_date)
            ]
            matrix = frame.pivot(index="factor_1", columns="factor_2", values="correlation")
        st.dataframe(matrix.style.format("{:.2f}"), width="stretch")

        st.subheader("Factor Contribution")
        contribution_source = "Custom Scenario" if scenario is not None else "Baseline"
        contribution_frame = (
            factor_contributions(
                scenario["selections"],
                weights,
                "Custom Factor Scenario",
                "custom_composite_score",
            )
            if scenario is not None
            else diagnostics.contribution_baseline
        )
        contribution_dates = sorted(contribution_frame["formation_date"].astype(str).unique())
        contribution_date = st.selectbox("Contribution Formation Date", contribution_dates)
        contribution = contribution_frame.loc[
            contribution_frame["formation_date"].astype(str).eq(contribution_date)
        ].copy()
        rank_source = scenario["selections"] if scenario is not None else baseline_outputs["selections"]
        ranks = rank_source.loc[
            rank_source["formation_date"].astype(str).eq(contribution_date),
            ["ticker", "rank"],
        ]
        contribution = contribution.merge(ranks, on="ticker", how="left")
        contribution_column_map = {
            f"{column.removesuffix('_score')}_contribution": f"{FACTOR_LABELS[column]} Contribution"
            for column in FACTOR_SCORE_COLUMNS
            if f"{column.removesuffix('_score')}_contribution" in contribution.columns
            and (column in selected_factor_columns or contribution_source == "Baseline")
        }
        contribution_display = contribution.rename(
            columns={
                "rank": "Rank",
                "ticker": "Ticker",
                "company_name": "Company",
                **contribution_column_map,
                "composite_score": "Composite",
                "main_positive_drivers": "Main Drivers",
                "weak_factors": "Weak Factors",
            }
        ).sort_values("Rank")
        contribution_columns = list(contribution_column_map.values())
        st.dataframe(
            contribution_display[
                [
                    "Rank",
                    "Ticker",
                    "Company",
                    *contribution_columns,
                    "Composite",
                    "Main Drivers",
                    "Weak Factors",
                ]
            ].style.format(
                {
                    "Rank": "{:.0f}",
                    **{column: "{:.3f}" for column in contribution_columns},
                    "Composite": "{:.3f}",
                },
                na_rep="N/A",
            ),
            width="stretch",
            hide_index=True,
        )
        st.caption(
            "Contribution columns multiply each selected stock's factor score "
            "by the selected scenario factor weight. They explain the composite "
            "rank, not a realized return attribution."
        )
        st.info(
            "Optional factor rationale: Leverage Risk adds a balance-sheet risk "
            "control because ROE can look high when leverage is high. "
            "Profitability Variant complements ROE with ROIC or ROA, giving "
            "another view of capital efficiency and operating profitability."
        )

with trades_tab:
    try:
        baseline_outputs = load_baseline_outputs()
    except ScenarioDataError:
        st.warning("Please run the historical simulation first.")
    else:
        st.subheader("Rebalance Trade List")
        scenario = current_scenario()
        scenario_options = ["Baseline"]
        if scenario is not None:
            scenario_options.append("Custom Scenario")
        selected_trade_scenario = st.selectbox(
            "Trade List Scenario",
            scenario_options,
            index=len(scenario_options) - 1,
        )
        if scenario is None:
            st.caption("Run a custom factor scenario first to view custom liquidity.")
        use_custom = selected_trade_scenario == "Custom Scenario"
        assumed_aum = st.number_input(
            "Assumed AUM",
            min_value=1_000_000,
            max_value=10_000_000_000,
            value=100_000_000,
            step=5_000_000,
        )
        selection_source = scenario["selections"] if use_custom else baseline_outputs["selections"]
        scenario_name = "Custom Factor Scenario" if use_custom else "Baseline"
        trade_list = create_trade_list(
            selection_source,
            assumed_aum=float(assumed_aum),
            scenario_name=scenario_name,
        )
        trade_list.to_csv(output_path("rebalance_trade_list.csv"), index=False)

        trade_dates = sorted(trade_list["formation_date"].astype(str).unique())
        selected_trade_date = st.selectbox("Select Rebalance Date", trade_dates)
        selected_trades = trade_list.loc[
            trade_list["formation_date"].astype(str).eq(selected_trade_date)
        ].copy()
        gross_notional = float(selected_trades["trade_notional"].abs().sum())
        gross_turnover = gross_notional / float(assumed_aum)

        summary_cols = st.columns(5)
        summary_cols[0].metric("Buys", int(selected_trades["action"].eq("Buy").sum()))
        summary_cols[1].metric("Sells", int(selected_trades["action"].eq("Sell").sum()))
        summary_cols[2].metric("Holds", int(selected_trades["action"].eq("Hold").sum()))
        summary_cols[3].metric("Gross Turnover", percent(gross_turnover))
        summary_cols[4].metric("Gross Notional", f"${gross_notional:,.0f}")

        display = selected_trades.rename(
            columns={
                "formation_date": "Formation Date",
                "previous_formation_date": "Previous Formation Date",
                "ticker": "Ticker",
                "company_name": "Company",
                "previous_weight": "Previous Weight",
                "new_weight": "New Weight",
                "weight_change": "Weight Change",
                "action": "Action",
                "trade_notional": "Trade Notional",
            }
        )
        st.dataframe(
            display[
                [
                    "Formation Date",
                    "Previous Formation Date",
                    "Ticker",
                    "Company",
                    "Action",
                    "Previous Weight",
                    "New Weight",
                    "Weight Change",
                    "Trade Notional",
                ]
            ].style.format(
                {
                    "Previous Weight": "{:.2%}",
                    "New Weight": "{:.2%}",
                    "Weight Change": "{:.2%}",
                    "Trade Notional": "${:,.0f}",
                }
            ),
            width="stretch",
            hide_index=True,
        )
        path = output_path("rebalance_trade_list.csv")
        st.download_button(
            "Download Rebalance Trade List",
            data=path.read_bytes(),
            file_name=path.name,
            mime="text/csv",
            width="stretch",
        )

        st.divider()
        st.subheader("Liquidity Screen")
        st.caption(
            "This screen checks whether rebalance trades are small or large "
            "relative to each stock's normal trading volume. It connects model "
            "portfolio changes with practical trade implementation."
        )
        if not VOLUME_FILE.is_file():
            st.warning(
                "Liquidity data has not been prepared yet. Run: "
                "`python scripts/download_backtest_volume.py`"
            )
        else:
            liquidity_col1, liquidity_col2, liquidity_col3 = st.columns(3)
            with liquidity_col1:
                adtv_window_label = st.selectbox(
                    "ADTV Window",
                    ["30 trading days", "60 trading days", "90 trading days"],
                    index=1,
                )
                adtv_window = int(adtv_window_label.split()[0])
            with liquidity_col2:
                max_participation_label = st.selectbox(
                    "Max Participation for Days-to-Trade",
                    ["5%", "10%", "20%"],
                    index=1,
                )
                max_participation = int(max_participation_label.rstrip("%")) / 100
            with liquidity_col3:
                st.markdown("**Liquidity Scenario**")
                st.caption(scenario_name)

            try:
                liquidity_result = run_liquidity_screen(
                    trade_list,
                    adtv_window=adtv_window,
                    max_participation_rate=max_participation,
                )
                liquidity_rows = liquidity_result.results.loc[
                    liquidity_result.results["formation_date"].astype(str).eq(selected_trade_date)
                ].copy()
                liquidity_summary = liquidity_result.summary.loc[
                    liquidity_result.summary["formation_date"].astype(str).eq(selected_trade_date)
                ].copy()
            except LiquidityDataError as exc:
                st.error(str(exc))
                liquidity_rows = pd.DataFrame()
                liquidity_summary = pd.DataFrame()

            if not liquidity_rows.empty and not liquidity_summary.empty:
                summary_row = liquidity_summary.iloc[0]
                summary_columns = st.columns(6)
                summary_columns[0].metric(
                    "Total Gross Trade Notional",
                    compact_currency(summary_row["total_gross_trade_notional"]),
                )
                summary_columns[1].metric("Easy", int(summary_row["easy_count"]))
                summary_columns[2].metric("Moderate", int(summary_row["moderate_count"]))
                summary_columns[3].metric("Watch", int(summary_row["watch_count"]))
                summary_columns[4].metric("High Risk", int(summary_row["high_risk_count"]))
                summary_columns[5].metric(
                    "Max Days to Trade",
                    number(summary_row["max_days_to_trade"]),
                )
                if int(summary_row["data_unavailable_count"]):
                    st.metric("Data Unavailable", int(summary_row["data_unavailable_count"]))

                st.caption(
                    "Liquidity flags are based on estimated trade participation, "
                    "calculated as trade notional divided by trailing average "
                    "daily dollar volume."
                )
                st.caption(
                    "Easy: trade is <= 2% of ADTV. Moderate: trade is > 2% "
                    "and <= 5% of ADTV. Watch: trade is > 5% and <= 10% of "
                    "ADTV. High Risk: trade is > 10% of ADTV."
                )
                st.caption(
                    "Days to Trade estimates how many days may be needed if "
                    "the trade is limited to the selected maximum participation rate."
                )
                st.caption(
                    "This is a simplified liquidity screen. It uses trailing "
                    "average daily dollar volume and does not model bid-ask "
                    "spread, order book depth, intraday liquidity, or market impact."
                )

                liquidity_display = liquidity_rows.rename(
                    columns={
                        "ticker": "Ticker",
                        "company_name": "Company",
                        "action": "Action",
                        "trade_notional": "Trade Notional",
                        "adtv_window": "ADTV Window",
                        "average_daily_dollar_volume": "Average Daily Dollar Volume",
                        "participation_rate": "Participation",
                        "days_to_trade": "Days to Trade",
                        "liquidity_flag": "Liquidity Flag",
                    }
                )
                liquidity_display["Trade Notional"] = liquidity_display["Trade Notional"].map(compact_currency)
                liquidity_display["Average Daily Dollar Volume"] = liquidity_display[
                    "Average Daily Dollar Volume"
                ].map(compact_currency)
                liquidity_display["Participation"] = liquidity_display["Participation"].map(percent)
                liquidity_display["Days to Trade"] = liquidity_display["Days to Trade"].map(number)
                st.dataframe(
                    liquidity_display[
                        [
                            "Ticker",
                            "Company",
                            "Action",
                            "Trade Notional",
                            "ADTV Window",
                            "Average Daily Dollar Volume",
                            "Participation",
                            "Days to Trade",
                            "Liquidity Flag",
                        ]
                    ].style.map(style_liquidity_flags, subset=["Liquidity Flag"]),
                    width="stretch",
                    hide_index=True,
                )

                download_cols = st.columns(2)
                if LIQUIDITY_RESULTS_FILE.is_file():
                    download_cols[0].download_button(
                        "Download Liquidity Screen Results",
                        data=LIQUIDITY_RESULTS_FILE.read_bytes(),
                        file_name=LIQUIDITY_RESULTS_FILE.name,
                        mime="text/csv",
                        width="stretch",
                    )
                if LIQUIDITY_SUMMARY_FILE.is_file():
                    download_cols[1].download_button(
                        "Download Liquidity Summary",
                        data=LIQUIDITY_SUMMARY_FILE.read_bytes(),
                        file_name=LIQUIDITY_SUMMARY_FILE.name,
                        mime="text/csv",
                        width="stretch",
                    )
