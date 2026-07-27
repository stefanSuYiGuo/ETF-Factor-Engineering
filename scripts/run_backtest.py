"""Run the simplified quarterly historical simulation and write output files."""

from __future__ import annotations

import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.backtest_engine import run_quarterly_backtest  # noqa: E402


def main() -> None:
    result = run_quarterly_backtest()
    metrics = result.metrics_df.set_index("metric")["display_value"]
    excluded = sorted(
        set(
            result.all_scores_df.loc[
                ~result.all_scores_df["eligible_for_formation"], "ticker"
            ]
        )
    )
    missing_pe_count = int(result.all_scores_df["pe_status"].ne("valid").sum())
    missing_roe_count = int(result.all_scores_df["roe_status"].ne("valid").sum())

    print("Simplified Quarterly Historical Simulation complete")
    print("\nInput files used")
    print("  data/processed/stock_snapshot_history.csv")
    print("  data/processed/prices_daily_backtest.csv")
    print("  data/processed/benchmark_prices_daily.csv")
    print("\nOutput files created")
    for path in result.output_paths.values():
        print(f"  {path.relative_to(PROJECT_ROOT)}")
    print("\nSummary")
    print(f"  Formation dates processed: {result.all_scores_df['formation_date'].nunique()}")
    print(f"  Complete holding periods: {len(result.period_summary_df)}")
    print(
        "  Daily return date range: "
        f"{result.daily_returns_df['date'].min()} through {result.daily_returns_df['date'].max()}"
    )
    print(f"  Final portfolio total return: {metrics.get('Portfolio Total Return', 'N/A')}")
    print(f"  Final SPY total return: {metrics.get('SPY Total Return', 'N/A')}")
    print(f"  Tracking error: {metrics.get('Tracking Error', 'N/A')}")
    print(f"  Information ratio: {metrics.get('Information Ratio', 'N/A')}")
    print(
        "  Tickers excluded due to insufficient price history: "
        f"{', '.join(excluded) if excluded else 'None'}"
    )
    print(f"  Missing P/E count: {missing_pe_count}")
    print(f"  Missing ROE count: {missing_roe_count}")


if __name__ == "__main__":
    main()
