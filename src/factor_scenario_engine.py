"""Factor Lab scenario, diagnostics, and trade-list utilities."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from src.backtest_engine import (
    HOLDING_PERIODS,
    INITIAL_NAV,
    OUTPUT_DIR,
    PRICE_COLUMNS,
    _fmt_num,
    _fmt_pct,
    _period_price_matrix,
    _resolve,
    calculate_metrics,
)
from src.optional_factor_engine import (
    OPTIONAL_FACTOR_SCORE_COLUMNS,
    OPTIONAL_FACTOR_LABELS,
    OptionalFactorDataError,
    load_optional_factor_scores,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCENARIO_DIR = OUTPUT_DIR / "scenarios"
DIAGNOSTICS_DIR = OUTPUT_DIR / "factor_diagnostics"
PRICES_FILE = PROJECT_ROOT / "data" / "processed" / "prices_daily_backtest.csv"
BENCHMARK_FILE = PROJECT_ROOT / "data" / "processed" / "benchmark_prices_daily.csv"

BASELINE_FACTOR_SCORE_COLUMNS = [
    "value_score",
    "momentum_score",
    "quality_score",
    "low_volatility_score",
]
FACTOR_SCORE_COLUMNS = BASELINE_FACTOR_SCORE_COLUMNS + OPTIONAL_FACTOR_SCORE_COLUMNS
FACTOR_LABELS = {
    "value_score": "Value",
    "momentum_score": "Momentum",
    "quality_score": "Quality",
    "low_volatility_score": "Low Volatility",
    **OPTIONAL_FACTOR_LABELS,
}
OPTIONAL_FACTOR_DETAIL_COLUMNS = [
    "leverage_risk_raw",
    "leverage_risk_score",
    "leverage_risk_as_of_date",
    "leverage_risk_status",
    "profitability_raw",
    "profitability_score",
    "profitability_source",
    "profitability_as_of_date",
    "profitability_status",
]
BASELINE_FACTOR_WEIGHTS = {column: 0.25 for column in BASELINE_FACTOR_SCORE_COLUMNS}
SCENARIO_ID = "custom_factor_scenario"


class ScenarioDataError(ValueError):
    """Raised when a custom scenario cannot be calculated safely."""


@dataclass
class ScenarioResult:
    selections: pd.DataFrame
    daily_returns: pd.DataFrame
    period_summary: pd.DataFrame
    metrics: pd.DataFrame
    comparison_nav: pd.DataFrame
    overlap: pd.DataFrame
    output_paths: dict[str, Path]


@dataclass
class DiagnosticsResult:
    correlation_by_date: pd.DataFrame
    correlation_average: pd.DataFrame
    contribution_baseline: pd.DataFrame
    contribution_custom: pd.DataFrame | None
    trade_list: pd.DataFrame
    output_paths: dict[str, Path]


def baseline_paths(output_dir: str | Path = OUTPUT_DIR) -> dict[str, Path]:
    output_dir = _resolve(output_dir)
    return {
        "all_scores": output_dir / "backtest_all_factor_scores.csv",
        "selections": output_dir / "backtest_rebalance_selections.csv",
        "daily_returns": output_dir / "backtest_daily_returns.csv",
        "period_summary": output_dir / "backtest_period_summary.csv",
        "metrics": output_dir / "backtest_performance_metrics.csv",
    }


def require_files(paths: dict[str, Path]) -> None:
    missing = [str(path) for path in paths.values() if not path.is_file()]
    if missing:
        raise ScenarioDataError(
            "Please run the historical simulation first. Missing: " + ", ".join(missing)
        )


def load_baseline_outputs(output_dir: str | Path = OUTPUT_DIR) -> dict[str, pd.DataFrame]:
    paths = baseline_paths(output_dir)
    require_files(paths)
    frames = {name: pd.read_csv(path) for name, path in paths.items()}
    missing = [column for column in BASELINE_FACTOR_SCORE_COLUMNS if column not in frames["all_scores"].columns]
    if missing:
        raise ScenarioDataError("Baseline factor scores are missing: " + ", ".join(missing))
    return frames


def optional_weights_selected(weights: dict[str, float]) -> bool:
    return any(weights.get(column, 0.0) > 0 for column in OPTIONAL_FACTOR_SCORE_COLUMNS)


def add_optional_factor_columns(all_scores: pd.DataFrame, *, required: bool) -> pd.DataFrame:
    frame = all_scores.copy()
    try:
        optional = load_optional_factor_scores()
    except OptionalFactorDataError as exc:
        if required:
            raise ScenarioDataError(str(exc)) from exc
        for column in OPTIONAL_FACTOR_DETAIL_COLUMNS:
            frame[column] = 0.0 if column.endswith("_score") else ""
        return frame

    optional = optional.drop(columns=["company_name"], errors="ignore")
    frame["formation_date"] = frame["formation_date"].astype(str)
    optional["formation_date"] = optional["formation_date"].astype(str)
    merged = frame.merge(optional, on=["formation_date", "ticker"], how="left")
    for column in OPTIONAL_FACTOR_SCORE_COLUMNS:
        merged[column] = pd.to_numeric(merged[column], errors="coerce").fillna(0.0)
    for column in ["leverage_risk_raw", "profitability_raw"]:
        merged[column] = pd.to_numeric(merged[column], errors="coerce")
    for column in [
        "leverage_risk_as_of_date",
        "leverage_risk_status",
        "profitability_source",
        "profitability_as_of_date",
        "profitability_status",
    ]:
        merged[column] = merged[column].fillna("missing")
    return merged


def load_prices() -> tuple[pd.DataFrame, pd.DataFrame]:
    for path in [PRICES_FILE, BENCHMARK_FILE]:
        if not path.is_file():
            raise ScenarioDataError(f"Please run the historical simulation first. Missing: {path}")
    prices = pd.read_csv(PRICES_FILE, dtype={"ticker": "string"})
    benchmark = pd.read_csv(BENCHMARK_FILE, dtype={"ticker": "string"})
    for label, frame in [("prices", prices), ("benchmark", benchmark)]:
        missing = [column for column in PRICE_COLUMNS if column not in frame.columns]
        if missing:
            raise ScenarioDataError(f"{label} file is missing columns: {missing}")
        frame["ticker"] = frame["ticker"].str.strip().str.upper()
        frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
        frame["adjusted_close"] = pd.to_numeric(frame["adjusted_close"], errors="coerce")
        if frame["date"].isna().any() or frame["adjusted_close"].isna().any():
            raise ScenarioDataError(f"{label} file contains invalid dates or prices.")
    return prices, benchmark


def validate_scenario_inputs(weights: dict[str, float], number_of_holdings: int) -> None:
    if number_of_holdings not in {10, 15, 20}:
        raise ScenarioDataError("Number of holdings must be 10, 15, or 20.")
    unknown = sorted(set(weights) - set(FACTOR_SCORE_COLUMNS))
    if unknown:
        raise ScenarioDataError("Unknown selected factors: " + ", ".join(unknown))
    if not any(weight > 0 for weight in weights.values()):
        raise ScenarioDataError("Please select at least one factor.")
    total = sum(weights.values())
    if abs(total - 1.0) > 1e-6:
        raise ScenarioDataError("Please select factor weights that sum to 100%.")


def selected_weight_text(weights: dict[str, float]) -> str:
    parts = [
        f"{FACTOR_LABELS[column]}={weight:.0%}"
        for column, weight in weights.items()
        if weight > 0
    ]
    return "; ".join(parts)


def build_custom_selections(
    all_scores: pd.DataFrame,
    weights: dict[str, float],
    number_of_holdings: int,
    scenario_name: str,
) -> pd.DataFrame:
    rows = []
    selected_weights = selected_weight_text(weights)
    for formation_date, group in all_scores.groupby("formation_date", sort=True):
        eligible = group.loc[group["eligible_for_formation"].astype(bool)].copy()
        for column in FACTOR_SCORE_COLUMNS:
            if column not in eligible.columns:
                eligible[column] = 0.0
            eligible[column] = pd.to_numeric(eligible[column], errors="coerce").fillna(0.0)
        eligible["custom_composite_score"] = sum(
            eligible[column] * weights.get(column, 0.0)
            for column in FACTOR_SCORE_COLUMNS
        ).round(15)
        selected = eligible.sort_values(
            ["custom_composite_score", "ticker"],
            ascending=[False, True],
            kind="stable",
        ).head(number_of_holdings)
        selected = selected.reset_index(drop=True)
        selected["rank"] = np.arange(1, len(selected) + 1)
        selected["target_weight"] = 1.0 / number_of_holdings
        selected["scenario_name"] = scenario_name
        selected["selected_factor_weights"] = selected_weights
        output_columns = [
            "scenario_name",
            "formation_date",
            "rank",
            "ticker",
            "company_name",
            "value_score",
            "momentum_score",
            "quality_score",
            "low_volatility_score",
            "leverage_risk_score",
            "profitability_score",
            "leverage_risk_raw",
            "profitability_raw",
            "profitability_source",
            "custom_composite_score",
            "target_weight",
            "selected_factor_weights",
            "eligibility_notes",
        ]
        for column in output_columns:
            if column not in selected.columns:
                selected[column] = ""
        rows.append(
            selected[output_columns]
        )
    return pd.concat(rows, ignore_index=True)


def calculate_custom_returns(
    selections: pd.DataFrame,
    all_scores: pd.DataFrame,
    prices: pd.DataFrame,
    benchmark: pd.DataFrame,
    number_of_holdings: int,
    scenario_name: str,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    daily_frames = []
    period_rows = []
    portfolio_nav_start = INITIAL_NAV
    benchmark_nav_start = INITIAL_NAV
    previous_selected: set[str] | None = None
    benchmark_series = benchmark.set_index("date")["adjusted_close"].sort_index()

    for formation_date, start, end in HOLDING_PERIODS:
        selected = selections.loc[selections["formation_date"].eq(formation_date)].sort_values("rank")
        tickers = selected["ticker"].tolist()
        matrix = _period_price_matrix(prices, tickers, start, end)
        if matrix.empty:
            raise ScenarioDataError(f"No prices found for custom scenario period {start} to {end}.")
        tickers = list(matrix.columns)
        normalized = matrix.divide(matrix.iloc[0])
        portfolio_value = normalized.mean(axis=1) * portfolio_nav_start
        portfolio_returns = portfolio_value.pct_change().fillna(0.0)

        benchmark_window = benchmark_series.loc[
            benchmark_series.index.to_series().between(pd.Timestamp(start), pd.Timestamp(end))
        ]
        benchmark_value = benchmark_window.divide(benchmark_window.iloc[0]) * benchmark_nav_start
        benchmark_returns = benchmark_value.pct_change().fillna(0.0)
        combined = pd.DataFrame(
            {
                "custom_portfolio_return": portfolio_returns,
                "custom_portfolio_nav": portfolio_value,
            }
        ).join(
            pd.DataFrame(
                {
                    "benchmark_return": benchmark_returns,
                    "benchmark_nav": benchmark_value,
                }
            ),
            how="inner",
        )
        combined["custom_active_return"] = combined["custom_portfolio_return"] - combined["benchmark_return"]
        daily_frames.append(combined.reset_index())

        current_selected = set(tickers)
        turnover = np.nan if previous_selected is None else 1.0 - (len(previous_selected & current_selected) / number_of_holdings)
        previous_selected = current_selected
        period_scores = all_scores.loc[all_scores["formation_date"].eq(formation_date)]
        period_rows.append(
            {
                "scenario_name": scenario_name,
                "formation_date": formation_date,
                "holding_start_date": start,
                "holding_end_date": end,
                "selected_tickers": ", ".join(tickers),
                "eligible_universe_count": int(period_scores["eligible_for_formation"].sum()),
                "number_of_holdings": number_of_holdings,
                "custom_period_return": float(portfolio_value.iloc[-1] / portfolio_value.iloc[0] - 1.0),
                "benchmark_period_return": float(benchmark_value.iloc[-1] / benchmark_value.iloc[0] - 1.0),
                "custom_excess_period_return": float(
                    portfolio_value.iloc[-1] / portfolio_value.iloc[0]
                    - benchmark_value.iloc[-1] / benchmark_value.iloc[0]
                ),
                "turnover": turnover,
            }
        )
        portfolio_nav_start = float(portfolio_value.iloc[-1])
        benchmark_nav_start = float(benchmark_value.iloc[-1])

    daily = pd.concat(daily_frames, ignore_index=True)
    daily = daily.drop_duplicates("date", keep="last").sort_values("date", kind="stable")
    daily["date"] = pd.to_datetime(daily["date"]).dt.strftime("%Y-%m-%d")
    daily = daily[
        [
            "date",
            "custom_portfolio_return",
            "benchmark_return",
            "custom_active_return",
            "custom_portfolio_nav",
            "benchmark_nav",
        ]
    ]
    return daily.reset_index(drop=True), pd.DataFrame(period_rows)


def max_drawdown(nav: pd.Series) -> float:
    nav = pd.to_numeric(nav, errors="coerce")
    return float((nav / nav.cummax() - 1.0).min())


def total_and_annualized(nav: pd.Series, observations: int) -> tuple[float, float]:
    total = float(pd.to_numeric(nav, errors="coerce").iloc[-1] / INITIAL_NAV - 1.0)
    annualized = float((1.0 + total) ** (252.0 / observations) - 1.0) if observations > 0 else np.nan
    return total, annualized


def scenario_metrics(
    baseline_metrics: pd.DataFrame,
    baseline_daily: pd.DataFrame,
    custom_daily: pd.DataFrame,
    custom_periods: pd.DataFrame,
    overlap: pd.DataFrame,
    number_of_holdings: int,
) -> pd.DataFrame:
    base = baseline_metrics.set_index("metric")
    observations = max(len(custom_daily) - 1, 0)
    custom_total, custom_annualized = total_and_annualized(custom_daily["custom_portfolio_nav"], observations)
    spy_total, spy_annualized = total_and_annualized(custom_daily["benchmark_nav"], observations)
    custom_returns = pd.to_numeric(custom_daily["custom_portfolio_return"], errors="coerce")
    spy_returns = pd.to_numeric(custom_daily["benchmark_return"], errors="coerce")
    custom_vol = float(custom_returns.std(ddof=1) * np.sqrt(252))
    spy_vol = float(spy_returns.std(ddof=1) * np.sqrt(252))
    custom_sharpe = custom_annualized / custom_vol if custom_vol else np.nan
    spy_sharpe = spy_annualized / spy_vol if spy_vol else np.nan
    custom_turnover = float(pd.to_numeric(custom_periods["turnover"], errors="coerce").mean())
    baseline_turnover = pd.to_numeric(base.loc["Average Quarterly Turnover", "value"], errors="coerce")
    average_overlap = float(pd.to_numeric(overlap["overlap_percentage"], errors="coerce").mean())

    rows = [
        (
            "Portfolio Total Return",
            base.loc["Portfolio Total Return", "value"],
            custom_total,
            spy_total,
            base.loc["Portfolio Total Return", "display_value"],
            _fmt_pct(custom_total),
            _fmt_pct(spy_total),
        ),
        (
            "SPY Total Return",
            base.loc["SPY Total Return", "value"],
            spy_total,
            spy_total,
            base.loc["SPY Total Return", "display_value"],
            _fmt_pct(spy_total),
            _fmt_pct(spy_total),
        ),
        (
            "Excess Return vs SPY",
            base.loc["Excess Return", "value"],
            custom_total - spy_total,
            np.nan,
            base.loc["Excess Return", "display_value"],
            _fmt_pct(custom_total - spy_total),
            "N/A",
        ),
        (
            "Annualized Return",
            base.loc["Portfolio Annualized Return", "value"],
            custom_annualized,
            spy_annualized,
            base.loc["Portfolio Annualized Return", "display_value"],
            _fmt_pct(custom_annualized),
            _fmt_pct(spy_annualized),
        ),
        (
            "Annualized Volatility",
            base.loc["Portfolio Annualized Volatility", "value"],
            custom_vol,
            spy_vol,
            base.loc["Portfolio Annualized Volatility", "display_value"],
            _fmt_pct(custom_vol),
            _fmt_pct(spy_vol),
        ),
        (
            "Max Drawdown",
            base.loc["Max Drawdown", "value"],
            max_drawdown(custom_daily["custom_portfolio_nav"]),
            max_drawdown(custom_daily["benchmark_nav"]),
            base.loc["Max Drawdown", "display_value"],
            _fmt_pct(max_drawdown(custom_daily["custom_portfolio_nav"])),
            _fmt_pct(max_drawdown(custom_daily["benchmark_nav"])),
        ),
        (
            "Sharpe Ratio",
            base.loc["Sharpe Ratio", "value"],
            custom_sharpe,
            spy_sharpe,
            base.loc["Sharpe Ratio", "display_value"],
            _fmt_num(custom_sharpe),
            _fmt_num(spy_sharpe),
        ),
        (
            "Average Quarterly Turnover",
            baseline_turnover,
            custom_turnover,
            np.nan,
            base.loc["Average Quarterly Turnover", "display_value"],
            _fmt_pct(custom_turnover),
            "N/A",
        ),
        (
            "Number of Holdings",
            10,
            number_of_holdings,
            np.nan,
            "10",
            str(number_of_holdings),
            "N/A",
        ),
        (
            "Average Holdings Overlap vs Baseline",
            1.0,
            average_overlap,
            np.nan,
            "100.00%",
            _fmt_pct(average_overlap),
            "N/A",
        ),
    ]
    return pd.DataFrame(
        rows,
        columns=[
            "metric",
            "baseline_value",
            "custom_value",
            "spy_value",
            "display_baseline",
            "display_custom",
            "display_spy",
        ],
    )


def holdings_overlap(baseline: pd.DataFrame, custom: pd.DataFrame, number_of_holdings: int) -> pd.DataFrame:
    rows = []
    complete_dates = [period[0] for period in HOLDING_PERIODS]
    for formation_date in complete_dates:
        baseline_set = set(baseline.loc[baseline["formation_date"].eq(formation_date), "ticker"])
        custom_set = set(custom.loc[custom["formation_date"].eq(formation_date), "ticker"])
        overlap_count = len(baseline_set & custom_set)
        rows.append(
            {
                "formation_date": formation_date,
                "baseline_selected_tickers": ", ".join(sorted(baseline_set)),
                "custom_selected_tickers": ", ".join(sorted(custom_set)),
                "overlap_count": overlap_count,
                "overlap_percentage": overlap_count / number_of_holdings if number_of_holdings else np.nan,
            }
        )
    return pd.DataFrame(rows)


def comparison_nav(baseline_daily: pd.DataFrame, custom_daily: pd.DataFrame) -> pd.DataFrame:
    left = baseline_daily[["date", "portfolio_nav", "benchmark_nav"]].rename(
        columns={"portfolio_nav": "baseline_nav", "benchmark_nav": "spy_nav"}
    )
    right = custom_daily[["date", "custom_portfolio_nav"]].rename(
        columns={"custom_portfolio_nav": "custom_nav"}
    )
    return left.merge(right, on="date", how="inner")[["date", "baseline_nav", "custom_nav", "spy_nav"]]


def write_scenario_outputs(result: ScenarioResult) -> dict[str, Path]:
    SCENARIO_DIR.mkdir(parents=True, exist_ok=True)
    paths = {
        "selections": SCENARIO_DIR / f"{SCENARIO_ID}_selections.csv",
        "daily_returns": SCENARIO_DIR / f"{SCENARIO_ID}_daily_returns.csv",
        "period_summary": SCENARIO_DIR / f"{SCENARIO_ID}_period_summary.csv",
        "metrics": SCENARIO_DIR / f"{SCENARIO_ID}_metrics.csv",
        "comparison_nav": SCENARIO_DIR / f"{SCENARIO_ID}_comparison_nav.csv",
        "overlap": SCENARIO_DIR / f"{SCENARIO_ID}_holdings_overlap.csv",
    }
    result.selections.to_csv(paths["selections"], index=False)
    result.daily_returns.to_csv(paths["daily_returns"], index=False)
    result.period_summary.to_csv(paths["period_summary"], index=False)
    result.metrics.to_csv(paths["metrics"], index=False)
    result.comparison_nav.to_csv(paths["comparison_nav"], index=False)
    result.overlap.to_csv(paths["overlap"], index=False)
    return paths


def run_factor_scenario(
    weights: dict[str, float],
    number_of_holdings: int,
    scenario_name: str = "Custom Factor Scenario",
    output_dir: str | Path = OUTPUT_DIR,
) -> ScenarioResult:
    validate_scenario_inputs(weights, number_of_holdings)
    baseline = load_baseline_outputs(output_dir)
    scenario_scores = add_optional_factor_columns(
        baseline["all_scores"],
        required=optional_weights_selected(weights),
    )
    prices, benchmark = load_prices()
    selections = build_custom_selections(
        scenario_scores, weights, number_of_holdings, scenario_name
    )
    daily, periods = calculate_custom_returns(
        selections,
        scenario_scores,
        prices,
        benchmark,
        number_of_holdings,
        scenario_name,
    )
    overlap = holdings_overlap(baseline["selections"], selections, number_of_holdings)
    nav = comparison_nav(baseline["daily_returns"], daily)
    metrics = scenario_metrics(
        baseline["metrics"],
        baseline["daily_returns"],
        daily,
        periods,
        overlap,
        number_of_holdings,
    )
    result = ScenarioResult(
        selections=selections,
        daily_returns=daily,
        period_summary=periods,
        metrics=metrics,
        comparison_nav=nav,
        overlap=overlap,
        output_paths={},
    )
    result.output_paths = write_scenario_outputs(result)
    return result


def factor_pairs(factor_columns: list[str]) -> list[tuple[str, str]]:
    return [(left, right) for left in factor_columns for right in factor_columns]


def calculate_factor_correlations(
    all_scores: pd.DataFrame,
    factor_columns: list[str] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    factor_columns = factor_columns or BASELINE_FACTOR_SCORE_COLUMNS
    rows = []
    for formation_date, group in all_scores.loc[all_scores["eligible_for_formation"].astype(bool)].groupby("formation_date"):
        prepared = group.copy()
        for column in factor_columns:
            if column not in prepared.columns:
                prepared[column] = 0.0
            prepared[column] = pd.to_numeric(prepared[column], errors="coerce").fillna(0.0)
        corr = prepared[factor_columns].corr()
        for left, right in factor_pairs(factor_columns):
            rows.append(
                {
                    "formation_date": formation_date,
                    "factor_1": FACTOR_LABELS[left],
                    "factor_2": FACTOR_LABELS[right],
                    "correlation": corr.loc[left, right],
                }
            )
    by_date = pd.DataFrame(rows)
    average = (
        by_date.groupby(["factor_1", "factor_2"], as_index=False)["correlation"]
        .mean()
        .rename(columns={"correlation": "average_correlation"})
    )
    return by_date, average


def driver_lists(row: pd.Series, contribution_columns: list[str]) -> tuple[str, str]:
    labels = {
        f"{column.removesuffix('_score')}_contribution": label
        for column, label in FACTOR_LABELS.items()
    }
    contributions = row[contribution_columns].astype(float).sort_values(ascending=False)
    positive = [labels[index] for index, value in contributions.items() if value > 0][:2]
    weak = [labels[index] for index, _ in contributions.sort_values().items()][:2]
    return ", ".join(positive) if positive else "None", ", ".join(weak)


def factor_contributions(
    selections: pd.DataFrame,
    weights: dict[str, float],
    scenario_name: str,
    composite_column: str,
) -> pd.DataFrame:
    frame = selections.copy()
    frame["scenario_name"] = scenario_name
    selected_columns = [column for column in FACTOR_SCORE_COLUMNS if weights.get(column, 0.0) > 0]
    if not selected_columns:
        selected_columns = BASELINE_FACTOR_SCORE_COLUMNS
    for column in FACTOR_SCORE_COLUMNS:
        if column not in frame.columns:
            frame[column] = 0.0
        contribution_column = f"{column.removesuffix('_score')}_contribution"
        frame[contribution_column] = pd.to_numeric(frame[column], errors="coerce").fillna(0.0) * weights.get(column, 0.0)
    if composite_column not in frame.columns and "composite_score" in frame.columns:
        composite_column = "composite_score"
    contribution_columns = [
        f"{column.removesuffix('_score')}_contribution"
        for column in selected_columns
    ]
    drivers = frame.apply(lambda row: driver_lists(row, contribution_columns), axis=1)
    frame["main_positive_drivers"] = [item[0] for item in drivers]
    frame["weak_factors"] = [item[1] for item in drivers]
    frame["composite_score"] = frame[composite_column]
    output_columns = [
        "scenario_name",
        "formation_date",
        "ticker",
        "company_name",
        *FACTOR_SCORE_COLUMNS,
        *[f"{column.removesuffix('_score')}_contribution" for column in FACTOR_SCORE_COLUMNS],
        "composite_score",
        "main_positive_drivers",
        "weak_factors",
    ]
    return frame[output_columns]


def create_trade_list(
    selections: pd.DataFrame,
    assumed_aum: float = 100_000_000,
    scenario_name: str = "Baseline",
) -> pd.DataFrame:
    rows = []
    dates = sorted(selections["formation_date"].astype(str).unique())
    for previous_date, current_date in zip(dates, dates[1:]):
        previous = selections.loc[selections["formation_date"].astype(str).eq(previous_date)]
        current = selections.loc[selections["formation_date"].astype(str).eq(current_date)]
        companies = pd.concat([previous[["ticker", "company_name"]], current[["ticker", "company_name"]]]).drop_duplicates("ticker")
        previous_weights = previous.set_index("ticker")["target_weight"].to_dict()
        current_weights = current.set_index("ticker")["target_weight"].to_dict()
        for row in companies.sort_values("ticker").itertuples(index=False):
            previous_weight = float(previous_weights.get(row.ticker, 0.0))
            new_weight = float(current_weights.get(row.ticker, 0.0))
            change = new_weight - previous_weight
            if previous_weight == 0 and new_weight > 0:
                action = "Buy"
            elif previous_weight > 0 and new_weight == 0:
                action = "Sell"
            elif previous_weight > 0 and new_weight > previous_weight:
                action = "Increase"
            elif previous_weight > 0 and new_weight < previous_weight:
                action = "Reduce"
            else:
                action = "Hold"
            rows.append(
                {
                    "scenario_name": scenario_name,
                    "formation_date": current_date,
                    "previous_formation_date": previous_date,
                    "ticker": row.ticker,
                    "company_name": row.company_name,
                    "previous_weight": previous_weight,
                    "new_weight": new_weight,
                    "weight_change": change,
                    "action": action,
                    "assumed_aum": assumed_aum,
                    "trade_notional": change * assumed_aum,
                }
            )
    return pd.DataFrame(rows)


def write_diagnostics_outputs(
    baseline: dict[str, pd.DataFrame],
    custom_result: ScenarioResult | None = None,
    weights: dict[str, float] | None = None,
    factor_columns: list[str] | None = None,
    assumed_aum: float = 100_000_000,
) -> DiagnosticsResult:
    DIAGNOSTICS_DIR.mkdir(parents=True, exist_ok=True)
    factor_columns = factor_columns or BASELINE_FACTOR_SCORE_COLUMNS
    diagnostic_scores = add_optional_factor_columns(
        baseline["all_scores"],
        required=any(column in OPTIONAL_FACTOR_SCORE_COLUMNS for column in factor_columns),
    )
    by_date, average = calculate_factor_correlations(diagnostic_scores, factor_columns)
    baseline_contrib = factor_contributions(
        baseline["selections"],
        BASELINE_FACTOR_WEIGHTS,
        "Baseline",
        "composite_score",
    )
    custom_contrib = None
    if custom_result is not None and weights is not None:
        custom_contrib = factor_contributions(
            custom_result.selections,
            weights,
            "Custom Factor Scenario",
            "custom_composite_score",
        )
    trade_list = create_trade_list(baseline["selections"], assumed_aum=assumed_aum)
    paths = {
        "correlation_by_date": DIAGNOSTICS_DIR / "factor_correlation_by_date.csv",
        "correlation_average": DIAGNOSTICS_DIR / "factor_correlation_average.csv",
        "contribution_baseline": DIAGNOSTICS_DIR / "factor_contribution_baseline.csv",
        "trade_list": OUTPUT_DIR / "rebalance_trade_list.csv",
    }
    by_date.to_csv(paths["correlation_by_date"], index=False)
    average.to_csv(paths["correlation_average"], index=False)
    baseline_contrib.to_csv(paths["contribution_baseline"], index=False)
    if custom_contrib is not None:
        paths["contribution_custom"] = DIAGNOSTICS_DIR / "factor_contribution_custom.csv"
        custom_contrib.to_csv(paths["contribution_custom"], index=False)
    trade_list.to_csv(paths["trade_list"], index=False)
    return DiagnosticsResult(
        correlation_by_date=by_date,
        correlation_average=average,
        contribution_baseline=baseline_contrib,
        contribution_custom=custom_contrib,
        trade_list=trade_list,
        output_paths=paths,
    )


def write_custom_contribution(custom_result: ScenarioResult, weights: dict[str, float]) -> pd.DataFrame:
    DIAGNOSTICS_DIR.mkdir(parents=True, exist_ok=True)
    contribution = factor_contributions(
        custom_result.selections,
        weights,
        "Custom Factor Scenario",
        "custom_composite_score",
    )
    contribution.to_csv(DIAGNOSTICS_DIR / "factor_contribution_custom.csv", index=False)
    return contribution
