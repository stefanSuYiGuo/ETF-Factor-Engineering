# Backtest Input Manifest

This repository contains a simplified educational investment demo. These files are prepared inputs for a future quarterly historical simulation; no backtest engine has been implemented here.

## Final CSV Inputs

### data/processed/stock_snapshot_history.csv

Purpose: historical P/E, historical ROE TTM, and formation-date-level fundamental inputs.

Required columns: formation_date, ticker, company_name, pe_ratio, pe_as_of_date, roe_ttm, roe_as_of_date, pe_status, roe_status

Date coverage: formation dates from 2024-06-30 through 2026-06-30.

Ready: True

### data/processed/prices_daily_backtest.csv

Purpose: calculate 12-minus-1 Momentum, 12-month Low Volatility, and portfolio holding-period returns.

Required columns: date, ticker, adjusted_close

Date coverage: 2023-06-01 through 2026-06-30.

Ready: True

### data/processed/benchmark_prices_daily.csv

Purpose: compare portfolio performance against SPY and later calculate benchmark return, excess return, and tracking error.

Required columns: date, ticker, adjusted_close

Ticker: SPY

Date coverage: 2023-06-01 through 2026-06-30.

Ready: True

## Formation Dates

- 2024-06-30
- 2024-09-30
- 2024-12-31
- 2025-03-31
- 2025-06-30
- 2025-09-30
- 2025-12-31
- 2026-03-31
- 2026-06-30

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

- neutral Value score policy applies to missing/invalid PE rows for: SNDK
- formation-date-specific price ineligibility on 2024-06-30: GEV, SNDK

## Overall Input Status

Ready for simplified quarterly historical simulation with documented ticker-level and formation-date-level availability limitations: True
