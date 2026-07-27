"""Download adjusted daily prices for the current stock universe."""

from __future__ import annotations

import time
from pathlib import Path

import pandas as pd
import yfinance as yf


PROJECT_ROOT = Path(__file__).resolve().parents[1]
UNIVERSE_FILE = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "top_50_us_companies_by_market_cap.csv"
)
OUTPUT_FILE = PROJECT_ROOT / "data" / "processed" / "prices_daily.csv"
START_DATE = "2025-06-01"
# yfinance treats end as exclusive, so this includes 2026-06-30 when available.
END_DATE_EXCLUSIVE = "2026-07-01"
FINAL_DATE = "2026-06-30"
MIN_EXPECTED_OBSERVATIONS = 253
MAX_ATTEMPTS = 3


def yahoo_symbol(ticker: str) -> str:
    """Convert a US share-class ticker to Yahoo's punctuation convention."""
    return ticker.replace(".", "-")


def download_with_retries(tickers: list[str] | str) -> pd.DataFrame:
    """Download prices with a small retry delay for transient Yahoo failures."""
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
        except Exception as exc:  # yfinance may expose several network exceptions
            last_error = exc
            print(f"Attempt {attempt}: download error for {tickers}: {exc}")

        if attempt < MAX_ATTEMPTS:
            time.sleep(2 ** (attempt - 1))

    if last_error is not None:
        print(f"Download ultimately failed for {tickers}: {last_error}")
    return pd.DataFrame()


def adjusted_close_series(data: pd.DataFrame, query_ticker: str) -> pd.Series | None:
    """Extract Adj Close without ever falling back to the unadjusted Close field."""
    if data.empty:
        return None

    if isinstance(data.columns, pd.MultiIndex):
        candidates = [("Adj Close", query_ticker), (query_ticker, "Adj Close")]
        for column in candidates:
            if column in data.columns:
                return data[column]
        return None

    if "Adj Close" not in data.columns:
        return None
    return data["Adj Close"]


def series_to_long(series: pd.Series, original_ticker: str) -> pd.DataFrame:
    """Convert one adjusted-close series to the required long representation."""
    dates = pd.to_datetime(series.index, errors="coerce", utc=True).tz_localize(None)
    return pd.DataFrame(
        {
            "date": dates,
            "ticker": original_ticker,
            "adjusted_close": pd.to_numeric(series.to_numpy(), errors="coerce"),
        }
    )


def clean_prices(prices: pd.DataFrame) -> pd.DataFrame:
    """Apply the required date, value, duplicate, and ordering rules."""
    if prices.empty:
        return pd.DataFrame(columns=["date", "ticker", "adjusted_close"])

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
    cleaned["date"] = cleaned["date"].dt.date
    return cleaned[["date", "ticker", "adjusted_close"]]


def validate(prices: pd.DataFrame, original_tickers: list[str]) -> None:
    """Print all validation results requested for the generated dataset."""
    counts = prices.groupby("ticker").size().reindex(original_tickers, fill_value=0)
    represented = set(prices["ticker"])
    missing_tickers = [ticker for ticker in original_tickers if ticker not in represented]
    short_tickers = counts[counts < MIN_EXPECTED_OBSERVATIONS]
    duplicate_count = int(prices.duplicated(["ticker", "date"]).sum())
    missing_adjusted = int(prices["adjusted_close"].isna().sum())
    non_positive = int((prices["adjusted_close"] <= 0).sum())

    print("\nValidation summary")
    print(f"Total rows: {len(prices)}")
    print(f"Unique tickers: {prices['ticker'].nunique()}")
    print(f"Earliest date: {prices['date'].min() if not prices.empty else 'N/A'}")
    print(f"Latest date: {prices['date'].max() if not prices.empty else 'N/A'}")
    print("Row count by ticker:")
    for ticker, count in counts.items():
        print(f"  {ticker}: {count}")
    print("Tickers with fewer than 253 observations:")
    if short_tickers.empty:
        print("  None")
    else:
        for ticker, count in short_tickers.items():
            print(f"  {ticker}: {count}")
    print(f"Tickers with no data: {missing_tickers or 'None'}")
    print(f"Duplicate ticker-date rows: {duplicate_count}")
    print(f"Missing adjusted_close values: {missing_adjusted}")
    print(f"Non-positive adjusted_close values: {non_positive}")
    print(f"All {len(original_tickers)} original tickers represented: {not missing_tickers}")
    print(f"Output path: {OUTPUT_FILE.resolve()}")


def main() -> None:
    universe = pd.read_csv(UNIVERSE_FILE, dtype={"ticker": "string"})
    if "ticker" not in universe.columns:
        raise ValueError(f"No 'ticker' column found in {UNIVERSE_FILE}.")

    original_tickers = universe["ticker"].str.strip().tolist()
    if any(pd.isna(ticker) or not ticker for ticker in original_tickers):
        raise ValueError("The universe contains a missing ticker.")
    if len(original_tickers) != len(set(original_tickers)):
        raise ValueError("The universe contains duplicate tickers.")

    query_by_original = {ticker: yahoo_symbol(ticker) for ticker in original_tickers}
    if len(set(query_by_original.values())) != len(query_by_original):
        raise ValueError("Yahoo ticker formatting produced a duplicate query symbol.")

    changed = {k: v for k, v in query_by_original.items() if k != v}
    print(f"Yahoo ticker mappings that differ from the universe: {changed or 'None'}")

    batch = download_with_retries(list(query_by_original.values()))
    frames: list[pd.DataFrame] = []
    counts: dict[str, int] = {}
    for original, query in query_by_original.items():
        series = adjusted_close_series(batch, query)
        if series is None:
            counts[original] = 0
            print(f"Batch response has no Adj Close field for {original} ({query}).")
            continue
        frame = clean_prices(series_to_long(series, original))
        counts[original] = len(frame)
        frames.append(frame)

    # Retry absent and unusually short batch results one ticker at a time.
    retry_tickers = [
        ticker for ticker in original_tickers
        if counts.get(ticker, 0) < MIN_EXPECTED_OBSERVATIONS
    ]
    for original in retry_tickers:
        query = query_by_original[original]
        print(f"Retrying {original} ({query}) individually; batch rows: {counts.get(original, 0)}.")
        individual = download_with_retries(query)
        series = adjusted_close_series(individual, query)
        if series is None:
            print(f"Individual response has no Adj Close field for {original} ({query}).")
            continue
        frames.append(series_to_long(series, original))

    prices = clean_prices(pd.concat(frames, ignore_index=True) if frames else pd.DataFrame())
    prices.to_csv(OUTPUT_FILE, index=False, date_format="%Y-%m-%d")
    validate(prices, original_tickers)


if __name__ == "__main__":
    main()
