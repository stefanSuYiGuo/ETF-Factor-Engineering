"""Validate input-data readiness without calculating investment factors."""

from __future__ import annotations

from pathlib import Path

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT_FILE = PROJECT_ROOT / "data" / "manual" / "stock_snapshot.csv"
PRICES_FILE = PROJECT_ROOT / "data" / "processed" / "prices_daily.csv"
UNIVERSE_FILE = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "top_50_us_companies_by_market_cap.csv"
)

MODEL_DATE = pd.Timestamp("2026-06-30")
EXPECTED_EFFECTIVE_UNIVERSE_SIZE = 49
MIN_PRICE_OBSERVATIONS = 253
EXCLUDED_TICKER = "SPCX"

SNAPSHOT_COLUMNS = [
    "ticker",
    "company_name",
    "pe_ratio",
    "pe_as_of_date",
    "roe_ttm",
    "roe_as_of_date",
]
PRICE_COLUMNS = ["date", "ticker", "adjusted_close"]


def status(passed: bool) -> str:
    return "PASS" if passed else "FAIL"


def clean_text(series: pd.Series) -> pd.Series:
    return series.fillna("").astype("string").str.strip()


def display_tickers(tickers: set[str] | list[str]) -> str:
    values = sorted(tickers)
    return ", ".join(values) if values else "None"


def main() -> int:
    snapshot = pd.read_csv(SNAPSHOT_FILE, dtype="string", keep_default_na=False)
    prices = pd.read_csv(PRICES_FILE, dtype="string", keep_default_na=False)
    universe = pd.read_csv(UNIVERSE_FILE, dtype="string", keep_default_na=False)

    snapshot_columns_ok = all(column in snapshot.columns for column in SNAPSHOT_COLUMNS)
    price_columns_ok = all(column in prices.columns for column in PRICE_COLUMNS)
    universe_ticker_ok = "ticker" in universe.columns

    if not snapshot_columns_ok or not price_columns_ok or not universe_ticker_ok:
        print("DATA READINESS VALIDATION")
        print(f"A. stock_snapshot.csv: {status(snapshot_columns_ok)}")
        print(f"B. prices_daily.csv: {status(price_columns_ok)}")
        print(f"C. Cross-file consistency: {status(universe_ticker_ok)}")
        print("Required columns are missing; detailed validation cannot continue.")
        return 1

    # A. Fundamental snapshot
    snapshot_tickers = clean_text(snapshot["ticker"]).str.upper()
    company_names = clean_text(snapshot["company_name"])
    snapshot_ticker_set = set(snapshot_tickers[snapshot_tickers.ne("")])
    spacex_mask = snapshot_tickers.eq(EXCLUDED_TICKER) | company_names.str.casefold().eq(
        "spacex"
    )
    calculation_snapshot_mask = ~spacex_mask

    pe_text = clean_text(snapshot["pe_ratio"])
    roe_text = clean_text(snapshot["roe_ttm"])
    pe_nonblank = pe_text.ne("")
    roe_nonblank = roe_text.ne("")
    pe_numeric = pd.to_numeric(pe_text.where(pe_nonblank), errors="coerce")
    roe_numeric = pd.to_numeric(roe_text.where(roe_nonblank), errors="coerce")
    invalid_pe_numeric = pe_nonblank & pe_numeric.isna()
    invalid_roe_numeric = roe_nonblank & roe_numeric.isna()

    missing_pe_tickers = set(snapshot_tickers[calculation_snapshot_mask & ~pe_nonblank])
    zero_pe_tickers = set(snapshot_tickers[calculation_snapshot_mask & pe_numeric.eq(0)])
    negative_pe_tickers = set(snapshot_tickers[calculation_snapshot_mask & pe_numeric.lt(0)])
    invalid_pe_tickers = set(snapshot_tickers[calculation_snapshot_mask & invalid_pe_numeric])
    missing_roe_tickers = set(snapshot_tickers[calculation_snapshot_mask & ~roe_nonblank])
    invalid_roe_tickers = set(snapshot_tickers[calculation_snapshot_mask & invalid_roe_numeric])

    invalid_date_tickers: dict[str, set[str]] = {}
    future_date_tickers: dict[str, set[str]] = {}
    for column in ("pe_as_of_date", "roe_as_of_date"):
        date_text = clean_text(snapshot[column])
        nonblank = date_text.ne("")
        parsed = pd.to_datetime(date_text.where(nonblank), errors="coerce")
        invalid_date_tickers[column] = set(
            snapshot_tickers[calculation_snapshot_mask & nonblank & parsed.isna()]
        )
        future_date_tickers[column] = set(
            snapshot_tickers[calculation_snapshot_mask & parsed.gt(MODEL_DATE)]
        )

    snapshot_ok = all(
        [
            int(calculation_snapshot_mask.sum()) == EXPECTED_EFFECTIVE_UNIVERSE_SIZE,
            int(spacex_mask.sum()) == 1,
            snapshot_tickers.ne("").all(),
            company_names.ne("").all(),
            not snapshot_tickers.duplicated().any(),
            not (calculation_snapshot_mask & invalid_pe_numeric).any(),
            not (calculation_snapshot_mask & invalid_roe_numeric).any(),
            not any(invalid_date_tickers.values()),
            not any(future_date_tickers.values()),
        ]
    )

    # B. Daily adjusted prices
    price_tickers = clean_text(prices["ticker"]).str.upper()
    price_dates_text = clean_text(prices["date"])
    price_dates = pd.to_datetime(price_dates_text, errors="coerce")
    adjusted_text = clean_text(prices["adjusted_close"])
    adjusted_close = pd.to_numeric(adjusted_text, errors="coerce")

    invalid_price_dates = price_dates.isna()
    invalid_adjusted = adjusted_close.isna()
    non_positive_adjusted = adjusted_close.notna() & adjusted_close.le(0)
    future_prices = price_dates.gt(MODEL_DATE)
    missing_price_tickers = price_tickers.eq("")
    duplicate_price_rows = pd.DataFrame(
        {"ticker": price_tickers, "date": price_dates_text}
    ).duplicated(keep=False)

    valid_price_rows = (
        price_tickers.ne("")
        & price_dates.notna()
        & price_dates.le(MODEL_DATE)
        & adjusted_close.notna()
        & adjusted_close.gt(0)
    )
    valid_prices = pd.DataFrame(
        {
            "ticker": price_tickers[valid_price_rows],
            "date": price_dates[valid_price_rows],
            "adjusted_close": adjusted_close[valid_price_rows],
        }
    ).drop_duplicates(["ticker", "date"])
    price_counts = valid_prices.groupby("ticker").size().sort_index()
    valid_price_ticker_set = set(valid_prices["ticker"])

    prices_ok = all(
        [
            not invalid_price_dates.any(),
            not invalid_adjusted.any(),
            not non_positive_adjusted.any(),
            not future_prices.any(),
            not missing_price_tickers.any(),
            not duplicate_price_rows.any(),
        ]
    )

    # C. Cross-file consistency and the explicit SpaceX exclusion
    effective_tickers = snapshot_ticker_set - {EXCLUDED_TICKER}
    universe_tickers = set(clean_text(universe["ticker"]).str.upper()) - {""}
    missing_from_prices = effective_tickers - valid_price_ticker_set
    extra_in_prices = valid_price_ticker_set - snapshot_ticker_set
    unexpected_extra_prices = extra_in_prices - {EXCLUDED_TICKER}
    outside_original_universe = effective_tickers - universe_tickers
    insufficient_history = {
        ticker
        for ticker in effective_tickers
        if int(price_counts.get(ticker, 0)) < MIN_PRICE_OBSERVATIONS
    }
    ready_tickers = effective_tickers - missing_from_prices - insufficient_history

    cross_file_ok = all(
        [
            len(effective_tickers) == EXPECTED_EFFECTIVE_UNIVERSE_SIZE,
            EXCLUDED_TICKER not in effective_tickers,
            not missing_from_prices,
            not unexpected_extra_prices,
            not outside_original_universe,
        ]
    )

    invalid_or_unusable_pe = (
        missing_pe_tickers
        | zero_pe_tickers
        | negative_pe_tickers
        | invalid_pe_tickers
    ) - {EXCLUDED_TICKER}
    effective_missing_roe = missing_roe_tickers - {EXCLUDED_TICKER}
    overall_ready = snapshot_ok and prices_ok and cross_file_ok and not insufficient_history

    print("DATA READINESS VALIDATION")
    print(f"Model selection date: {MODEL_DATE.date()}")
    print()
    print(f"A. stock_snapshot.csv: {status(snapshot_ok)}")
    print(
        f"  Rows: {len(snapshot)} total; "
        f"{int(calculation_snapshot_mask.sum())} in the effective universe"
    )
    print(f"  SpaceX / SPCX rows retained and excluded: {int(spacex_mask.sum())}")
    print(f"  Missing ticker values: {int(snapshot_tickers.eq('').sum())}")
    print(f"  Missing company names: {int(company_names.eq('').sum())}")
    print(f"  Duplicate tickers: {int(snapshot_tickers.duplicated().sum())}")
    print(f"  Missing P/E: {len(missing_pe_tickers)} [{display_tickers(missing_pe_tickers)}]")
    print(f"  Zero P/E: {len(zero_pe_tickers)} [{display_tickers(zero_pe_tickers)}]")
    print(f"  Negative P/E: {len(negative_pe_tickers)} [{display_tickers(negative_pe_tickers)}]")
    print(f"  Non-numeric P/E: {len(invalid_pe_tickers)} [{display_tickers(invalid_pe_tickers)}]")
    print(f"  Missing ROE: {len(missing_roe_tickers)} [{display_tickers(missing_roe_tickers)}]")
    print(f"  Non-numeric ROE: {len(invalid_roe_tickers)} [{display_tickers(invalid_roe_tickers)}]")
    for column in ("pe_as_of_date", "roe_as_of_date"):
        print(
            f"  Invalid {column}: {len(invalid_date_tickers[column])} "
            f"[{display_tickers(invalid_date_tickers[column])}]"
        )
        print(
            f"  {column} after model date: {len(future_date_tickers[column])} "
            f"[{display_tickers(future_date_tickers[column])}]"
        )

    print()
    print(f"B. prices_daily.csv: {status(prices_ok)}")
    print(f"  Rows: {len(prices)}")
    print(f"  Unique valid tickers: {len(valid_price_ticker_set)}")
    print(
        "  Date range: "
        f"{valid_prices['date'].min().date() if not valid_prices.empty else 'N/A'} to "
        f"{valid_prices['date'].max().date() if not valid_prices.empty else 'N/A'}"
    )
    print(f"  Invalid dates: {int(invalid_price_dates.sum())}")
    print(f"  Duplicate ticker-date rows: {int(duplicate_price_rows.sum())}")
    print(f"  Missing or non-numeric adjusted_close: {int(invalid_adjusted.sum())}")
    print(f"  Non-positive adjusted_close: {int(non_positive_adjusted.sum())}")
    print(f"  Observations after model date: {int(future_prices.sum())}")
    print("  Valid observations by ticker:")
    for ticker in sorted(valid_price_ticker_set | effective_tickers):
        print(f"    {ticker}: {int(price_counts.get(ticker, 0))}")

    print()
    print(f"C. Cross-file consistency: {status(cross_file_ok)}")
    print(f"  Effective universe size: {len(effective_tickers)} (expected 49)")
    print(
        "  SPCX: Excluded from this demo because no stock_snapshot data was "
        "provided."
    )
    print(f"  Snapshot tickers missing from prices: {display_tickers(missing_from_prices)}")
    print(f"  Extra price tickers not in snapshot: {display_tickers(extra_in_prices)}")
    print(f"  Effective tickers outside original top 50: {display_tickers(outside_original_universe)}")
    print(f"  Insufficient price history (<253): {display_tickers(insufficient_history)}")

    print()
    print("D. Final result")
    print(f"  Overall: {status(overall_ready)}")
    print(f"  Effective universe size: {len(effective_tickers)}")
    print(f"  Valid tickers ready for calculation ({len(ready_tickers)}): {display_tickers(ready_tickers)}")
    print(f"  Excluded for insufficient price history: {display_tickers(insufficient_history)}")
    print(f"  Missing or invalid P/E count: {len(invalid_or_unusable_pe)}")
    print(f"  Missing ROE count: {len(effective_missing_roe)}")
    print(f"  Snapshot/price ticker mismatches: missing={display_tickers(missing_from_prices)}; extra={display_tickers(extra_in_prices)}")
    print(f"  Duplicate price-row count: {int(duplicate_price_rows.sum())}")
    print(
        "  Invalid-price count: "
        f"{int((invalid_adjusted | non_positive_adjusted).sum())}"
    )
    if overall_ready:
        print("  Conclusion: Data is ready for Value, Momentum, Quality, and Low Volatility calculations.")
    else:
        print("  Conclusion: Data is not yet ready for all four factor calculations; resolve the FAIL items above.")

    return 0 if overall_ready else 1


if __name__ == "__main__":
    raise SystemExit(main())
