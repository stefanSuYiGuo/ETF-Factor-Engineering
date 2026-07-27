"""Download adjusted prices and volume for liquidity screening."""

from __future__ import annotations

import time
from pathlib import Path

import pandas as pd
import yfinance as yf


PROJECT_ROOT = Path(__file__).resolve().parents[1]
UNIVERSE_FILE = PROJECT_ROOT / "data" / "manual" / "stock_snapshot.csv"
OUTPUT_FILE = PROJECT_ROOT / "data" / "processed" / "prices_volume_daily_backtest.csv"
START_DATE = "2023-06-01"
END_DATE_EXCLUSIVE = "2026-07-01"
FINAL_DATE = "2026-06-30"
MAX_ATTEMPTS = 3
EXCLUDED_TICKERS = {"SPCX", "SPACEX"}


def yahoo_symbol(ticker: str) -> str:
    """Convert share-class punctuation to Yahoo's ticker convention."""
    return ticker.replace(".", "-")


def read_universe() -> list[str]:
    universe = pd.read_csv(UNIVERSE_FILE, dtype={"ticker": "string", "company_name": "string"})
    required = {"ticker", "company_name"}
    missing = required.difference(universe.columns)
    if missing:
        raise ValueError(f"{UNIVERSE_FILE} is missing columns: {sorted(missing)}")
    universe = universe.copy()
    universe["ticker"] = universe["ticker"].str.strip()
    universe["company_name"] = universe["company_name"].str.strip()
    universe = universe[
        universe["ticker"].notna()
        & ~universe["ticker"].str.upper().isin(EXCLUDED_TICKERS)
        & ~universe["company_name"].str.upper().eq("SPACEX")
    ]
    tickers = universe["ticker"].drop_duplicates().tolist()
    if len(tickers) != len(set(tickers)):
        raise ValueError("The universe contains duplicate tickers.")
    return tickers


def download_with_retries(tickers: list[str] | str) -> pd.DataFrame:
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


def extract_series(data: pd.DataFrame, query_ticker: str, field: str) -> pd.Series | None:
    if data.empty:
        return None
    if isinstance(data.columns, pd.MultiIndex):
        for column in [(field, query_ticker), (query_ticker, field)]:
            if column in data.columns:
                return data[column]
        return None
    if field not in data.columns:
        return None
    return data[field]


def series_to_long(adj_close: pd.Series, volume: pd.Series, original_ticker: str) -> pd.DataFrame:
    dates = pd.to_datetime(adj_close.index, errors="coerce", utc=True).tz_localize(None)
    return pd.DataFrame(
        {
            "date": dates,
            "ticker": original_ticker,
            "adjusted_close": pd.to_numeric(adj_close.to_numpy(), errors="coerce"),
            "volume": pd.to_numeric(volume.reindex(adj_close.index).to_numpy(), errors="coerce"),
        }
    )


def clean_volume(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty:
        return pd.DataFrame(columns=["date", "ticker", "adjusted_close", "volume", "dollar_volume"])
    cleaned = frame.copy()
    cleaned["date"] = pd.to_datetime(cleaned["date"], errors="coerce").dt.tz_localize(None)
    cleaned["adjusted_close"] = pd.to_numeric(cleaned["adjusted_close"], errors="coerce")
    cleaned["volume"] = pd.to_numeric(cleaned["volume"], errors="coerce")
    cleaned = cleaned[
        cleaned["date"].between(pd.Timestamp(START_DATE), pd.Timestamp(FINAL_DATE))
        & cleaned["date"].notna()
        & cleaned["ticker"].notna()
        & cleaned["adjusted_close"].notna()
        & (cleaned["adjusted_close"] > 0)
    ]
    cleaned = cleaned.drop_duplicates(["ticker", "date"], keep="last")
    cleaned["dollar_volume"] = cleaned["adjusted_close"] * cleaned["volume"]
    cleaned = cleaned.sort_values(["ticker", "date"], kind="stable").reset_index(drop=True)
    cleaned["date"] = cleaned["date"].dt.strftime("%Y-%m-%d")
    return cleaned[["date", "ticker", "adjusted_close", "volume", "dollar_volume"]]


def validate(data: pd.DataFrame, expected_tickers: list[str], failed_downloads: list[str]) -> None:
    duplicate_count = int(data.duplicated(["ticker", "date"]).sum()) if not data.empty else 0
    missing_adjusted = int(data["adjusted_close"].isna().sum()) if not data.empty else 0
    non_positive_adjusted = int((pd.to_numeric(data["adjusted_close"], errors="coerce") <= 0).sum()) if not data.empty else 0
    missing_volume = int(data["volume"].isna().sum()) if not data.empty else 0
    non_positive_volume = int((pd.to_numeric(data["volume"], errors="coerce") <= 0).sum()) if not data.empty else 0
    represented = set(data["ticker"]) if not data.empty else set()
    no_data = [ticker for ticker in expected_tickers if ticker not in represented]

    print("Backtest volume validation summary")
    print(f"Total rows: {len(data)}")
    print(f"Unique tickers: {data['ticker'].nunique() if not data.empty else 0}")
    print(f"Earliest date: {data['date'].min() if not data.empty else 'N/A'}")
    print(f"Latest date: {data['date'].max() if not data.empty else 'N/A'}")
    print(f"Duplicate ticker-date rows: {duplicate_count}")
    print(f"Missing adjusted_close count: {missing_adjusted}")
    print(f"Non-positive adjusted_close count: {non_positive_adjusted}")
    print(f"Missing volume count: {missing_volume}")
    print(f"Zero or negative volume count: {non_positive_volume}")
    print(f"Tickers with failed downloads: {sorted(set(failed_downloads + no_data)) or 'None'}")
    print(f"Output path: {OUTPUT_FILE.relative_to(PROJECT_ROOT)}")


def main() -> None:
    original_tickers = read_universe()
    query_by_original = {ticker: yahoo_symbol(ticker) for ticker in original_tickers}
    print(f"Downloading liquidity volume data for {len(original_tickers)} tickers.")
    changed = {k: v for k, v in query_by_original.items() if k != v}
    print(f"Yahoo ticker mappings that differ from the universe: {changed or 'None'}")

    batch = download_with_retries(list(query_by_original.values()))
    frames: list[pd.DataFrame] = []
    failed_downloads: list[str] = []
    for original, query in query_by_original.items():
        adj_close = extract_series(batch, query, "Adj Close")
        volume = extract_series(batch, query, "Volume")
        if adj_close is None or volume is None:
            failed_downloads.append(original)
            continue
        frames.append(series_to_long(adj_close, volume, original))

    for original in failed_downloads.copy():
        query = query_by_original[original]
        print(f"Retrying {original} ({query}) individually.")
        individual = download_with_retries(query)
        adj_close = extract_series(individual, query, "Adj Close")
        volume = extract_series(individual, query, "Volume")
        if adj_close is None or volume is None:
            continue
        frames.append(series_to_long(adj_close, volume, original))
        failed_downloads.remove(original)

    output = clean_volume(pd.concat(frames, ignore_index=True) if frames else pd.DataFrame())
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    output.to_csv(OUTPUT_FILE, index=False)
    validate(output, original_tickers, failed_downloads)


if __name__ == "__main__":
    main()
