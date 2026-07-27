"""Parse historical ratio tables into a unified fundamentals history file."""

from __future__ import annotations

import re
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from xml.etree import ElementTree

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
UNIVERSE_FILE = PROJECT_ROOT / "data" / "manual" / "stock_snapshot.csv"
RATIO_TABLE_DIR = PROJECT_ROOT / "data" / "raw" / "backtest_ratio_tables"
HISTORY_OUTPUT_FILE = PROJECT_ROOT / "data" / "processed" / "stock_snapshot_history.csv"
QUALITY_OUTPUT_FILE = (
    PROJECT_ROOT / "data" / "processed" / "stock_snapshot_history_quality_report.csv"
)
LONG_OUTPUT_FILE = PROJECT_ROOT / "data" / "processed" / "backtest_ratio_values_long.csv"
PRICES_FILE = PROJECT_ROOT / "data" / "processed" / "prices_daily_backtest.csv"
BENCHMARK_FILE = PROJECT_ROOT / "data" / "processed" / "benchmark_prices_daily.csv"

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
EXCLUDED_TICKERS = {"SPCX", "SPACEX"}
PE_LABELS = {
    "pe ratio",
    "p/e ratio",
    "price to earnings ratio",
}
ROE_LABELS = {
    "return on equity roe",
    "return on equity",
    "roe",
}
OUTPUT_COLUMNS = [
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


def normalize_label(value: object) -> str:
    """Normalize a row label for case-insensitive matching."""
    text = "" if pd.isna(value) else str(value)
    text = text.lower().replace("&", " and ")
    text = re.sub(r"[^a-z0-9/]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def read_universe() -> pd.DataFrame:
    """Read the current stock universe and exclude SpaceX/SPCX."""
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
    return universe[["ticker", "company_name"]].drop_duplicates("ticker").reset_index(drop=True)


def read_shared_strings(archive: zipfile.ZipFile) -> list[str]:
    """Read shared strings from an XLSX workbook."""
    try:
        root = ElementTree.fromstring(archive.read("xl/sharedStrings.xml"))
    except KeyError:
        return []

    ns = {"main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    values: list[str] = []
    for item in root.findall("main:si", ns):
        texts = [node.text or "" for node in item.findall(".//main:t", ns)]
        values.append("".join(texts))
    return values


def column_index(cell_ref: str) -> int:
    """Convert an Excel cell reference such as C4 to a zero-based column index."""
    letters = re.sub(r"[^A-Z]", "", cell_ref.upper())
    index = 0
    for letter in letters:
        index = index * 26 + (ord(letter) - ord("A") + 1)
    return max(index - 1, 0)


def cell_text(cell: ElementTree.Element, shared_strings: list[str]) -> str:
    """Extract a display-ish value from an XLSX cell."""
    ns = {"main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    cell_type = cell.attrib.get("t")
    if cell_type == "inlineStr":
        texts = [node.text or "" for node in cell.findall(".//main:t", ns)]
        return "".join(texts)

    value_node = cell.find("main:v", ns)
    if value_node is None or value_node.text is None:
        return ""

    value = value_node.text
    if cell_type == "s":
        try:
            return shared_strings[int(value)]
        except (ValueError, IndexError):
            return ""
    return value


def read_xlsx_like(path: Path) -> pd.DataFrame:
    """Read the first worksheet from a workbook that may have a .csv extension."""
    with zipfile.ZipFile(path) as archive:
        shared_strings = read_shared_strings(archive)
        sheet_names = sorted(
            name
            for name in archive.namelist()
            if name.startswith("xl/worksheets/sheet") and name.endswith(".xml")
        )
        if not sheet_names:
            raise ValueError("No worksheet XML found")

        ns = {"main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
        root = ElementTree.fromstring(archive.read(sheet_names[0]))
        rows: list[list[str]] = []
        for row in root.findall(".//main:sheetData/main:row", ns):
            values: dict[int, str] = {}
            for cell in row.findall("main:c", ns):
                ref = cell.attrib.get("r", "")
                values[column_index(ref)] = cell_text(cell, shared_strings)
            if values:
                max_column = max(values)
                rows.append([values.get(i, "") for i in range(max_column + 1)])

    width = max((len(row) for row in rows), default=0)
    padded = [row + [""] * (width - len(row)) for row in rows]
    return pd.DataFrame(padded, dtype="string")


def read_ratio_table(path: Path) -> pd.DataFrame:
    """Read a ratio table with CSV and Excel-compatible fallbacks."""
    with path.open("rb") as handle:
        prefix = handle.read(4)
    if prefix.startswith(b"PK"):
        return read_xlsx_like(path)

    try:
        return pd.read_csv(path, header=None, dtype="string", keep_default_na=False)
    except Exception:
        return pd.read_csv(
            path,
            header=None,
            dtype="string",
            keep_default_na=False,
            engine="python",
            on_bad_lines="skip",
        )


def parse_date(value: object) -> pd.Timestamp | pd.NaT:
    """Parse table period-ending values, including occasional Excel serial dates."""
    if pd.isna(value):
        return pd.NaT
    text = str(value).strip()
    if not text or text.lower() in {"-", "na", "n/a", "none", "null"}:
        return pd.NaT

    numeric = pd.to_numeric(text, errors="coerce")
    if pd.notna(numeric) and 20000 <= float(numeric) <= 60000:
        return pd.Timestamp(datetime(1899, 12, 30) + timedelta(days=float(numeric)))

    parsed = pd.to_datetime(text, errors="coerce")
    if pd.isna(parsed):
        return pd.NaT
    return pd.Timestamp(parsed).normalize()


def parse_number(value: object, *, percentage: bool = False) -> float | None:
    """Parse a numeric ratio value, converting percentages to decimals when requested."""
    if pd.isna(value):
        return None
    text = str(value).strip()
    if not text or text.lower() in {"-", "na", "n/a", "none", "null", "nan"}:
        return None

    has_percent = "%" in text
    cleaned = (
        text.replace("%", "")
        .replace("$", "")
        .replace(",", "")
        .replace("(", "-")
        .replace(")", "")
        .strip()
    )
    number = pd.to_numeric(cleaned, errors="coerce")
    if pd.isna(number):
        return None

    result = float(number)
    if percentage or has_percent:
        result /= 100.0
    return result


def find_row(df: pd.DataFrame, labels: set[str]) -> pd.Series | None:
    """Find the first row whose first cell matches one of the supplied labels."""
    if df.empty:
        return None
    normalized = df.iloc[:, 0].map(normalize_label)
    matches = normalized[normalized.isin(labels)]
    if matches.empty:
        return None
    return df.iloc[matches.index[0]]


def parse_ratio_file(path: Path, ticker: str) -> tuple[pd.DataFrame, str]:
    """Extract PE and ROE observations from one company ratio file."""
    df = read_ratio_table(path)
    if df.empty or df.shape[1] < 2:
        raise ValueError("Ratio table has no usable data columns")

    period_row = find_row(df, {"period ending"})
    pe_row = find_row(df, PE_LABELS)
    roe_row = find_row(df, ROE_LABELS)
    notes = []
    if period_row is None:
        raise ValueError("Could not find Period Ending row")
    if pe_row is None:
        notes.append("PE row not found")
    if roe_row is None:
        notes.append("ROE row not found")

    records = []
    for column_index_value in range(1, df.shape[1]):
        period = parse_date(period_row.iloc[column_index_value])
        if pd.isna(period):
            continue

        if pe_row is not None:
            raw_pe = pe_row.iloc[column_index_value]
            pe_value = parse_number(raw_pe)
            records.append(
                {
                    "ticker": ticker,
                    "metric": "pe_ratio",
                    "period_ending": period.strftime("%Y-%m-%d"),
                    "raw_value": raw_pe,
                    "value": pe_value,
                    "valid": pe_value is not None and pe_value > 0,
                }
            )

        if roe_row is not None:
            raw_roe = roe_row.iloc[column_index_value]
            roe_value = parse_number(raw_roe, percentage=True)
            records.append(
                {
                    "ticker": ticker,
                    "metric": "roe_ttm",
                    "period_ending": period.strftime("%Y-%m-%d"),
                    "raw_value": raw_roe,
                    "value": roe_value,
                    "valid": roe_value is not None,
                }
            )

    extracted = pd.DataFrame(
        records,
        columns=["ticker", "metric", "period_ending", "raw_value", "value", "valid"],
    )
    return extracted, "; ".join(notes)


def latest_observation(
    values: pd.DataFrame,
    ticker: str,
    metric: str,
    formation_date: str,
) -> tuple[float | None, str, str]:
    """Find the latest valid observation as of a formation date."""
    formation = pd.Timestamp(formation_date)
    metric_values = values[
        values["ticker"].eq(ticker)
        & values["metric"].eq(metric)
        & (pd.to_datetime(values["period_ending"], errors="coerce") <= formation)
    ].copy()

    if metric_values.empty:
        return None, "", "no_prior_valid_observation"

    valid_values = metric_values[metric_values["valid"]].copy()
    if valid_values.empty:
        status = "invalid_or_non_positive" if metric == "pe_ratio" else "invalid_value"
        return None, "", status

    valid_values["period_ending_ts"] = pd.to_datetime(valid_values["period_ending"])
    latest = valid_values.sort_values("period_ending_ts").iloc[-1]
    return float(latest["value"]), str(latest["period_ending"]), "valid"


def build_history(
    universe: pd.DataFrame,
    values: pd.DataFrame,
    unavailable_tickers: set[str],
) -> pd.DataFrame:
    """Create one fundamentals row per ticker and formation date."""
    rows = []
    for formation_date in FORMATION_DATES:
        for company in universe.itertuples(index=False):
            if company.ticker in unavailable_tickers:
                pe_value, pe_date, pe_status = None, "", "missing"
                roe_value, roe_date, roe_status = None, "", "missing"
            else:
                pe_value, pe_date, pe_status = latest_observation(
                    values, company.ticker, "pe_ratio", formation_date
                )
                roe_value, roe_date, roe_status = latest_observation(
                    values, company.ticker, "roe_ttm", formation_date
                )
            rows.append(
                {
                    "formation_date": formation_date,
                    "ticker": company.ticker,
                    "company_name": company.company_name,
                    "pe_ratio": round(pe_value, 6) if pe_value is not None else "",
                    "pe_as_of_date": pe_date,
                    "roe_ttm": round(roe_value, 6) if roe_value is not None else "",
                    "roe_as_of_date": roe_date,
                    "pe_status": pe_status,
                    "roe_status": roe_status,
                }
            )
    return pd.DataFrame(rows, columns=OUTPUT_COLUMNS)


def build_quality_report(
    universe: pd.DataFrame,
    values: pd.DataFrame,
    files_by_ticker: dict[str, Path],
    parse_success: dict[str, bool],
    notes_by_ticker: dict[str, str],
    history: pd.DataFrame,
) -> pd.DataFrame:
    """Create per-ticker extraction diagnostics."""
    rows = []
    for company in universe.itertuples(index=False):
        ticker_values = values[values["ticker"].eq(company.ticker)]
        periods = pd.to_datetime(ticker_values["period_ending"], errors="coerce")
        ticker_history = history[history["ticker"].eq(company.ticker)]
        rows.append(
            {
                "ticker": company.ticker,
                "company_name": company.company_name,
                "file_found": company.ticker in files_by_ticker,
                "parse_success": parse_success.get(company.ticker, False),
                "period_count": int(periods.dropna().nunique()),
                "pe_observation_count": int(
                    ticker_values[ticker_values["metric"].eq("pe_ratio") & ticker_values["valid"]].shape[0]
                ),
                "roe_observation_count": int(
                    ticker_values[ticker_values["metric"].eq("roe_ttm") & ticker_values["valid"]].shape[0]
                ),
                "missing_pe_formation_count": int(ticker_history["pe_status"].ne("valid").sum()),
                "missing_roe_formation_count": int(ticker_history["roe_status"].ne("valid").sum()),
                "earliest_period_ending": (
                    periods.min().strftime("%Y-%m-%d") if periods.notna().any() else ""
                ),
                "latest_period_ending": (
                    periods.max().strftime("%Y-%m-%d") if periods.notna().any() else ""
                ),
                "notes": notes_by_ticker.get(company.ticker, ""),
            }
        )
    return pd.DataFrame(rows)


def check_price_readiness() -> dict[str, str]:
    """Inspect prepared price files needed by the future quarterly backtest."""
    results: dict[str, str] = {}
    if not PRICES_FILE.exists():
        results["prices_daily_backtest.csv"] = "missing"
    else:
        prices = pd.read_csv(PRICES_FILE, parse_dates=["date"])
        covers_full = (
            not prices.empty
            and prices["date"].min() <= pd.Timestamp("2023-06-01")
            and prices["date"].max() >= pd.Timestamp("2026-06-30")
        )
        covers_minimum = (
            not prices.empty
            and prices["date"].min() <= pd.Timestamp("2023-07-01")
            and prices["date"].max() >= pd.Timestamp("2026-06-30")
        )
        if covers_full:
            results["prices_daily_backtest.csv"] = "ready: covers 2023-06-01 through 2026-06-30"
        elif covers_minimum:
            results["prices_daily_backtest.csv"] = (
                "partial: enough date span may exist for 2024-06-30 12-minus-1/low-vol windows"
            )
        else:
            results["prices_daily_backtest.csv"] = (
                f"not ready: covers {prices['date'].min().date()} through {prices['date'].max().date()}"
            )

    if not BENCHMARK_FILE.exists():
        results["benchmark_prices_daily.csv"] = "missing"
    else:
        benchmark = pd.read_csv(BENCHMARK_FILE, parse_dates=["date"])
        covers_holding = (
            not benchmark.empty
            and benchmark["date"].min() <= pd.Timestamp("2024-07-01")
            and benchmark["date"].max() >= pd.Timestamp("2026-06-30")
            and benchmark["ticker"].eq("SPY").any()
        )
        if covers_holding:
            results["benchmark_prices_daily.csv"] = "ready: SPY covers 2024-07-01 through 2026-06-30"
        else:
            results["benchmark_prices_daily.csv"] = (
                f"not ready: covers {benchmark['date'].min().date()} through {benchmark['date'].max().date()}"
                if not benchmark.empty
                else "not ready: no rows"
            )

    results["stock_snapshot_history.csv"] = (
        "ready" if HISTORY_OUTPUT_FILE.exists() else "missing before this run"
    )
    return results


def main() -> None:
    universe = read_universe()
    expected_tickers = universe["ticker"].tolist()
    expected_ticker_set = set(expected_tickers)
    ratio_files = sorted(RATIO_TABLE_DIR.glob("*.csv"))
    files_by_ticker = {
        path.stem.upper(): path
        for path in ratio_files
        if path.stem.upper() in expected_ticker_set
    }
    unmatched_files = [path.name for path in ratio_files if path.stem.upper() not in expected_ticker_set]
    missing_files = [ticker for ticker in expected_tickers if ticker not in files_by_ticker]

    extracted_frames: list[pd.DataFrame] = []
    parse_success: dict[str, bool] = {}
    notes_by_ticker: dict[str, str] = {}
    parsing_failures: list[str] = []

    for ticker in expected_tickers:
        path = files_by_ticker.get(ticker)
        if path is None:
            parse_success[ticker] = False
            notes_by_ticker[ticker] = "missing ratio file"
            continue

        try:
            extracted, notes = parse_ratio_file(path, ticker)
            extracted_frames.append(extracted)
            parse_success[ticker] = True
            notes_by_ticker[ticker] = notes
        except Exception as exc:
            parse_success[ticker] = False
            notes_by_ticker[ticker] = f"parse failure: {exc}"
            parsing_failures.append(ticker)

    values = (
        pd.concat(extracted_frames, ignore_index=True)
        if extracted_frames
        else pd.DataFrame(columns=["ticker", "metric", "period_ending", "raw_value", "value", "valid"])
    )
    values = values.sort_values(["ticker", "metric", "period_ending"], kind="stable").reset_index(drop=True)
    unavailable_tickers = {
        ticker for ticker in expected_tickers if not parse_success.get(ticker, False)
    }
    history = build_history(universe, values, unavailable_tickers)
    quality = build_quality_report(
        universe,
        values,
        files_by_ticker,
        parse_success,
        notes_by_ticker,
        history,
    )

    HISTORY_OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    history.to_csv(HISTORY_OUTPUT_FILE, index=False)
    quality.to_csv(QUALITY_OUTPUT_FILE, index=False)
    values.to_csv(LONG_OUTPUT_FILE, index=False)

    period_dates = pd.to_datetime(values["period_ending"], errors="coerce")
    missing_pe_count = int(history["pe_status"].ne("valid").sum())
    missing_roe_count = int(history["roe_status"].ne("valid").sum())
    pe_valid_pct = history["pe_status"].eq("valid").mean() * 100 if len(history) else 0
    roe_valid_pct = history["roe_status"].eq("valid").mean() * 100 if len(history) else 0
    expected_rows = len(expected_tickers) * len(FORMATION_DATES)

    print("Fundamentals history extraction summary")
    print(f"Expected tickers: {len(expected_tickers)}")
    print(f"Ratio files found: {len(ratio_files)}")
    print(f"Successfully parsed files: {sum(parse_success.values())}")
    print(f"Unmatched ratio files: {unmatched_files or 'None'}")
    print(f"Tickers with missing files: {missing_files or 'None'}")
    print(f"Tickers with parsing failures: {parsing_failures or 'None'}")
    print(f"Total output rows: {len(history)} (expected {expected_rows})")
    print(f"Missing PE count: {missing_pe_count}")
    print(f"Missing ROE count: {missing_roe_count}")
    print(f"Rows with valid PE: {pe_valid_pct:.1f}%")
    print(f"Rows with valid ROE: {roe_valid_pct:.1f}%")
    print(
        "Earliest period ending found: "
        f"{period_dates.min().date() if period_dates.notna().any() else 'N/A'}"
    )
    print(
        "Latest period ending found: "
        f"{period_dates.max().date() if period_dates.notna().any() else 'N/A'}"
    )
    print(f"Final output path: {HISTORY_OUTPUT_FILE.relative_to(PROJECT_ROOT)}")
    print(f"Quality report path: {QUALITY_OUTPUT_FILE.relative_to(PROJECT_ROOT)}")
    print(f"Intermediate long extraction path: {LONG_OUTPUT_FILE.relative_to(PROJECT_ROOT)}")

    print("\nBacktest data readiness check")
    readiness = check_price_readiness()
    readiness["stock_snapshot_history.csv"] = "ready"
    for file_name, status in readiness.items():
        print(f"{file_name}: {status}")


if __name__ == "__main__":
    main()
