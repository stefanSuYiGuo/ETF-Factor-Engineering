"""Optional Factor Lab scoring utilities."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from src.backtest_engine import FORMATION_DATES, OUTPUT_DIR, PROJECT_ROOT
from src.factor_engine import normalize_rank_scores


OPTIONAL_FACTOR_HISTORY_FILE = PROJECT_ROOT / "data" / "processed" / "optional_factor_history.csv"
OPTIONAL_FACTOR_SCORES_FILE = OUTPUT_DIR / "optional_factor_scores.csv"
OPTIONAL_FACTOR_INVENTORY_FILE = PROJECT_ROOT / "data" / "processed" / "optional_factor_data_inventory.csv"

OPTIONAL_FACTOR_SCORE_COLUMNS = ["leverage_risk_score", "profitability_score"]
OPTIONAL_FACTOR_LABELS = {
    "leverage_risk_score": "Leverage Risk",
    "profitability_score": "Profitability Variant",
}
OPTIONAL_SCORE_COLUMNS = [
    "formation_date",
    "ticker",
    "company_name",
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


class OptionalFactorDataError(ValueError):
    """Raised when optional factor data is missing or invalid."""


def _require_file(path: Path) -> None:
    if not path.is_file():
        raise OptionalFactorDataError(f"Optional factor data is not prepared yet. Run: python scripts/parse_optional_factor_history.py")


def load_optional_history(path: Path = OPTIONAL_FACTOR_HISTORY_FILE) -> pd.DataFrame:
    _require_file(path)
    history = pd.read_csv(path, dtype={"ticker": "string"})
    required = {
        "formation_date",
        "ticker",
        "company_name",
        "leverage_risk_raw",
        "leverage_risk_as_of_date",
        "leverage_risk_status",
        "profitability_raw",
        "profitability_source",
        "profitability_as_of_date",
        "profitability_status",
    }
    missing = sorted(required - set(history.columns))
    if missing:
        raise OptionalFactorDataError(
            "optional_factor_history.csv is missing columns: " + ", ".join(missing)
        )
    history = history.copy()
    history["ticker"] = history["ticker"].str.strip().str.upper()
    history["formation_date"] = pd.to_datetime(history["formation_date"], errors="coerce")
    if history["formation_date"].isna().any():
        raise OptionalFactorDataError("optional_factor_history.csv has invalid formation_date values.")
    expected_dates = [pd.Timestamp(date) for date in FORMATION_DATES]
    actual_dates = sorted(history["formation_date"].dropna().unique())
    if actual_dates != expected_dates:
        raise OptionalFactorDataError("optional_factor_history.csv formation dates do not match the backtest dates.")
    for column in ["leverage_risk_as_of_date", "profitability_as_of_date"]:
        parsed = pd.to_datetime(history[column], errors="coerce")
        present = history[column].notna() & history[column].astype(str).str.len().gt(0)
        if (parsed[present] > history.loc[present, "formation_date"]).any():
            raise OptionalFactorDataError(f"{column} contains dates later than formation_date.")
    history["formation_date"] = history["formation_date"].dt.strftime("%Y-%m-%d")
    history["leverage_risk_raw"] = pd.to_numeric(history["leverage_risk_raw"], errors="coerce")
    history["profitability_raw"] = pd.to_numeric(history["profitability_raw"], errors="coerce")
    return history


def score_optional_factors(history: pd.DataFrame) -> pd.DataFrame:
    frames = []
    for _, group in history.groupby("formation_date", sort=True):
        scored = group.copy()
        scored["leverage_risk_score"] = normalize_rank_scores(
            scored["leverage_risk_raw"],
            higher_is_better=False,
        ).fillna(0.0)
        scored["profitability_score"] = normalize_rank_scores(
            scored["profitability_raw"],
            higher_is_better=True,
        ).fillna(0.0)
        frames.append(scored)
    result = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=OPTIONAL_SCORE_COLUMNS)
    return result[OPTIONAL_SCORE_COLUMNS].copy()


def write_optional_factor_scores(
    history_path: Path = OPTIONAL_FACTOR_HISTORY_FILE,
    output_path: Path = OPTIONAL_FACTOR_SCORES_FILE,
) -> pd.DataFrame:
    history = load_optional_history(history_path)
    scores = score_optional_factors(history)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    scores.to_csv(output_path, index=False)
    return scores


def load_optional_factor_scores(path: Path = OPTIONAL_FACTOR_SCORES_FILE) -> pd.DataFrame:
    _require_file(path)
    scores = pd.read_csv(path, dtype={"ticker": "string"})
    missing = sorted(set(OPTIONAL_SCORE_COLUMNS) - set(scores.columns))
    if missing:
        raise OptionalFactorDataError(
            "optional_factor_scores.csv is missing columns: " + ", ".join(missing)
        )
    scores = scores.copy()
    scores["ticker"] = scores["ticker"].str.strip().str.upper()
    scores["formation_date"] = pd.to_datetime(scores["formation_date"], errors="coerce").dt.strftime("%Y-%m-%d")
    for column in OPTIONAL_FACTOR_SCORE_COLUMNS + ["leverage_risk_raw", "profitability_raw"]:
        scores[column] = pd.to_numeric(scores[column], errors="coerce")
    scores[OPTIONAL_FACTOR_SCORE_COLUMNS] = scores[OPTIONAL_FACTOR_SCORE_COLUMNS].fillna(0.0)
    return scores[OPTIONAL_SCORE_COLUMNS].copy()


def load_optional_inventory(path: Path = OPTIONAL_FACTOR_INVENTORY_FILE) -> pd.DataFrame | None:
    if not path.is_file():
        return None
    return pd.read_csv(path)


if __name__ == "__main__":
    output = write_optional_factor_scores()
    print(f"Optional factor scores created: {OPTIONAL_FACTOR_SCORES_FILE.relative_to(PROJECT_ROOT)}")
    print(f"Rows: {len(output)}")
