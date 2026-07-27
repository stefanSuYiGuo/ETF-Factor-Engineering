"""Parse optional Factor Lab history from raw ratio tables."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

try:
    from parse_backtest_ratio_tables import (
        FORMATION_DATES,
        PROJECT_ROOT,
        RATIO_TABLE_DIR,
        find_row,
        normalize_label,
        parse_date,
        parse_number,
        read_ratio_table,
        read_universe,
    )
except ModuleNotFoundError:
    from scripts.parse_backtest_ratio_tables import (
        FORMATION_DATES,
        PROJECT_ROOT,
        RATIO_TABLE_DIR,
        find_row,
        normalize_label,
        parse_date,
        parse_number,
        read_ratio_table,
        read_universe,
    )


HISTORY_OUTPUT_FILE = PROJECT_ROOT / "data" / "processed" / "optional_factor_history.csv"
INVENTORY_OUTPUT_FILE = PROJECT_ROOT / "data" / "processed" / "optional_factor_data_inventory.csv"
QUALITY_OUTPUT_FILE = PROJECT_ROOT / "data" / "processed" / "optional_factor_quality_report.csv"

DEBT_TO_EQUITY_LABELS = {
    "debt / equity ratio",
    "debt to equity",
    "debt to equity ratio",
    "debt equity ratio",
}
ROIC_LABELS = {
    "return on invested capital roic",
    "return on invested capital",
    "roic",
}
ROA_LABELS = {
    "return on assets roa",
    "return on assets",
    "roa",
}
VALUE_COLUMNS = ["ticker", "metric", "period_ending", "raw_value", "value", "valid"]
HISTORY_COLUMNS = [
    "formation_date",
    "ticker",
    "company_name",
    "debt_to_equity",
    "debt_to_equity_as_of_date",
    "debt_to_equity_status",
    "roic",
    "roic_as_of_date",
    "roic_status",
    "roa",
    "roa_as_of_date",
    "roa_status",
    "profitability_raw",
    "profitability_source",
    "profitability_as_of_date",
    "profitability_status",
    "leverage_risk_raw",
    "leverage_risk_as_of_date",
    "leverage_risk_status",
]


def tolerant_find_row(df: pd.DataFrame, labels: set[str]) -> pd.Series | None:
    row = find_row(df, labels)
    if row is not None:
        return row
    normalized = df.iloc[:, 0].map(normalize_label)
    for index, label in normalized.items():
        if label in labels:
            return df.iloc[index]
        for candidate in labels:
            if candidate in label or label in candidate:
                return df.iloc[index]
    return None


def add_metric_records(
    records: list[dict[str, object]],
    ticker: str,
    period_row: pd.Series,
    metric_row: pd.Series | None,
    metric: str,
    *,
    percentage: bool,
    positive_only: bool,
) -> None:
    if metric_row is None:
        return
    for column_index in range(1, len(period_row)):
        period = parse_date(period_row.iloc[column_index])
        if pd.isna(period):
            continue
        raw_value = metric_row.iloc[column_index] if column_index < len(metric_row) else ""
        value = parse_number(raw_value, percentage=percentage)
        valid = value is not None and (value > 0 if positive_only else True)
        records.append(
            {
                "ticker": ticker,
                "metric": metric,
                "period_ending": period.strftime("%Y-%m-%d"),
                "raw_value": raw_value,
                "value": value,
                "valid": valid,
            }
        )


def parse_optional_file(path: Path, ticker: str) -> tuple[pd.DataFrame, str]:
    df = read_ratio_table(path)
    if df.empty or df.shape[1] < 2:
        raise ValueError("Ratio table has no usable data columns")

    period_row = tolerant_find_row(df, {"period ending"})
    debt_row = tolerant_find_row(df, DEBT_TO_EQUITY_LABELS)
    roic_row = tolerant_find_row(df, ROIC_LABELS)
    roa_row = tolerant_find_row(df, ROA_LABELS)
    notes = []
    if period_row is None:
        raise ValueError("Could not find Period Ending row")
    if debt_row is None:
        notes.append("Debt / Equity row not found")
    if roic_row is None:
        notes.append("ROIC row not found")
    if roa_row is None:
        notes.append("ROA row not found")

    records: list[dict[str, object]] = []
    add_metric_records(
        records,
        ticker,
        period_row,
        debt_row,
        "debt_to_equity",
        percentage=False,
        positive_only=True,
    )
    add_metric_records(
        records,
        ticker,
        period_row,
        roic_row,
        "roic",
        percentage=True,
        positive_only=False,
    )
    add_metric_records(
        records,
        ticker,
        period_row,
        roa_row,
        "roa",
        percentage=True,
        positive_only=False,
    )
    return pd.DataFrame(records, columns=VALUE_COLUMNS), "; ".join(notes)


def latest_observation(
    values: pd.DataFrame,
    ticker: str,
    metric: str,
    formation_date: str,
) -> tuple[float | None, str, str]:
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
        if metric == "debt_to_equity":
            return None, "", "invalid_or_non_positive"
        return None, "", "missing"

    valid_values["period_ending_ts"] = pd.to_datetime(valid_values["period_ending"])
    latest = valid_values.sort_values("period_ending_ts").iloc[-1]
    return float(latest["value"]), str(latest["period_ending"]), "valid"


def rounded(value: float | None) -> float | str:
    return round(value, 6) if value is not None else ""


def build_history(universe: pd.DataFrame, values: pd.DataFrame, unavailable_tickers: set[str]) -> pd.DataFrame:
    rows = []
    for formation_date in FORMATION_DATES:
        for company in universe.itertuples(index=False):
            if company.ticker in unavailable_tickers:
                debt_value, debt_date, debt_status = None, "", "missing"
                roic_value, roic_date, roic_status = None, "", "missing"
                roa_value, roa_date, roa_status = None, "", "missing"
            else:
                debt_value, debt_date, debt_status = latest_observation(
                    values, company.ticker, "debt_to_equity", formation_date
                )
                roic_value, roic_date, roic_status = latest_observation(
                    values, company.ticker, "roic", formation_date
                )
                roa_value, roa_date, roa_status = latest_observation(
                    values, company.ticker, "roa", formation_date
                )

            if roic_status == "valid":
                profitability_raw = roic_value
                profitability_source = "ROIC"
                profitability_date = roic_date
                profitability_status = "valid"
            elif roa_status == "valid":
                profitability_raw = roa_value
                profitability_source = "ROA"
                profitability_date = roa_date
                profitability_status = "valid"
            else:
                profitability_raw = None
                profitability_source = "missing"
                profitability_date = ""
                profitability_status = (
                    "no_prior_valid_observation"
                    if "no_prior_valid_observation" in {roic_status, roa_status}
                    else "missing"
                )

            rows.append(
                {
                    "formation_date": formation_date,
                    "ticker": company.ticker,
                    "company_name": company.company_name,
                    "debt_to_equity": rounded(debt_value),
                    "debt_to_equity_as_of_date": debt_date,
                    "debt_to_equity_status": debt_status,
                    "roic": rounded(roic_value),
                    "roic_as_of_date": roic_date,
                    "roic_status": roic_status,
                    "roa": rounded(roa_value),
                    "roa_as_of_date": roa_date,
                    "roa_status": roa_status,
                    "profitability_raw": rounded(profitability_raw),
                    "profitability_source": profitability_source,
                    "profitability_as_of_date": profitability_date,
                    "profitability_status": profitability_status,
                    "leverage_risk_raw": rounded(debt_value),
                    "leverage_risk_as_of_date": debt_date,
                    "leverage_risk_status": debt_status,
                }
            )
    return pd.DataFrame(rows, columns=HISTORY_COLUMNS)


def status_for_coverage(coverage_pct: float) -> str:
    if coverage_pct >= 0.80:
        return "usable"
    if coverage_pct >= 0.60:
        return "usable_with_warning"
    return "low_coverage"


def build_inventory(history: pd.DataFrame) -> pd.DataFrame:
    rows = []
    specs = [
        ("Leverage Risk", "Debt / Equity Ratio", "leverage_risk"),
        ("Profitability Variant", "ROIC primary, ROA fallback", "profitability"),
    ]
    total = len(history)
    for factor_name, source_metric, prefix in specs:
        status_column = f"{prefix}_status"
        raw_column = f"{prefix}_raw"
        date_column = f"{prefix}_as_of_date"
        valid = history[status_column].eq("valid") & pd.to_numeric(
            history[raw_column], errors="coerce"
        ).notna()
        dates = pd.to_datetime(history.loc[valid, date_column], errors="coerce")
        coverage = float(valid.sum() / total) if total else 0.0
        rows.append(
            {
                "factor_name": factor_name,
                "source_metric": source_metric,
                "valid_row_count": int(valid.sum()),
                "total_row_count": int(total),
                "coverage_pct": round(coverage, 6),
                "ticker_count_with_any_data": int(history.loc[valid, "ticker"].nunique()),
                "formation_date_count_with_any_data": int(history.loc[valid, "formation_date"].nunique()),
                "earliest_observation_date": dates.min().strftime("%Y-%m-%d") if dates.notna().any() else "",
                "latest_observation_date": dates.max().strftime("%Y-%m-%d") if dates.notna().any() else "",
                "status": status_for_coverage(coverage),
                "notes": "Missing optional factor data receives neutral score.",
            }
        )
    return pd.DataFrame(rows)


def build_quality_report(
    universe: pd.DataFrame,
    values: pd.DataFrame,
    files_by_ticker: dict[str, Path],
    parse_success: dict[str, bool],
    notes_by_ticker: dict[str, str],
    history: pd.DataFrame,
) -> pd.DataFrame:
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
                "debt_to_equity_observation_count": int(
                    ticker_values[ticker_values["metric"].eq("debt_to_equity") & ticker_values["valid"]].shape[0]
                ),
                "roic_observation_count": int(
                    ticker_values[ticker_values["metric"].eq("roic") & ticker_values["valid"]].shape[0]
                ),
                "roa_observation_count": int(
                    ticker_values[ticker_values["metric"].eq("roa") & ticker_values["valid"]].shape[0]
                ),
                "missing_leverage_formation_count": int(ticker_history["leverage_risk_status"].ne("valid").sum()),
                "missing_profitability_formation_count": int(ticker_history["profitability_status"].ne("valid").sum()),
                "earliest_period_ending": periods.min().strftime("%Y-%m-%d") if periods.notna().any() else "",
                "latest_period_ending": periods.max().strftime("%Y-%m-%d") if periods.notna().any() else "",
                "notes": notes_by_ticker.get(company.ticker, ""),
            }
        )
    return pd.DataFrame(rows)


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
            extracted, notes = parse_optional_file(path, ticker)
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
        else pd.DataFrame(columns=VALUE_COLUMNS)
    )
    values = values.sort_values(["ticker", "metric", "period_ending"], kind="stable").reset_index(drop=True)
    unavailable_tickers = {
        ticker for ticker in expected_tickers if not parse_success.get(ticker, False)
    }
    history = build_history(universe, values, unavailable_tickers)
    inventory = build_inventory(history)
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
    inventory.to_csv(INVENTORY_OUTPUT_FILE, index=False)
    quality.to_csv(QUALITY_OUTPUT_FILE, index=False)

    expected_rows = len(expected_tickers) * len(FORMATION_DATES)
    leverage_row = inventory[inventory["factor_name"].eq("Leverage Risk")].iloc[0]
    profitability_row = inventory[inventory["factor_name"].eq("Profitability Variant")].iloc[0]
    print("Optional factor history extraction summary")
    print(f"Ratio files found: {len(ratio_files)}")
    print(f"Successfully parsed tickers: {sum(parse_success.values())}")
    print(f"Tickers with missing files: {missing_files or 'None'}")
    print(f"Tickers with parsing failures: {parsing_failures or 'None'}")
    print(f"Total output rows: {len(history)} (expected {expected_rows})")
    print(
        "Leverage Risk coverage: "
        f"{leverage_row['coverage_pct']:.1%} ({leverage_row['status']})"
    )
    print(
        "Profitability Variant coverage: "
        f"{profitability_row['coverage_pct']:.1%} ({profitability_row['status']})"
    )
    print(f"Output created: {HISTORY_OUTPUT_FILE.relative_to(PROJECT_ROOT)}")
    print(f"Output created: {INVENTORY_OUTPUT_FILE.relative_to(PROJECT_ROOT)}")
    print(f"Output created: {QUALITY_OUTPUT_FILE.relative_to(PROJECT_ROOT)}")


if __name__ == "__main__":
    main()
