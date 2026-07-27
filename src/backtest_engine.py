"""Simplified quarterly historical simulation for the educational demo."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

from src.factor_engine import normalize_rank_scores


PROJECT_ROOT = Path(__file__).resolve().parents[1]
FUNDAMENTALS_FILE = PROJECT_ROOT / "data" / "processed" / "stock_snapshot_history.csv"
PRICES_FILE = PROJECT_ROOT / "data" / "processed" / "prices_daily_backtest.csv"
BENCHMARK_FILE = PROJECT_ROOT / "data" / "processed" / "benchmark_prices_daily.csv"
OUTPUT_DIR = PROJECT_ROOT / "data" / "processed" / "backtest_outputs"

FORMATION_DATES = [
    "2024-06-30",
    "2024-09-30",
    "2024-12-31",
    "2025-03-31",
    "2025-06-30",
    "2025-09-30",
    "2025-12-31",
    "2026-03-31",
    "2026-06-30",
]
HOLDING_PERIODS = [
    ("2024-06-30", "2024-07-01", "2024-09-30"),
    ("2024-09-30", "2024-10-01", "2024-12-31"),
    ("2024-12-31", "2025-01-01", "2025-03-31"),
    ("2025-03-31", "2025-04-01", "2025-06-30"),
    ("2025-06-30", "2025-07-01", "2025-09-30"),
    ("2025-09-30", "2025-10-01", "2025-12-31"),
    ("2025-12-31", "2026-01-01", "2026-03-31"),
    ("2026-03-31", "2026-04-01", "2026-06-30"),
]
EXCLUDED_TICKERS = {"SPCX", "SPACEX"}
SELECTION_COUNT = 10
MIN_PRICE_OBSERVATIONS = 253
INITIAL_NAV = 100.0

FUNDAMENTAL_COLUMNS = [
    "formation_date",
    "ticker",
    "company_name",
    "pe_ratio",
    "pe_as_of_date",
    "roe_ttm",
    "roe_as_of_date",
    "pe_status",
    "roe_status",
]
PRICE_COLUMNS = ["date", "ticker", "adjusted_close"]

SELECTION_COLUMNS = [
    "formation_date",
    "rank",
    "ticker",
    "company_name",
    "value_raw",
    "momentum_raw",
    "quality_raw",
    "low_volatility_raw",
    "value_score",
    "momentum_score",
    "quality_score",
    "low_volatility_score",
    "composite_score",
    "target_weight",
    "pe_ratio",
    "pe_as_of_date",
    "roe_ttm",
    "roe_as_of_date",
    "pe_status",
    "roe_status",
    "eligibility_notes",
]
ALL_SCORE_COLUMNS = [
    "formation_date",
    "ticker",
    "company_name",
    "eligible_for_formation",
    "eligibility_notes",
    "value_raw",
    "momentum_raw",
    "quality_raw",
    "low_volatility_raw",
    "value_score",
    "momentum_score",
    "quality_score",
    "low_volatility_score",
    "composite_score",
    "rank",
    "selected",
    "target_weight",
    "pe_status",
    "roe_status",
]
DAILY_RETURN_COLUMNS = [
    "date",
    "portfolio_return",
    "benchmark_return",
    "active_return",
    "portfolio_nav",
    "benchmark_nav",
]
PERIOD_COLUMNS = [
    "formation_date",
    "holding_start_date",
    "holding_end_date",
    "selected_tickers",
    "eligible_universe_count",
    "excluded_due_to_price_history_count",
    "missing_pe_count",
    "missing_roe_count",
    "portfolio_period_return",
    "benchmark_period_return",
    "excess_period_return",
    "turnover",
]
METRIC_COLUMNS = ["metric", "value", "display_value"]
AVAILABILITY_COLUMNS = [
    "formation_date",
    "starting_universe_count",
    "eligible_universe_count",
    "excluded_due_to_price_history_count",
    "missing_pe_count",
    "missing_roe_count",
    "notes",
]

ProgressCallback = Callable[[str], None]


class BacktestDataError(ValueError):
    """Raised when prepared backtest inputs fail validation."""


@dataclass
class BacktestResult:
    """Backtest output tables used by scripts and Streamlit."""

    selections_df: pd.DataFrame
    all_scores_df: pd.DataFrame
    daily_returns_df: pd.DataFrame
    period_summary_df: pd.DataFrame
    metrics_df: pd.DataFrame
    availability_summary_df: pd.DataFrame
    output_paths: dict[str, Path]
    warnings: list[str]


def _resolve(path: str | Path) -> Path:
    path = Path(path)
    return path if path.is_absolute() else PROJECT_ROOT / path


def _require_file(path: Path) -> None:
    if not path.is_file():
        raise BacktestDataError(f"Required input file was not found: {path}")


def _require_columns(frame: pd.DataFrame, columns: list[str], label: str) -> None:
    missing = [column for column in columns if column not in frame.columns]
    if missing:
        raise BacktestDataError(f"{label} is missing columns: {', '.join(missing)}")


def load_and_validate_inputs(
    fundamentals_path: str | Path,
    prices_path: str | Path,
    benchmark_path: str | Path,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Load prepared CSV inputs and perform blocking validation checks."""
    fundamentals_path = _resolve(fundamentals_path)
    prices_path = _resolve(prices_path)
    benchmark_path = _resolve(benchmark_path)
    for path in [fundamentals_path, prices_path, benchmark_path]:
        _require_file(path)

    fundamentals = pd.read_csv(fundamentals_path, dtype={"ticker": "string"})
    prices = pd.read_csv(prices_path, dtype={"ticker": "string"})
    benchmark = pd.read_csv(benchmark_path, dtype={"ticker": "string"})
    _require_columns(fundamentals, FUNDAMENTAL_COLUMNS, fundamentals_path.name)
    _require_columns(prices, PRICE_COLUMNS, prices_path.name)
    _require_columns(benchmark, PRICE_COLUMNS, benchmark_path.name)

    fundamentals = fundamentals.copy()
    fundamentals["ticker"] = fundamentals["ticker"].str.strip().str.upper()
    fundamentals["company_name"] = fundamentals["company_name"].astype("string").str.strip()
    fundamentals["formation_date"] = pd.to_datetime(fundamentals["formation_date"], errors="coerce")
    if fundamentals["formation_date"].isna().any():
        raise BacktestDataError("stock_snapshot_history.csv has invalid formation_date values.")

    expected_dates = [pd.Timestamp(date) for date in FORMATION_DATES]
    actual_dates = sorted(fundamentals["formation_date"].dropna().unique())
    if actual_dates != expected_dates:
        raise BacktestDataError("stock_snapshot_history.csv formation dates do not match the expected quarterly dates.")
    if fundamentals["ticker"].nunique() != 49 or len(fundamentals) != 441:
        raise BacktestDataError("stock_snapshot_history.csv must contain 441 rows for 49 tickers and 9 dates.")
    if fundamentals["ticker"].isin(EXCLUDED_TICKERS).any() or fundamentals["company_name"].str.upper().eq("SPACEX").any():
        raise BacktestDataError("SpaceX/SPCX must not appear in stock_snapshot_history.csv.")

    for column in ["pe_as_of_date", "roe_as_of_date"]:
        parsed = pd.to_datetime(fundamentals[column], errors="coerce")
        present = fundamentals[column].notna() & fundamentals[column].astype(str).str.len().gt(0)
        if (parsed[present] > fundamentals.loc[present, "formation_date"]).any():
            raise BacktestDataError(f"{column} contains dates later than formation_date.")

    fundamentals["pe_ratio"] = pd.to_numeric(fundamentals["pe_ratio"], errors="coerce")
    fundamentals["roe_ttm"] = pd.to_numeric(fundamentals["roe_ttm"], errors="coerce")
    if ((fundamentals["pe_ratio"].notna()) & (fundamentals["pe_ratio"] <= 0)).any():
        raise BacktestDataError("Present pe_ratio values must be positive.")
    if fundamentals["roe_ttm"].abs().max(skipna=True) > 10:
        raise BacktestDataError("roe_ttm appears to be stored as percentages rather than decimals.")

    prices = _clean_price_frame(prices, "prices_daily_backtest.csv")
    benchmark = _clean_price_frame(benchmark, "benchmark_prices_daily.csv")
    if prices.duplicated(["ticker", "date"]).any():
        raise BacktestDataError("prices_daily_backtest.csv contains duplicate ticker-date rows.")
    if benchmark.duplicated(["date"]).any():
        raise BacktestDataError("benchmark_prices_daily.csv contains duplicate dates.")
    if set(fundamentals["ticker"].unique()) - set(prices["ticker"].unique()):
        missing = sorted(set(fundamentals["ticker"].unique()) - set(prices["ticker"].unique()))
        raise BacktestDataError("prices_daily_backtest.csv is missing tickers: " + ", ".join(missing))
    if prices["date"].min() > pd.Timestamp("2023-06-02") or prices["date"].max() < pd.Timestamp("2026-06-30"):
        raise BacktestDataError("prices_daily_backtest.csv does not cover the required 2023-06-01 to 2026-06-30 range.")
    if not benchmark["ticker"].eq("SPY").all():
        raise BacktestDataError("benchmark_prices_daily.csv must contain only SPY rows.")
    if benchmark["date"].min() > pd.Timestamp("2024-07-01") or benchmark["date"].max() < pd.Timestamp("2026-06-30"):
        raise BacktestDataError("benchmark_prices_daily.csv does not cover the required holding-period range.")

    return fundamentals, prices, benchmark


def _clean_price_frame(frame: pd.DataFrame, label: str) -> pd.DataFrame:
    cleaned = frame.copy()
    cleaned["ticker"] = cleaned["ticker"].str.strip().str.upper()
    cleaned["date"] = pd.to_datetime(cleaned["date"], errors="coerce")
    cleaned["adjusted_close"] = pd.to_numeric(cleaned["adjusted_close"], errors="coerce")
    if cleaned["date"].isna().any():
        raise BacktestDataError(f"{label} contains invalid date values.")
    if cleaned["adjusted_close"].isna().any() or (cleaned["adjusted_close"] <= 0).any():
        raise BacktestDataError(f"{label} contains missing or non-positive adjusted_close values.")
    return cleaned.sort_values(["ticker", "date"], kind="stable").reset_index(drop=True)


def _ticker_price_history(prices: pd.DataFrame, ticker: str, formation_date: pd.Timestamp) -> pd.DataFrame:
    return prices.loc[
        prices["ticker"].eq(ticker) & prices["date"].le(formation_date)
    ].sort_values("date", kind="stable").reset_index(drop=True)


def _raw_price_factors(ticker_prices: pd.DataFrame) -> tuple[float, float] | None:
    if len(ticker_prices) < MIN_PRICE_OBSERVATIONS:
        return None
    adjusted = ticker_prices["adjusted_close"]
    momentum = float(adjusted.iloc[-22] / adjusted.iloc[-253] - 1.0)
    recent = adjusted.iloc[-253:]
    returns = recent.pct_change(fill_method=None).dropna()
    if len(returns) != 252:
        return None
    low_volatility = float(returns.std(ddof=1) * np.sqrt(252))
    return momentum, low_volatility


def _score_one_formation(
    formation: pd.DataFrame,
    prices: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    formation_date = pd.Timestamp(formation["formation_date"].iloc[0])
    rows = []
    for row in formation.sort_values("ticker").itertuples(index=False):
        ticker_prices = _ticker_price_history(prices, row.ticker, formation_date)
        price_factors = _raw_price_factors(ticker_prices)
        eligible = price_factors is not None
        notes = []
        momentum = np.nan
        low_volatility = np.nan
        if eligible:
            momentum, low_volatility = price_factors
        else:
            notes.append("insufficient price history for momentum / low volatility")

        value_raw = 1.0 / row.pe_ratio if pd.notna(row.pe_ratio) and row.pe_ratio > 0 else np.nan
        if pd.isna(value_raw):
            notes.append("P/E unavailable; Value score will be neutral")
        quality_original = float(row.roe_ttm) if pd.notna(row.roe_ttm) else np.nan
        if pd.isna(quality_original):
            notes.append("ROE unavailable; Quality score will be neutral")

        rows.append(
            {
                "formation_date": formation_date.strftime("%Y-%m-%d"),
                "ticker": row.ticker,
                "company_name": row.company_name,
                "eligible_for_formation": eligible,
                "eligibility_notes": "; ".join(notes) if notes else "eligible",
                "value_raw": value_raw if eligible else np.nan,
                "momentum_raw": momentum if eligible else np.nan,
                "quality_original": quality_original if eligible else np.nan,
                "low_volatility_raw": low_volatility if eligible else np.nan,
                "pe_ratio": row.pe_ratio,
                "pe_as_of_date": row.pe_as_of_date,
                "roe_ttm": row.roe_ttm,
                "roe_as_of_date": row.roe_as_of_date,
                "pe_status": row.pe_status,
                "roe_status": row.roe_status,
            }
        )

    scored = pd.DataFrame(rows)
    eligible_mask = scored["eligible_for_formation"]
    valid_quality = scored.loc[eligible_mask, "quality_original"].dropna()
    scored["quality_raw"] = np.nan
    if not valid_quality.empty:
        lower = float(valid_quality.quantile(0.05))
        upper = float(valid_quality.quantile(0.95))
        scored.loc[eligible_mask, "quality_raw"] = scored.loc[
            eligible_mask, "quality_original"
        ].clip(lower=lower, upper=upper)

    scored["value_score"] = np.nan
    scored["momentum_score"] = np.nan
    scored["quality_score"] = np.nan
    scored["low_volatility_score"] = np.nan
    scored.loc[eligible_mask, "value_score"] = normalize_rank_scores(
        scored.loc[eligible_mask, "value_raw"], higher_is_better=True
    ).fillna(0.0)
    scored.loc[eligible_mask, "momentum_score"] = normalize_rank_scores(
        scored.loc[eligible_mask, "momentum_raw"], higher_is_better=True
    )
    scored.loc[eligible_mask, "quality_score"] = normalize_rank_scores(
        scored.loc[eligible_mask, "quality_raw"], higher_is_better=True
    ).fillna(0.0)
    scored.loc[eligible_mask, "low_volatility_score"] = normalize_rank_scores(
        scored.loc[eligible_mask, "low_volatility_raw"], higher_is_better=False
    )

    factor_scores = ["value_score", "momentum_score", "quality_score", "low_volatility_score"]
    scored["composite_score"] = np.nan
    scored.loc[eligible_mask, "composite_score"] = scored.loc[
        eligible_mask, factor_scores
    ].sum(axis=1, min_count=4) * 0.25

    ranked = scored.loc[eligible_mask].sort_values(
        ["composite_score", "ticker"],
        ascending=[False, True],
        na_position="last",
        kind="stable",
    )
    scored["rank"] = np.nan
    scored.loc[ranked.index, "rank"] = np.arange(1, len(ranked) + 1)
    scored["selected"] = False
    selected_indexes = ranked.head(SELECTION_COUNT).index
    scored.loc[selected_indexes, "selected"] = True
    scored["target_weight"] = np.where(scored["selected"], 1.0 / SELECTION_COUNT, 0.0)

    all_scores = scored[ALL_SCORE_COLUMNS].copy()
    selections = scored.loc[scored["selected"]].copy()
    selections["target_weight"] = 1.0 / SELECTION_COUNT
    selections = selections.sort_values("rank", kind="stable")
    return all_scores, selections[SELECTION_COLUMNS]


def calculate_all_scores(
    fundamentals: pd.DataFrame,
    prices: pd.DataFrame,
    progress_callback: ProgressCallback | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Calculate raw factors, normalized scores, selections, and availability."""
    all_frames = []
    selection_frames = []
    availability_rows = []
    for formation_date in FORMATION_DATES:
        if progress_callback is not None:
            progress_callback(f"Processing formation date {formation_date}...")
        formation = fundamentals.loc[
            fundamentals["formation_date"].eq(pd.Timestamp(formation_date))
        ].copy()
        scores, selections = _score_one_formation(formation, prices)
        if formation_date == FORMATION_DATES[-1]:
            suffix = "no following full holding period in current dataset"
            selections["eligibility_notes"] = selections["eligibility_notes"].where(
                selections["eligibility_notes"].ne("eligible"),
                "",
            )
            selections["eligibility_notes"] = selections["eligibility_notes"].apply(
                lambda note: f"{note}; {suffix}" if note else suffix
            )
        all_frames.append(scores)
        selection_frames.append(selections)
        availability_rows.append(
            {
                "formation_date": formation_date,
                "starting_universe_count": len(formation),
                "eligible_universe_count": int(scores["eligible_for_formation"].sum()),
                "excluded_due_to_price_history_count": int((~scores["eligible_for_formation"]).sum()),
                "missing_pe_count": int(scores["pe_status"].ne("valid").sum()),
                "missing_roe_count": int(scores["roe_status"].ne("valid").sum()),
                "notes": "; ".join(
                    scores.loc[~scores["eligible_for_formation"], "ticker"].tolist()
                )
                or "No price-history exclusions",
            }
        )
    return (
        pd.concat(selection_frames, ignore_index=True),
        pd.concat(all_frames, ignore_index=True),
        pd.DataFrame(availability_rows, columns=AVAILABILITY_COLUMNS),
    )


def _period_price_matrix(
    prices: pd.DataFrame,
    tickers: list[str],
    start: str,
    end: str,
) -> pd.DataFrame:
    period = prices.loc[
        prices["ticker"].isin(tickers)
        & prices["date"].between(pd.Timestamp(start), pd.Timestamp(end))
    ]
    matrix = period.pivot(index="date", columns="ticker", values="adjusted_close").sort_index()
    matrix = matrix.dropna(axis=1)
    return matrix


def calculate_returns(
    selections: pd.DataFrame,
    all_scores: pd.DataFrame,
    prices: pd.DataFrame,
    benchmark: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Calculate buy-and-hold quarterly returns and chained NAVs."""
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
            raise BacktestDataError(f"No selected stock prices found for holding period {start} to {end}.")
        tickers = list(matrix.columns)
        normalized = matrix.divide(matrix.iloc[0])
        portfolio_value = normalized.mean(axis=1) * portfolio_nav_start
        portfolio_returns = portfolio_value.pct_change().fillna(0.0)

        benchmark_window = benchmark_series.loc[
            benchmark_series.index.to_series().between(pd.Timestamp(start), pd.Timestamp(end))
        ]
        if benchmark_window.empty:
            raise BacktestDataError(f"No SPY prices found for holding period {start} to {end}.")
        benchmark_value = benchmark_window.divide(benchmark_window.iloc[0]) * benchmark_nav_start
        benchmark_returns = benchmark_value.pct_change().fillna(0.0)

        combined = pd.DataFrame(
            {
                "portfolio_return": portfolio_returns,
                "portfolio_nav": portfolio_value,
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
        combined["active_return"] = combined["portfolio_return"] - combined["benchmark_return"]
        combined = combined.reset_index().rename(columns={"date": "date"})
        daily_frames.append(combined[DAILY_RETURN_COLUMNS])

        current_selected = set(tickers)
        if previous_selected is None:
            turnover = np.nan
        else:
            overlap_weight = len(previous_selected & current_selected) / SELECTION_COUNT
            turnover = 1.0 - overlap_weight
        previous_selected = current_selected

        period_scores = all_scores.loc[all_scores["formation_date"].eq(formation_date)]
        period_rows.append(
            {
                "formation_date": formation_date,
                "holding_start_date": start,
                "holding_end_date": end,
                "selected_tickers": ", ".join(tickers),
                "eligible_universe_count": int(period_scores["eligible_for_formation"].sum()),
                "excluded_due_to_price_history_count": int((~period_scores["eligible_for_formation"]).sum()),
                "missing_pe_count": int(period_scores["pe_status"].ne("valid").sum()),
                "missing_roe_count": int(period_scores["roe_status"].ne("valid").sum()),
                "portfolio_period_return": float(portfolio_value.iloc[-1] / portfolio_value.iloc[0] - 1.0),
                "benchmark_period_return": float(benchmark_value.iloc[-1] / benchmark_value.iloc[0] - 1.0),
                "excess_period_return": float(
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
    return daily[DAILY_RETURN_COLUMNS].reset_index(drop=True), pd.DataFrame(period_rows, columns=PERIOD_COLUMNS)


def _annualized_return(total_return: float, observations: int) -> float:
    if observations <= 0 or pd.isna(total_return):
        return np.nan
    return float((1.0 + total_return) ** (252.0 / observations) - 1.0)


def _fmt_pct(value: float | int | None) -> str:
    return "N/A" if pd.isna(value) else f"{float(value):.2%}"


def _fmt_num(value: float | int | None) -> str:
    return "N/A" if pd.isna(value) else f"{float(value):.2f}"


def calculate_metrics(daily: pd.DataFrame, periods: pd.DataFrame) -> pd.DataFrame:
    """Calculate total, annualized, risk, and benchmark-relative metrics."""
    portfolio_returns = pd.to_numeric(daily["portfolio_return"], errors="coerce")
    benchmark_returns = pd.to_numeric(daily["benchmark_return"], errors="coerce")
    portfolio_nav = pd.to_numeric(daily["portfolio_nav"], errors="coerce")
    benchmark_nav = pd.to_numeric(daily["benchmark_nav"], errors="coerce")
    observations = max(len(daily) - 1, 0)

    portfolio_total = float(portfolio_nav.iloc[-1] / INITIAL_NAV - 1.0)
    benchmark_total = float(benchmark_nav.iloc[-1] / INITIAL_NAV - 1.0)
    portfolio_annualized = _annualized_return(portfolio_total, observations)
    benchmark_annualized = _annualized_return(benchmark_total, observations)
    portfolio_vol = float(portfolio_returns.std(ddof=1) * np.sqrt(252))
    benchmark_vol = float(benchmark_returns.std(ddof=1) * np.sqrt(252))
    drawdown = portfolio_nav / portfolio_nav.cummax() - 1.0
    max_drawdown = float(drawdown.min())
    sharpe = portfolio_annualized / portfolio_vol if portfolio_vol else np.nan
    active = portfolio_returns - benchmark_returns
    tracking_error = float(active.std(ddof=1) * np.sqrt(252))
    information_ratio = (
        (portfolio_annualized - benchmark_annualized) / tracking_error
        if tracking_error
        else np.nan
    )
    correlation = float(portfolio_returns.corr(benchmark_returns))
    benchmark_variance = float(benchmark_returns.var(ddof=1))
    beta = (
        float(np.cov(portfolio_returns, benchmark_returns, ddof=1)[0, 1] / benchmark_variance)
        if benchmark_variance
        else np.nan
    )
    average_turnover = float(pd.to_numeric(periods["turnover"], errors="coerce").mean())

    metrics = [
        ("Portfolio Total Return", portfolio_total, _fmt_pct(portfolio_total)),
        ("SPY Total Return", benchmark_total, _fmt_pct(benchmark_total)),
        ("Excess Return", portfolio_total - benchmark_total, _fmt_pct(portfolio_total - benchmark_total)),
        ("Portfolio Annualized Return", portfolio_annualized, _fmt_pct(portfolio_annualized)),
        ("SPY Annualized Return", benchmark_annualized, _fmt_pct(benchmark_annualized)),
        ("Portfolio Annualized Volatility", portfolio_vol, _fmt_pct(portfolio_vol)),
        ("SPY Annualized Volatility", benchmark_vol, _fmt_pct(benchmark_vol)),
        ("Max Drawdown", max_drawdown, _fmt_pct(max_drawdown)),
        ("Sharpe Ratio", sharpe, _fmt_num(sharpe)),
        ("Tracking Error", tracking_error, _fmt_pct(tracking_error)),
        ("Information Ratio", information_ratio, _fmt_num(information_ratio)),
        ("Correlation vs SPY", correlation, _fmt_num(correlation)),
        ("Beta vs SPY", beta, _fmt_num(beta)),
        ("Average Quarterly Turnover", average_turnover, _fmt_pct(average_turnover)),
    ]
    return pd.DataFrame(metrics, columns=METRIC_COLUMNS)


def write_outputs(
    output_dir: str | Path,
    selections: pd.DataFrame,
    all_scores: pd.DataFrame,
    daily: pd.DataFrame,
    periods: pd.DataFrame,
    metrics: pd.DataFrame,
    availability: pd.DataFrame,
) -> dict[str, Path]:
    output_dir = _resolve(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        "selections": output_dir / "backtest_rebalance_selections.csv",
        "all_scores": output_dir / "backtest_all_factor_scores.csv",
        "daily_returns": output_dir / "backtest_daily_returns.csv",
        "period_summary": output_dir / "backtest_period_summary.csv",
        "performance_metrics": output_dir / "backtest_performance_metrics.csv",
        "availability_summary": output_dir / "backtest_data_availability_summary.csv",
        "methodology_note": output_dir / "backtest_methodology_note.md",
    }
    selections.to_csv(paths["selections"], index=False)
    all_scores.to_csv(paths["all_scores"], index=False)
    daily.to_csv(paths["daily_returns"], index=False)
    periods.to_csv(paths["period_summary"], index=False)
    metrics.to_csv(paths["performance_metrics"], index=False)
    availability.to_csv(paths["availability_summary"], index=False)
    paths["methodology_note"].write_text(methodology_note(), encoding="utf-8")
    return paths


def methodology_note() -> str:
    return """# Simplified Quarterly Historical Simulation

This is a simplified backtest prototype for the educational four-factor stock selection demo. It is not a production-grade point-in-time backtest.

## Design

- Universe: current 49-stock demo universe.
- Formation dates: 2024-06-30 through 2026-06-30, quarterly.
- Complete holding periods: 2024-07-01 through 2026-06-30.
- Selection: top 10 stocks by equally weighted four-factor composite score.
- Weighting: equal weight at each rebalance.
- Holding: buy-and-hold within each quarter.
- Benchmark: SPY.
- Transaction cost: 0 bps.

## Factors

- Value: earnings yield, `1 / P/E`.
- Momentum: 12-minus-1 return using adjusted prices approximately 21 and 252 trading days before formation.
- Quality: TTM ROE, winsorized cross-sectionally at the 5th and 95th percentiles before scoring.
- Low Volatility: annualized standard deviation of approximately 252 daily returns. Lower is better.

Scores are rank-normalized from -1 to +1 for each formation date. Missing P/E receives neutral Value score 0. Missing ROE receives neutral Quality score 0. Negative ROE is valid. Tickers without enough price history are excluded only for the affected formation date.

Fundamental inputs are approximated using the latest TTM ratio-table observation with period ending on or before each formation date. This version does not apply a 45-day reporting lag. A production-grade version would use point-in-time fundamentals, reporting lags, historical index membership, delisted securities, transaction costs, liquidity constraints, and more robust corporate-action handling.
"""


def run_quarterly_backtest(
    fundamentals_path: str | Path = FUNDAMENTALS_FILE,
    prices_path: str | Path = PRICES_FILE,
    benchmark_path: str | Path = BENCHMARK_FILE,
    output_dir: str | Path = OUTPUT_DIR,
    progress_callback: ProgressCallback | None = None,
) -> BacktestResult:
    """Run the simplified quarterly historical simulation and write outputs."""
    if progress_callback is not None:
        progress_callback("Loading historical fundamentals...")
    fundamentals, prices, benchmark = load_and_validate_inputs(
        fundamentals_path, prices_path, benchmark_path
    )
    if progress_callback is not None:
        progress_callback("Calculating factor scores...")
    selections, all_scores, availability = calculate_all_scores(
        fundamentals, prices, progress_callback=progress_callback
    )
    if progress_callback is not None:
        progress_callback("Selecting Top 10 portfolio...")
    if progress_callback is not None:
        progress_callback("Calculating quarterly holding-period returns...")
    daily, periods = calculate_returns(selections, all_scores, prices, benchmark)
    if progress_callback is not None:
        progress_callback("Calculating benchmark-relative metrics...")
    metrics = calculate_metrics(daily, periods)
    if progress_callback is not None:
        progress_callback("Writing output files...")
    output_paths = write_outputs(output_dir, selections, all_scores, daily, periods, metrics, availability)
    if progress_callback is not None:
        progress_callback("Historical simulation complete.")
    warnings = availability.loc[
        availability["excluded_due_to_price_history_count"].gt(0), "notes"
    ].tolist()
    return BacktestResult(
        selections_df=selections,
        all_scores_df=all_scores,
        daily_returns_df=daily,
        period_summary_df=periods,
        metrics_df=metrics,
        availability_summary_df=availability,
        output_paths=output_paths,
        warnings=warnings,
    )
