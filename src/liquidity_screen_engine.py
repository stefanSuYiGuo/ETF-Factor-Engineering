"""Liquidity screening for rebalance trade lists."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from src.backtest_engine import OUTPUT_DIR, PROJECT_ROOT


VOLUME_FILE = PROJECT_ROOT / "data" / "processed" / "prices_volume_daily_backtest.csv"
LIQUIDITY_OUTPUT_DIR = OUTPUT_DIR / "liquidity"
LIQUIDITY_RESULTS_FILE = LIQUIDITY_OUTPUT_DIR / "liquidity_screen_results.csv"
LIQUIDITY_SUMMARY_FILE = LIQUIDITY_OUTPUT_DIR / "liquidity_summary_by_rebalance.csv"
TRADE_COLUMNS = [
    "scenario_name",
    "formation_date",
    "previous_formation_date",
    "ticker",
    "company_name",
    "previous_weight",
    "new_weight",
    "weight_change",
    "action",
    "assumed_aum",
    "trade_notional",
]
VOLUME_COLUMNS = ["date", "ticker", "adjusted_close", "volume", "dollar_volume"]
RESULT_COLUMNS = [
    "scenario_name",
    "formation_date",
    "ticker",
    "company_name",
    "action",
    "previous_weight",
    "new_weight",
    "weight_change",
    "assumed_aum",
    "trade_notional",
    "absolute_trade_notional",
    "adtv_window",
    "average_daily_dollar_volume",
    "participation_rate",
    "max_participation_rate",
    "days_to_trade",
    "liquidity_flag",
    "liquidity_notes",
]
SUMMARY_COLUMNS = [
    "scenario_name",
    "formation_date",
    "adtv_window",
    "max_participation_rate",
    "total_gross_trade_notional",
    "easy_count",
    "moderate_count",
    "watch_count",
    "high_risk_count",
    "data_unavailable_count",
    "max_participation_rate_observed",
    "max_days_to_trade",
    "average_participation_rate",
    "notes",
]
ALLOWED_ADTV_WINDOWS = {30, 60, 90}
ALLOWED_MAX_PARTICIPATION_RATES = {0.05, 0.10, 0.20}


class LiquidityDataError(ValueError):
    """Raised when liquidity inputs are structurally unusable."""


@dataclass
class LiquidityScreenResult:
    results: pd.DataFrame
    summary: pd.DataFrame
    output_paths: dict[str, Path]


def _resolve(path: str | Path) -> Path:
    path = Path(path)
    return path if path.is_absolute() else PROJECT_ROOT / path


def _require_columns(frame: pd.DataFrame, columns: list[str], label: str) -> None:
    missing = [column for column in columns if column not in frame.columns]
    if missing:
        raise LiquidityDataError(f"{label} is missing columns: {', '.join(missing)}")


def load_volume_data(volume_path: str | Path = VOLUME_FILE) -> pd.DataFrame:
    path = _resolve(volume_path)
    if not path.is_file():
        raise LiquidityDataError(
            "Liquidity data has not been prepared yet. Run: python scripts/download_backtest_volume.py"
        )
    volume = pd.read_csv(path, dtype={"ticker": "string"})
    _require_columns(volume, VOLUME_COLUMNS, path.name)
    volume = volume.copy()
    volume["ticker"] = volume["ticker"].str.strip().str.upper()
    volume["date"] = pd.to_datetime(volume["date"], errors="coerce")
    volume["adjusted_close"] = pd.to_numeric(volume["adjusted_close"], errors="coerce")
    volume["volume"] = pd.to_numeric(volume["volume"], errors="coerce")
    volume["dollar_volume"] = pd.to_numeric(volume["dollar_volume"], errors="coerce")
    if volume["date"].isna().any():
        raise LiquidityDataError(f"{path.name} contains invalid date values.")
    if volume.duplicated(["ticker", "date"]).any():
        raise LiquidityDataError(f"{path.name} contains duplicate ticker-date rows.")
    return volume.sort_values(["ticker", "date"], kind="stable").reset_index(drop=True)


def prepare_trade_list(trade_list_df: pd.DataFrame) -> pd.DataFrame:
    _require_columns(trade_list_df, TRADE_COLUMNS, "trade_list_df")
    trades = trade_list_df.copy()
    trades["ticker"] = trades["ticker"].astype("string").str.strip().str.upper()
    trades["formation_date"] = pd.to_datetime(trades["formation_date"], errors="coerce")
    if trades["formation_date"].isna().any():
        raise LiquidityDataError("trade_list_df contains invalid formation_date values.")
    for column in [
        "previous_weight",
        "new_weight",
        "weight_change",
        "assumed_aum",
        "trade_notional",
    ]:
        trades[column] = pd.to_numeric(trades[column], errors="coerce")
    return trades


def liquidity_flag(participation_rate: float | None) -> str:
    if participation_rate is None or pd.isna(participation_rate):
        return "Data Unavailable"
    if participation_rate <= 0.02:
        return "Easy"
    if participation_rate <= 0.05:
        return "Moderate"
    if participation_rate <= 0.10:
        return "Watch"
    return "High Risk"


def calculate_row_liquidity(
    trade: pd.Series,
    volume: pd.DataFrame,
    adtv_window: int,
    max_participation_rate: float,
) -> dict[str, object]:
    absolute_notional = abs(float(trade["trade_notional"])) if pd.notna(trade["trade_notional"]) else np.nan
    if str(trade["action"]) == "Hold" and (pd.isna(absolute_notional) or absolute_notional == 0):
        adtv = np.nan
        participation = 0.0
        days = 0.0
        flag = "Easy"
        notes = "Hold with no trade notional."
    else:
        ticker_volume = volume[
            volume["ticker"].eq(trade["ticker"])
            & volume["date"].le(trade["formation_date"])
        ].sort_values("date", kind="stable")
        valid_volume = ticker_volume[
            ticker_volume["dollar_volume"].notna()
            & (ticker_volume["dollar_volume"] > 0)
        ].tail(adtv_window)
        if len(valid_volume) < adtv_window:
            adtv = np.nan
            participation = np.nan
            days = np.nan
            flag = "Data Unavailable"
            notes = f"Only {len(valid_volume)} valid trailing dollar-volume observations; {adtv_window} required."
        else:
            adtv = float(valid_volume["dollar_volume"].mean())
            if adtv <= 0 or pd.isna(absolute_notional):
                participation = np.nan
                days = np.nan
                flag = "Data Unavailable"
                notes = "ADTV or trade notional is unavailable."
            else:
                participation = float(absolute_notional / adtv)
                days = float(absolute_notional / (adtv * max_participation_rate))
                flag = liquidity_flag(participation)
                notes = ""

    return {
        "scenario_name": trade["scenario_name"],
        "formation_date": trade["formation_date"].strftime("%Y-%m-%d"),
        "ticker": trade["ticker"],
        "company_name": trade["company_name"],
        "action": trade["action"],
        "previous_weight": trade["previous_weight"],
        "new_weight": trade["new_weight"],
        "weight_change": trade["weight_change"],
        "assumed_aum": trade["assumed_aum"],
        "trade_notional": trade["trade_notional"],
        "absolute_trade_notional": absolute_notional,
        "adtv_window": adtv_window,
        "average_daily_dollar_volume": adtv,
        "participation_rate": participation,
        "max_participation_rate": max_participation_rate,
        "days_to_trade": days,
        "liquidity_flag": flag,
        "liquidity_notes": notes,
    }


def build_summary(results: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (scenario_name, formation_date, adtv_window, max_rate), group in results.groupby(
        ["scenario_name", "formation_date", "adtv_window", "max_participation_rate"],
        sort=True,
    ):
        rows.append(
            {
                "scenario_name": scenario_name,
                "formation_date": formation_date,
                "adtv_window": adtv_window,
                "max_participation_rate": max_rate,
                "total_gross_trade_notional": float(group["absolute_trade_notional"].sum()),
                "easy_count": int(group["liquidity_flag"].eq("Easy").sum()),
                "moderate_count": int(group["liquidity_flag"].eq("Moderate").sum()),
                "watch_count": int(group["liquidity_flag"].eq("Watch").sum()),
                "high_risk_count": int(group["liquidity_flag"].eq("High Risk").sum()),
                "data_unavailable_count": int(group["liquidity_flag"].eq("Data Unavailable").sum()),
                "max_participation_rate_observed": float(group["participation_rate"].max(skipna=True))
                if group["participation_rate"].notna().any()
                else np.nan,
                "max_days_to_trade": float(group["days_to_trade"].max(skipna=True))
                if group["days_to_trade"].notna().any()
                else np.nan,
                "average_participation_rate": float(group["participation_rate"].mean(skipna=True))
                if group["participation_rate"].notna().any()
                else np.nan,
                "notes": "Data Unavailable means ADTV could not be calculated for one or more rows."
                if group["liquidity_flag"].eq("Data Unavailable").any()
                else "",
            }
        )
    return pd.DataFrame(rows, columns=SUMMARY_COLUMNS)


def run_liquidity_screen(
    trade_list_df: pd.DataFrame,
    volume_path: str | Path = VOLUME_FILE,
    adtv_window: int = 60,
    max_participation_rate: float = 0.10,
) -> LiquidityScreenResult:
    if adtv_window not in ALLOWED_ADTV_WINDOWS:
        raise LiquidityDataError("adtv_window must be 30, 60, or 90.")
    if max_participation_rate not in ALLOWED_MAX_PARTICIPATION_RATES:
        raise LiquidityDataError("max_participation_rate must be 0.05, 0.10, or 0.20.")
    trades = prepare_trade_list(trade_list_df)
    volume = load_volume_data(volume_path)
    results = pd.DataFrame(
        [
            calculate_row_liquidity(row, volume, adtv_window, max_participation_rate)
            for _, row in trades.iterrows()
        ],
        columns=RESULT_COLUMNS,
    )
    summary = build_summary(results)
    LIQUIDITY_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    results.to_csv(LIQUIDITY_RESULTS_FILE, index=False)
    summary.to_csv(LIQUIDITY_SUMMARY_FILE, index=False)
    return LiquidityScreenResult(
        results=results,
        summary=summary,
        output_paths={
            "results": LIQUIDITY_RESULTS_FILE,
            "summary": LIQUIDITY_SUMMARY_FILE,
        },
    )
