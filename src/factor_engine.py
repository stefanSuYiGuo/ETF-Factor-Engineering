"""Deterministic raw-factor calculations for the educational stock demo."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT_FILE = PROJECT_ROOT / "data" / "manual" / "stock_snapshot.csv"
PRICES_FILE = PROJECT_ROOT / "data" / "processed" / "prices_daily.csv"
OUTPUT_FILE = PROJECT_ROOT / "outputs" / "factor_raw_results.csv"
SCORES_OUTPUT_FILE = PROJECT_ROOT / "outputs" / "factor_scores.csv"
PORTFOLIO_OUTPUT_FILE = PROJECT_ROOT / "outputs" / "selected_portfolio.csv"

SELECTION_DATE = pd.Timestamp("2026-06-30")
EXCLUDED_TICKER = "SPCX"
EXPECTED_UNIVERSE_SIZE = 49
MIN_PRICE_OBSERVATIONS = 253

SNAPSHOT_COLUMNS = {
    "ticker",
    "company_name",
    "pe_ratio",
    "pe_as_of_date",
    "roe_ttm",
    "roe_as_of_date",
}
PRICE_COLUMNS = {"date", "ticker", "adjusted_close"}
OUTPUT_COLUMNS = ["ticker", "value", "momentum", "quality", "low_volatility"]
SCORE_COLUMNS = [
    "ticker",
    "value_score",
    "momentum_score",
    "quality_score",
    "low_volatility_score",
    "composite_score",
    "rank",
]
PORTFOLIO_COLUMNS = [
    "rank",
    "ticker",
    "value_score",
    "momentum_score",
    "quality_score",
    "low_volatility_score",
    "composite_score",
    "portfolio_weight",
]

ProgressCallback = Callable[[int, int, str], None]


class FactorDataError(ValueError):
    """Raised when an input file cannot safely support factor calculation."""


@dataclass
class FactorCalculationResult:
    """Public factor values plus internal audit data and nonfatal warnings."""

    factors: pd.DataFrame
    quality_audit: pd.DataFrame
    warnings: list[str]


@dataclass
class PortfolioSelectionResult:
    """Normalized scores for all stocks and the selected equal-weight portfolio."""

    scores: pd.DataFrame
    selected_portfolio: pd.DataFrame


def _require_file(path: Path) -> None:
    if not path.is_file():
        raise FactorDataError(f"Required data file was not found: {path}")


def _require_columns(
    frame: pd.DataFrame,
    required: set[str],
    file_label: str,
) -> None:
    missing = sorted(required - set(frame.columns))
    if missing:
        raise FactorDataError(
            f"{file_label} is missing required columns: {', '.join(missing)}"
        )


def load_calculation_data(
    snapshot_path: Path = SNAPSHOT_FILE,
    prices_path: Path = PRICES_FILE,
    selection_date: pd.Timestamp = SELECTION_DATE,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Load, validate, and prepare the 49-company calculation inputs."""
    _require_file(snapshot_path)
    _require_file(prices_path)

    snapshot = pd.read_csv(snapshot_path, dtype="string", keep_default_na=False)
    prices = pd.read_csv(prices_path, dtype="string", keep_default_na=False)
    _require_columns(snapshot, SNAPSHOT_COLUMNS, snapshot_path.name)
    _require_columns(prices, PRICE_COLUMNS, prices_path.name)

    snapshot = snapshot.copy()
    snapshot["ticker"] = snapshot["ticker"].str.strip().str.upper()
    snapshot["company_name"] = snapshot["company_name"].str.strip()
    if snapshot["ticker"].eq("").any():
        raise FactorDataError("stock_snapshot.csv contains a blank ticker.")
    if snapshot["ticker"].duplicated().any():
        duplicates = sorted(snapshot.loc[snapshot["ticker"].duplicated(), "ticker"])
        raise FactorDataError(
            "stock_snapshot.csv contains duplicate tickers: "
            + ", ".join(duplicates)
        )

    excluded = snapshot["ticker"].eq(EXCLUDED_TICKER) | snapshot[
        "company_name"
    ].str.casefold().eq("spacex")
    snapshot = snapshot.loc[~excluded].reset_index(drop=True)
    if len(snapshot) != EXPECTED_UNIVERSE_SIZE:
        raise FactorDataError(
            "The effective calculation universe contains "
            f"{len(snapshot)} companies; expected {EXPECTED_UNIVERSE_SIZE}."
        )
    if snapshot["ticker"].eq(EXCLUDED_TICKER).any():
        raise FactorDataError("SPCX must not enter the calculation universe.")

    snapshot["pe_ratio"] = pd.to_numeric(snapshot["pe_ratio"], errors="coerce")
    snapshot["roe_ttm"] = pd.to_numeric(snapshot["roe_ttm"], errors="coerce")

    prices = prices.copy()
    prices["ticker"] = prices["ticker"].str.strip().str.upper()
    if prices["ticker"].eq("").any():
        raise FactorDataError("prices_daily.csv contains a blank ticker.")

    parsed_dates = pd.to_datetime(prices["date"], errors="coerce")
    invalid_dates = int(parsed_dates.isna().sum())
    if invalid_dates:
        raise FactorDataError(
            f"prices_daily.csv contains {invalid_dates} invalid date value(s)."
        )
    prices["date"] = parsed_dates

    adjusted_close = pd.to_numeric(prices["adjusted_close"], errors="coerce")
    invalid_prices = int(adjusted_close.isna().sum())
    non_positive_prices = int((adjusted_close.notna() & adjusted_close.le(0)).sum())
    if invalid_prices or non_positive_prices:
        raise FactorDataError(
            "prices_daily.csv contains invalid adjusted prices "
            f"(missing/non-numeric: {invalid_prices}; non-positive: "
            f"{non_positive_prices})."
        )
    prices["adjusted_close"] = adjusted_close

    duplicate_count = int(prices.duplicated(["ticker", "date"]).sum())
    if duplicate_count:
        raise FactorDataError(
            f"prices_daily.csv contains {duplicate_count} duplicate ticker-date row(s)."
        )

    prices = prices.loc[prices["date"].le(selection_date)].copy()
    prices = prices.sort_values(["ticker", "date"], kind="stable").reset_index(
        drop=True
    )
    return snapshot, prices


def _calculate_ticker(
    snapshot_row: pd.Series,
    ticker_prices: pd.DataFrame,
) -> tuple[dict[str, float | str], list[str]]:
    """Calculate the four raw inputs for one ticker without scoring or ranking."""
    ticker = str(snapshot_row["ticker"])
    warnings: list[str] = []

    pe_ratio = snapshot_row["pe_ratio"]
    if pd.notna(pe_ratio) and float(pe_ratio) > 0:
        value = 1.0 / float(pe_ratio)
    else:
        value = np.nan
        warnings.append(f"{ticker}: Value is unavailable because P/E is missing or non-positive.")

    quality_original = (
        float(snapshot_row["roe_ttm"])
        if pd.notna(snapshot_row["roe_ttm"])
        else np.nan
    )
    if pd.isna(quality_original):
        warnings.append(f"{ticker}: Quality is unavailable because TTM ROE is missing.")

    ticker_prices = ticker_prices.sort_values("date", kind="stable").reset_index(
        drop=True
    )
    if len(ticker_prices) < MIN_PRICE_OBSERVATIONS:
        momentum = np.nan
        low_volatility = np.nan
        warnings.append(
            f"{ticker}: Momentum and Low Volatility are unavailable because only "
            f"{len(ticker_prices)} valid price observations were found; "
            f"{MIN_PRICE_OBSERVATIONS} are required."
        )
    else:
        adjusted = ticker_prices["adjusted_close"]
        p_t_minus_1m = float(adjusted.iloc[-22])
        p_t_minus_12m = float(adjusted.iloc[-253])
        momentum = p_t_minus_1m / p_t_minus_12m - 1.0

        recent_adjusted = adjusted.iloc[-253:]
        daily_returns = recent_adjusted.pct_change(fill_method=None).dropna()
        if len(daily_returns) != 252:
            low_volatility = np.nan
            warnings.append(
                f"{ticker}: Low Volatility is unavailable because 252 daily "
                "returns could not be calculated."
            )
        else:
            low_volatility = float(daily_returns.std(ddof=1) * np.sqrt(252))

    return (
        {
            "ticker": ticker,
            "value": value,
            "momentum": momentum,
            "quality_original": quality_original,
            "low_volatility": low_volatility,
        },
        warnings,
    )


def calculate_raw_factors(
    snapshot_path: Path = SNAPSHOT_FILE,
    prices_path: Path = PRICES_FILE,
    selection_date: pd.Timestamp = SELECTION_DATE,
    progress_callback: ProgressCallback | None = None,
) -> FactorCalculationResult:
    """Calculate all four raw factors in snapshot order for 49 companies."""
    snapshot, prices = load_calculation_data(
        snapshot_path=snapshot_path,
        prices_path=prices_path,
        selection_date=selection_date,
    )

    rows: list[dict[str, float | str]] = []
    warnings: list[str] = []
    total = len(snapshot)
    for position, (_, snapshot_row) in enumerate(snapshot.iterrows(), start=1):
        ticker = str(snapshot_row["ticker"])
        ticker_prices = prices.loc[prices["ticker"].eq(ticker)]
        try:
            row, ticker_warnings = _calculate_ticker(snapshot_row, ticker_prices)
        except Exception as exc:  # preserve other tickers if one calculation fails
            row = {
                "ticker": ticker,
                "value": np.nan,
                "momentum": np.nan,
                "quality_original": np.nan,
                "low_volatility": np.nan,
            }
            ticker_warnings = [f"{ticker}: factor calculation failed ({exc})."]
        rows.append(row)
        warnings.extend(ticker_warnings)
        if progress_callback is not None:
            progress_callback(position, total, ticker)

    internal = pd.DataFrame(rows)
    valid_quality = internal["quality_original"].dropna()
    if valid_quality.empty:
        internal["quality"] = np.nan
        warnings.append("Quality is unavailable because no valid TTM ROE values were found.")
    else:
        lower_bound = float(valid_quality.quantile(0.05))
        upper_bound = float(valid_quality.quantile(0.95))
        internal["quality"] = internal["quality_original"].clip(
            lower=lower_bound,
            upper=upper_bound,
        )

    factors = internal[OUTPUT_COLUMNS].copy()
    quality_audit = internal[["ticker", "quality_original", "quality"]].copy()
    return FactorCalculationResult(
        factors=factors,
        quality_audit=quality_audit,
        warnings=warnings,
    )


def save_raw_factors(
    factors: pd.DataFrame,
    output_path: Path = OUTPUT_FILE,
) -> Path:
    """Save decimal-valued raw factors with the exact required schema."""
    if list(factors.columns) != OUTPUT_COLUMNS:
        raise FactorDataError(
            "Raw factor output must contain exactly: " + ", ".join(OUTPUT_COLUMNS)
        )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    factors.to_csv(output_path, index=False)
    return output_path


def normalize_rank_scores(
    values: pd.Series,
    *,
    higher_is_better: bool,
) -> pd.Series:
    """Map average cross-sectional ranks for valid values to [-1, +1]."""
    numeric = pd.to_numeric(values, errors="coerce")
    valid = numeric.notna()
    scores = pd.Series(np.nan, index=values.index, dtype="float64")
    valid_count = int(valid.sum())
    if valid_count == 0:
        return scores
    if valid_count == 1:
        scores.loc[valid] = 0.0
        return scores

    ranks = numeric.loc[valid].rank(
        method="average",
        ascending=not higher_is_better,
    )
    scores.loc[valid] = 1.0 - 2.0 * (ranks - 1.0) / (valid_count - 1.0)
    return scores


def normalize_factor_scores(factors: pd.DataFrame) -> pd.DataFrame:
    """Normalize each raw factor independently without creating a composite."""
    missing = sorted(set(OUTPUT_COLUMNS) - set(factors.columns))
    if missing:
        raise FactorDataError(
            "Raw factor data is missing required columns: " + ", ".join(missing)
        )
    if factors["ticker"].duplicated().any():
        raise FactorDataError("Raw factor data contains duplicate tickers.")
    if factors["ticker"].eq(EXCLUDED_TICKER).any():
        raise FactorDataError("SPCX must not enter factor-score normalization.")

    scores = pd.DataFrame({"ticker": factors["ticker"].astype("string")})
    scores["value_score"] = normalize_rank_scores(
        factors["value"],
        higher_is_better=True,
    ).fillna(0.0)
    scores["momentum_score"] = normalize_rank_scores(
        factors["momentum"],
        higher_is_better=True,
    )
    scores["quality_score"] = normalize_rank_scores(
        factors["quality"],
        higher_is_better=True,
    ).fillna(0.0)
    scores["low_volatility_score"] = normalize_rank_scores(
        factors["low_volatility"],
        higher_is_better=False,
    )
    return scores


def calculate_composite_scores(scores: pd.DataFrame) -> pd.DataFrame:
    """Equally weight four factor scores, sort, and assign sequential ranks."""
    factor_score_columns = [
        "value_score",
        "momentum_score",
        "quality_score",
        "low_volatility_score",
    ]
    required = {"ticker", *factor_score_columns}
    missing = sorted(required - set(scores.columns))
    if missing:
        raise FactorDataError(
            "Normalized factor data is missing required columns: "
            + ", ".join(missing)
        )

    ranked = scores.copy()
    ranked["composite_score"] = (
        ranked[factor_score_columns].sum(axis=1, min_count=4) * 0.25
    ).round(15)
    ranked = ranked.sort_values(
        ["composite_score", "ticker"],
        ascending=[False, True],
        na_position="last",
        kind="stable",
    ).reset_index(drop=True)
    ranked["rank"] = np.arange(1, len(ranked) + 1, dtype=int)
    return ranked[SCORE_COLUMNS]


def select_top_portfolio(
    scores: pd.DataFrame,
    selection_count: int = 10,
) -> pd.DataFrame:
    """Select the highest-ranked stocks and assign equal portfolio weights."""
    missing = sorted(set(SCORE_COLUMNS) - set(scores.columns))
    if missing:
        raise FactorDataError(
            "Scored factor data is missing required columns: " + ", ".join(missing)
        )
    if len(scores) < selection_count:
        raise FactorDataError(
            f"Cannot select {selection_count} stocks from only {len(scores)} rows."
        )

    selected = scores.nsmallest(selection_count, "rank").copy()
    selected["portfolio_weight"] = 1.0 / selection_count
    return selected[PORTFOLIO_COLUMNS].reset_index(drop=True)


def score_and_select_factors(factors: pd.DataFrame) -> PortfolioSelectionResult:
    """Normalize raw factors, calculate composites, and select the top 10."""
    normalized = normalize_factor_scores(factors)
    scores = calculate_composite_scores(normalized)
    selected = select_top_portfolio(scores)
    return PortfolioSelectionResult(scores=scores, selected_portfolio=selected)


def _save_exact_columns(
    frame: pd.DataFrame,
    expected_columns: list[str],
    output_path: Path,
) -> Path:
    if list(frame.columns) != expected_columns:
        raise FactorDataError(
            "Output must contain exactly: " + ", ".join(expected_columns)
        )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(output_path, index=False)
    return output_path


def save_factor_scores(
    scores: pd.DataFrame,
    output_path: Path = SCORES_OUTPUT_FILE,
) -> Path:
    """Save normalized scores, composite scores, and ranks for all stocks."""
    return _save_exact_columns(scores, SCORE_COLUMNS, output_path)


def save_selected_portfolio(
    selected_portfolio: pd.DataFrame,
    output_path: Path = PORTFOLIO_OUTPUT_FILE,
) -> Path:
    """Save the selected top-10 equal-weight portfolio."""
    return _save_exact_columns(
        selected_portfolio,
        PORTFOLIO_COLUMNS,
        output_path,
    )
