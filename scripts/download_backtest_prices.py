"""Prepare final price inputs and review files for the quarterly backtest."""

from __future__ import annotations

import time
import argparse
from pathlib import Path

import pandas as pd
import yfinance as yf


PROJECT_ROOT = Path(__file__).resolve().parents[1]
UNIVERSE_FILE = PROJECT_ROOT / "data" / "manual" / "stock_snapshot.csv"
FUNDAMENTALS_FILE = PROJECT_ROOT / "data" / "processed" / "stock_snapshot_history.csv"
PRICES_OUTPUT_FILE = PROJECT_ROOT / "data" / "processed" / "prices_daily_backtest.csv"
BENCHMARK_OUTPUT_FILE = PROJECT_ROOT / "data" / "processed" / "benchmark_prices_daily.csv"
MANIFEST_FILE = PROJECT_ROOT / "data" / "processed" / "backtest_input_manifest.md"
COVERAGE_REPORT_FILE = PROJECT_ROOT / "data" / "processed" / "backtest_price_coverage_report.csv"
PREVIEW_FILE = PROJECT_ROOT / "data" / "processed" / "backtest_final_input_preview.csv"

START_DATE = "2023-06-01"
END_DATE_EXCLUSIVE = "2026-07-01"
FINAL_DATE = "2026-06-30"
FIRST_FORMATION_DATE = "2024-06-30"
HOLDING_START_DATE = "2024-07-01"
HOLDING_END_DATE = "2026-06-30"
MAX_ATTEMPTS = 3
EXCLUDED_TICKERS = {"SPCX", "SPACEX"}
PRICE_COLUMNS = ["date", "ticker", "adjusted_close"]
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


def yahoo_symbol(ticker: str) -> str:
    """Convert common US share-class punctuation to Yahoo Finance format."""
    return ticker.replace(".", "-")


def read_universe() -> pd.DataFrame:
    """Read the current snapshot universe and exclude SpaceX/SPCX."""
    universe = pd.read_csv(UNIVERSE_FILE, dtype={"ticker": "string", "company_name": "string"})
    required = {"ticker", "company_name"}
    missing = required.difference(universe.columns)
    if missing:
        raise ValueError(f"{UNIVERSE_FILE} is missing required columns: {sorted(missing)}")

    universe = universe.copy()
    universe["ticker"] = universe["ticker"].str.strip()
    universe["company_name"] = universe["company_name"].str.strip()
    universe = universe[
        universe["ticker"].notna()
        & universe["company_name"].notna()
        & ~universe["ticker"].str.upper().isin(EXCLUDED_TICKERS)
        & ~universe["company_name"].str.upper().eq("SPACEX")
    ]

    if universe["ticker"].duplicated().any():
        duplicates = sorted(universe.loc[universe["ticker"].duplicated(), "ticker"].unique())
        raise ValueError(f"The backtest universe contains duplicate tickers: {duplicates}")

    return universe[["ticker", "company_name"]].reset_index(drop=True)


def download_with_retries(tickers: list[str] | str) -> pd.DataFrame:
    """Download from Yahoo with retries for transient failures."""
    last_error: Exception | None = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            data = yf.download(
                tickers=tickers,
                start=START_DATE,
                end=END_DATE_EXCLUSIVE,
                auto_adjust=False,
                actions=False,
                group_by="column",
                threads=True if isinstance(tickers, list) else False,
                progress=False,
            )
            if data is not None and not data.empty:
                return data
            print(f"Attempt {attempt}: Yahoo returned no rows for {tickers}.")
        except Exception as exc:
            last_error = exc
            print(f"Attempt {attempt}: download error for {tickers}: {exc}")

        if attempt < MAX_ATTEMPTS:
            time.sleep(2 ** (attempt - 1))

    if last_error is not None:
        print(f"Download ultimately failed for {tickers}: {last_error}")
    return pd.DataFrame()


def adjusted_close_series(data: pd.DataFrame, query_ticker: str) -> pd.Series | None:
    """Extract Adj Close without falling back to raw Close."""
    if data.empty:
        return None

    if isinstance(data.columns, pd.MultiIndex):
        for column in (("Adj Close", query_ticker), (query_ticker, "Adj Close")):
            if column in data.columns:
                return data[column]
        return None

    if "Adj Close" not in data.columns:
        return None
    return data["Adj Close"]


def series_to_long(series: pd.Series, original_ticker: str) -> pd.DataFrame:
    """Convert one adjusted-close series to long format."""
    dates = pd.to_datetime(series.index, errors="coerce", utc=True).tz_localize(None)
    return pd.DataFrame(
        {
            "date": dates,
            "ticker": original_ticker,
            "adjusted_close": pd.to_numeric(series.to_numpy(), errors="coerce"),
        }
    )


def clean_prices(prices: pd.DataFrame) -> pd.DataFrame:
    """Apply date, value, duplicate, and ordering rules."""
    if prices.empty:
        return pd.DataFrame(columns=PRICE_COLUMNS)

    cleaned = prices.copy()
    cleaned["date"] = pd.to_datetime(cleaned["date"], errors="coerce").dt.tz_localize(None)
    cleaned["adjusted_close"] = pd.to_numeric(cleaned["adjusted_close"], errors="coerce")
    cleaned = cleaned[
        cleaned["date"].between(pd.Timestamp(START_DATE), pd.Timestamp(FINAL_DATE))
        & cleaned["adjusted_close"].notna()
        & (cleaned["adjusted_close"] > 0)
    ]
    cleaned = cleaned.drop_duplicates(subset=["ticker", "date"], keep="last")
    cleaned = cleaned.sort_values(["ticker", "date"], kind="stable").reset_index(drop=True)
    cleaned["date"] = cleaned["date"].dt.strftime("%Y-%m-%d")
    return cleaned[PRICE_COLUMNS]


def download_price_panel(original_tickers: list[str]) -> tuple[pd.DataFrame, list[str]]:
    """Download adjusted closes, retrying absent tickers individually."""
    query_by_original = {ticker: yahoo_symbol(ticker) for ticker in original_tickers}
    if len(set(query_by_original.values())) != len(query_by_original):
        raise ValueError("Yahoo ticker formatting produced a duplicate query symbol.")

    changed = {k: v for k, v in query_by_original.items() if k != v}
    print(f"Yahoo ticker mappings that differ from the universe: {changed or 'None'}")

    batch = download_with_retries(list(query_by_original.values()))
    frames: list[pd.DataFrame] = []
    represented: set[str] = set()

    for original, query in query_by_original.items():
        series = adjusted_close_series(batch, query)
        if series is None:
            print(f"Batch response has no Adj Close field for {original} ({query}).")
            continue
        frame = clean_prices(series_to_long(series, original))
        if not frame.empty:
            represented.add(original)
            frames.append(frame)

    for original in [ticker for ticker in original_tickers if ticker not in represented]:
        query = query_by_original[original]
        print(f"Retrying {original} ({query}) individually.")
        individual = download_with_retries(query)
        series = adjusted_close_series(individual, query)
        if series is None:
            print(f"Individual response has no Adj Close field for {original} ({query}).")
            continue
        frames.append(series_to_long(series, original))

    prices = clean_prices(pd.concat(frames, ignore_index=True) if frames else pd.DataFrame())
    failed = [ticker for ticker in original_tickers if ticker not in set(prices["ticker"])]
    return prices, failed


def download_benchmark() -> tuple[pd.DataFrame, list[str]]:
    """Download SPY benchmark adjusted closes."""
    data = download_with_retries("SPY")
    series = adjusted_close_series(data, "SPY")
    if series is None:
        return pd.DataFrame(columns=PRICE_COLUMNS), ["SPY"]
    benchmark = clean_prices(series_to_long(series, "SPY"))
    failed = [] if not benchmark.empty else ["SPY"]
    return benchmark, failed


def price_window_ready(prices: pd.DataFrame, ticker: str, formation_date: str) -> bool:
    """Check whether a ticker has enough prior prices for 12m momentum and volatility."""
    ticker_prices = prices[prices["ticker"].eq(ticker)].copy()
    if ticker_prices.empty:
        return False

    dates = pd.to_datetime(ticker_prices["date"])
    formation = pd.Timestamp(formation_date)
    one_year_prior = formation - pd.DateOffset(years=1)
    one_month_prior = formation - pd.DateOffset(months=1)

    low_vol_window = ticker_prices[dates.between(one_year_prior, formation)]
    momentum_window = ticker_prices[dates.between(one_year_prior, one_month_prior)]
    return len(low_vol_window) >= 200 and len(momentum_window) >= 180


def build_price_coverage_report(prices: pd.DataFrame, universe: pd.DataFrame) -> pd.DataFrame:
    """Create per-ticker price coverage diagnostics for the first formation date."""
    rows = []
    for company in universe.itertuples(index=False):
        ticker_prices = prices[prices["ticker"].eq(company.ticker)]
        earliest = ticker_prices["date"].min() if not ticker_prices.empty else ""
        latest = ticker_prices["date"].max() if not ticker_prices.empty else ""
        has_before = False
        momentum_ready = False
        low_vol_ready = False
        notes = []

        if ticker_prices.empty:
            notes.append("no price rows")
        else:
            dates = pd.to_datetime(ticker_prices["date"])
            formation = pd.Timestamp(FIRST_FORMATION_DATE)
            one_year_prior = formation - pd.DateOffset(years=1)
            one_month_prior = formation - pd.DateOffset(months=1)
            has_before = bool((dates < formation).any())
            low_vol_count = int(dates.between(one_year_prior, formation).sum())
            momentum_count = int(dates.between(one_year_prior, one_month_prior).sum())
            low_vol_ready = low_vol_count >= 200
            momentum_ready = momentum_count >= 180
            if not momentum_ready:
                notes.append(f"insufficient 12-minus-1 window rows ({momentum_count})")
            if not low_vol_ready:
                notes.append(f"insufficient 12-month volatility window rows ({low_vol_count})")

        rows.append(
            {
                "ticker": company.ticker,
                "earliest_date": earliest,
                "latest_date": latest,
                "row_count": int(len(ticker_prices)),
                "has_data_before_2024_06_30": has_before,
                "ready_for_2024_06_30_momentum": momentum_ready,
                "ready_for_2024_06_30_low_volatility": low_vol_ready,
                "notes": "; ".join(notes) if notes else "ready",
            }
        )
    return pd.DataFrame(rows)


def build_preview(
    fundamentals: pd.DataFrame,
    coverage: pd.DataFrame,
    prices: pd.DataFrame,
) -> pd.DataFrame:
    """Create compact human-review rows combining fundamentals and price readiness."""
    price_columns = coverage[
        [
            "ticker",
            "earliest_date",
            "latest_date",
        ]
    ].rename(
        columns={
            "earliest_date": "price_earliest_date",
            "latest_date": "price_latest_date",
        }
    )
    preview = fundamentals.merge(price_columns, on="ticker", how="left")
    preview["price_history_ready_for_that_formation_date"] = [
        price_window_ready(prices, row.ticker, row.formation_date)
        for row in preview.itertuples(index=False)
    ]
    preview["eligible_for_backtest_formation"] = preview[
        "price_history_ready_for_that_formation_date"
    ]
    preview["eligibility_notes"] = [
        eligibility_notes(row)
        for row in preview.itertuples(index=False)
    ]
    return preview[
        [
            "formation_date",
            "ticker",
            "company_name",
            "pe_ratio",
            "pe_as_of_date",
            "roe_ttm",
            "roe_as_of_date",
            "pe_status",
            "roe_status",
            "price_earliest_date",
            "price_latest_date",
            "price_history_ready_for_that_formation_date",
            "eligible_for_backtest_formation",
            "eligibility_notes",
        ]
    ]


def eligibility_notes(row: object) -> str:
    """Explain formation-date eligibility and neutral-score handling."""
    notes = []
    if not row.price_history_ready_for_that_formation_date:
        notes.append("insufficient price history for momentum / low volatility")
    if row.pe_status != "valid":
        notes.append("P/E unavailable; Value score will be neutral")
    if row.roe_status != "valid":
        notes.append("ROE unavailable; Quality score will be neutral")
    return "; ".join(notes) if notes else "eligible"


def validate_fundamentals() -> tuple[bool, list[str], pd.DataFrame]:
    """Validate the prepared fundamentals history file."""
    warnings: list[str] = []
    if not FUNDAMENTALS_FILE.exists():
        return False, ["stock_snapshot_history.csv is missing"], pd.DataFrame()

    fundamentals = pd.read_csv(FUNDAMENTALS_FILE, dtype={"ticker": "string"})
    missing_columns = [c for c in FUNDAMENTAL_COLUMNS if c not in fundamentals.columns]
    if missing_columns:
        warnings.append(f"missing columns: {missing_columns}")

    actual_dates = sorted(fundamentals["formation_date"].dropna().astype(str).unique())
    if actual_dates != FORMATION_DATES:
        warnings.append(f"formation dates differ: {actual_dates}")

    for date_column in ["pe_as_of_date", "roe_as_of_date"]:
        dated = fundamentals[fundamentals[date_column].notna()].copy()
        dated = dated[dated[date_column].astype(str).str.len() > 0]
        if not dated.empty:
            leaks = pd.to_datetime(dated[date_column]) > pd.to_datetime(dated["formation_date"])
            if leaks.any():
                warnings.append(f"{date_column} has {int(leaks.sum())} future-dated rows")

    pe_values = pd.to_numeric(fundamentals.get("pe_ratio"), errors="coerce")
    if ((pe_values.notna()) & (pe_values <= 0)).any():
        warnings.append("pe_ratio has non-positive present values")

    roe_values = pd.to_numeric(fundamentals.get("roe_ttm"), errors="coerce")
    if roe_values.abs().max(skipna=True) and roe_values.abs().max(skipna=True) > 10:
        warnings.append("roe_ttm may contain percentages rather than decimals")

    spacex_present = (
        fundamentals["ticker"].astype(str).str.upper().isin(EXCLUDED_TICKERS)
        | fundamentals["company_name"].astype(str).str.upper().eq("SPACEX")
    ).any()
    if spacex_present:
        warnings.append("SpaceX/SPCX appears in fundamentals")

    return not warnings, warnings, fundamentals


def validate_prices(prices: pd.DataFrame, universe: pd.DataFrame, failed: list[str]) -> tuple[bool, list[str]]:
    """Validate the refreshed stock price file."""
    warnings: list[str] = []
    missing_columns = [c for c in PRICE_COLUMNS if c not in prices.columns]
    if missing_columns:
        warnings.append(f"stock prices missing columns: {missing_columns}")
    expected = set(universe["ticker"])
    represented = set(prices["ticker"])
    missing_tickers = sorted(expected - represented)
    if missing_tickers:
        warnings.append(f"missing stock price tickers: {missing_tickers}")
    if failed:
        warnings.append(f"failed stock downloads: {failed}")
    if prices["date"].min() > "2023-06-02":
        warnings.append(f"stock prices start late: {prices['date'].min()}")
    if prices["date"].max() < FINAL_DATE:
        warnings.append(f"stock prices end early: {prices['date'].max()}")
    if prices.duplicated(["ticker", "date"]).any():
        warnings.append("stock prices contain duplicate ticker-date rows")
    if prices["adjusted_close"].isna().any():
        warnings.append("stock prices contain missing adjusted_close")
    if (prices["adjusted_close"] <= 0).any():
        warnings.append("stock prices contain non-positive adjusted_close")
    return not warnings, warnings


def validate_benchmark(benchmark: pd.DataFrame, failed: list[str]) -> tuple[bool, list[str]]:
    """Validate the refreshed SPY benchmark file."""
    warnings: list[str] = []
    missing_columns = [c for c in PRICE_COLUMNS if c not in benchmark.columns]
    if missing_columns:
        warnings.append(f"benchmark missing columns: {missing_columns}")
    if failed:
        warnings.append(f"failed benchmark downloads: {failed}")
    if benchmark.empty or not benchmark["ticker"].eq("SPY").all():
        warnings.append("benchmark ticker is not consistently SPY")
    if benchmark["date"].min() > HOLDING_START_DATE or benchmark["date"].max() < HOLDING_END_DATE:
        warnings.append("benchmark does not cover required holding-period range")
    if benchmark.duplicated(["date"]).any():
        warnings.append("benchmark contains duplicate dates")
    if benchmark["adjusted_close"].isna().any():
        warnings.append("benchmark contains missing adjusted_close")
    if (benchmark["adjusted_close"] <= 0).any():
        warnings.append("benchmark contains non-positive adjusted_close")
    return not warnings, warnings


def write_manifest(
    fundamentals_ready: bool,
    prices_ready: bool,
    benchmark_ready: bool,
    fundamentals: pd.DataFrame,
    prices: pd.DataFrame,
    benchmark: pd.DataFrame,
    warnings: list[str],
) -> None:
    """Write a human-readable manifest for final input review."""
    overall_ready = fundamentals_ready and prices_ready and benchmark_ready
    content = f"""# Backtest Input Manifest

This repository contains a simplified educational investment demo. These files are prepared inputs for a future quarterly historical simulation; no backtest engine has been implemented here.

## Final CSV Inputs

### data/processed/stock_snapshot_history.csv

Purpose: historical P/E, historical ROE TTM, and formation-date-level fundamental inputs.

Required columns: {", ".join(FUNDAMENTAL_COLUMNS)}

Date coverage: formation dates from {fundamentals['formation_date'].min()} through {fundamentals['formation_date'].max()}.

Ready: {fundamentals_ready}

### data/processed/prices_daily_backtest.csv

Purpose: calculate 12-minus-1 Momentum, 12-month Low Volatility, and portfolio holding-period returns.

Required columns: {", ".join(PRICE_COLUMNS)}

Date coverage: {prices['date'].min()} through {prices['date'].max()}.

Ready: {prices_ready}

### data/processed/benchmark_prices_daily.csv

Purpose: compare portfolio performance against SPY and later calculate benchmark return, excess return, and tracking error.

Required columns: {", ".join(PRICE_COLUMNS)}

Ticker: SPY

Date coverage: {benchmark['date'].min()} through {benchmark['date'].max()}.

Ready: {benchmark_ready}

## Formation Dates

{chr(10).join(f"- {date}" for date in FORMATION_DATES)}

## Expected Holding-Period Simulation Range

2024-07-01 through 2026-06-30.

Note: 2026-06-30 can be included as a final formation/current-model date, but it will not have a full next-quarter holding period inside this dataset.

## Missing-Data Handling Policy

- AMZN filename issue has been fixed and fundamentals have been regenerated from data/raw/backtest_ratio_tables/AMZN.csv.
- Insufficient price history is handled as formation-date-specific ineligibility. A ticker can become eligible in later formation dates once enough prior prices exist.
- Missing, blank, invalid, zero, or negative P/E does not exclude a stock. The future backtest engine should assign neutral Value score = 0 for that formation date.
- Missing or invalid ROE does not exclude a stock. The future backtest engine should assign neutral Quality score = 0 for that formation date.
- Negative ROE is valid economic information and is not treated as missing.
- No P/E, ROE, or price observation dated after a formation date may be used for that formation date.

## Remaining Availability Limitations

{chr(10).join(f"- {warning}" for warning in warnings) if warnings else "- None"}

## Overall Input Status

Ready for simplified quarterly historical simulation with documented ticker-level and formation-date-level availability limitations: {overall_ready}
"""
    MANIFEST_FILE.write_text(content, encoding="utf-8")


def load_existing_prices(path: Path) -> pd.DataFrame:
    """Load an existing prepared price file without refreshing Yahoo data."""
    if not path.exists():
        raise FileNotFoundError(f"{path} does not exist; rerun without --skip-download.")
    prices = pd.read_csv(path, dtype={"ticker": "string"})
    missing = [column for column in PRICE_COLUMNS if column not in prices.columns]
    if missing:
        raise ValueError(f"{path} is missing columns: {missing}")
    return clean_prices(prices)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--skip-download",
        action="store_true",
        help="Reuse existing processed price files and regenerate only review artifacts.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    universe = read_universe()
    tickers = universe["ticker"].tolist()
    print(f"Backtest universe size after SpaceX/SPCX exclusion: {len(tickers)}")

    if args.skip_download:
        prices = load_existing_prices(PRICES_OUTPUT_FILE)
        failed_stock_downloads: list[str] = []
        benchmark = load_existing_prices(BENCHMARK_OUTPUT_FILE)
        failed_benchmark_downloads: list[str] = []
        print("Using existing processed price files; downloads skipped.")
    else:
        prices, failed_stock_downloads = download_price_panel(tickers)
        prices.to_csv(PRICES_OUTPUT_FILE, index=False)

        benchmark, failed_benchmark_downloads = download_benchmark()
        benchmark.to_csv(BENCHMARK_OUTPUT_FILE, index=False)

    fundamentals_ready, fundamentals_warnings, fundamentals = validate_fundamentals()
    prices_ready, price_warnings = validate_prices(prices, universe, failed_stock_downloads)
    benchmark_ready, benchmark_warnings = validate_benchmark(benchmark, failed_benchmark_downloads)

    coverage = build_price_coverage_report(prices, universe)
    coverage.to_csv(COVERAGE_REPORT_FILE, index=False)

    preview = build_preview(fundamentals, coverage, prices) if not fundamentals.empty else pd.DataFrame()
    preview.to_csv(PREVIEW_FILE, index=False)

    first_formation_ineligible = sorted(
        preview.loc[
            preview["formation_date"].eq(FIRST_FORMATION_DATE)
            & ~preview["eligible_for_backtest_formation"],
            "ticker",
        ].tolist()
    )
    warnings = fundamentals_warnings + price_warnings + benchmark_warnings
    if not fundamentals.empty:
        pe_issue_tickers = sorted(
            fundamentals.loc[fundamentals["pe_status"].ne("valid"), "ticker"].dropna().unique()
        )
        roe_issue_tickers = sorted(
            fundamentals.loc[fundamentals["roe_status"].ne("valid"), "ticker"].dropna().unique()
        )
        if pe_issue_tickers:
            warnings.append(
                "neutral Value score policy applies to missing/invalid PE rows for: "
                + ", ".join(pe_issue_tickers)
            )
        if roe_issue_tickers:
            warnings.append(
                "neutral Quality score policy applies to missing/invalid ROE rows for: "
                + ", ".join(roe_issue_tickers)
            )
    if first_formation_ineligible:
        warnings.append(
            "formation-date-specific price ineligibility on 2024-06-30: "
            + ", ".join(first_formation_ineligible)
        )

    overall_ready = fundamentals_ready and prices_ready and benchmark_ready
    write_manifest(
        fundamentals_ready,
        prices_ready,
        benchmark_ready,
        fundamentals,
        prices,
        benchmark,
        warnings,
    )

    print("\nFinal backtest input CSV files")
    print(f"  {FUNDAMENTALS_FILE.relative_to(PROJECT_ROOT)}")
    print(f"  {PRICES_OUTPUT_FILE.relative_to(PROJECT_ROOT)}")
    print(f"  {BENCHMARK_OUTPUT_FILE.relative_to(PROJECT_ROOT)}")
    print("\nReview files created")
    print(f"  {MANIFEST_FILE.relative_to(PROJECT_ROOT)}")
    print(f"  {COVERAGE_REPORT_FILE.relative_to(PROJECT_ROOT)}")
    print(f"  {PREVIEW_FILE.relative_to(PROJECT_ROOT)}")
    print("\nDate coverage")
    print(
        "  Fundamentals formation range: "
        f"{fundamentals['formation_date'].min() if not fundamentals.empty else 'N/A'} "
        f"through {fundamentals['formation_date'].max() if not fundamentals.empty else 'N/A'}"
    )
    print(f"  Stock prices daily range: {prices['date'].min()} through {prices['date'].max()}")
    print(f"  Benchmark daily range: {benchmark['date'].min()} through {benchmark['date'].max()}")
    print(f"  Future holding-period simulation range: {HOLDING_START_DATE} through {HOLDING_END_DATE}")
    print("\nReadiness status")
    print(f"  Fundamentals ready: {fundamentals_ready}")
    print(f"  Stock prices ready: {prices_ready}")
    print(f"  Benchmark ready: {benchmark_ready}")
    print(f"  Overall ready for quarterly historical simulation: {overall_ready}")
    print("\nRemaining warnings")
    if warnings:
        for warning in warnings:
            print(f"  - {warning}")
    else:
        print("  None")


if __name__ == "__main__":
    main()
