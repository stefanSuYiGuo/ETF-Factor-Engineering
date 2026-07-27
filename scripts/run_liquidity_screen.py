"""Run the default baseline liquidity screen."""

from __future__ import annotations

from pathlib import Path
import sys

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.backtest_engine import OUTPUT_DIR  # noqa: E402
from src.factor_scenario_engine import create_trade_list  # noqa: E402
from src.liquidity_screen_engine import LiquidityDataError, run_liquidity_screen  # noqa: E402


TRADE_LIST_FILE = OUTPUT_DIR / "rebalance_trade_list.csv"
BASELINE_SELECTIONS_FILE = OUTPUT_DIR / "backtest_rebalance_selections.csv"


def load_or_create_baseline_trade_list() -> pd.DataFrame:
    if TRADE_LIST_FILE.is_file():
        trade_list = pd.read_csv(TRADE_LIST_FILE)
        if "scenario_name" in trade_list.columns and trade_list["scenario_name"].astype(str).eq("Baseline").any():
            return trade_list[trade_list["scenario_name"].astype(str).eq("Baseline")].copy()
    if not BASELINE_SELECTIONS_FILE.is_file():
        raise LiquidityDataError("Run the historical simulation before running the liquidity screen.")
    selections = pd.read_csv(BASELINE_SELECTIONS_FILE)
    trade_list = create_trade_list(selections, assumed_aum=100_000_000, scenario_name="Baseline")
    trade_list.to_csv(TRADE_LIST_FILE, index=False)
    return trade_list


def main() -> None:
    trade_list = load_or_create_baseline_trade_list()
    result = run_liquidity_screen(
        trade_list,
        adtv_window=60,
        max_participation_rate=0.10,
    )
    flags = result.results["liquidity_flag"].value_counts().to_dict()
    dates = sorted(result.results["formation_date"].astype(str).unique())
    print("Liquidity screen complete")
    print("Scenario name: Baseline")
    print(f"Trade rows: {len(result.results)}")
    print(f"Date range: {dates[0] if dates else 'N/A'} through {dates[-1] if dates else 'N/A'}")
    print("ADTV window: 60")
    print("Max participation rate: 10%")
    print(f"Count by liquidity flag: {flags}")
    print(f"Max participation observed: {result.results['participation_rate'].max(skipna=True):.2%}")
    print(f"Max days to trade: {result.results['days_to_trade'].max(skipna=True):.2f}")
    print(f"Results path: {result.output_paths['results'].relative_to(PROJECT_ROOT)}")
    print(f"Summary path: {result.output_paths['summary'].relative_to(PROJECT_ROOT)}")


if __name__ == "__main__":
    main()
