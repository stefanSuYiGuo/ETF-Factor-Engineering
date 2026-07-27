# Simplified Quarterly Historical Simulation

This is a simplified backtest prototype for the educational four-factor stock selection demo. It is not a production-grade point-in-time backtest.

## Design

- Universe: current 49-stock demo universe.
- Formation dates: 2024-06-30 through 2026-06-30, quarterly.
- Complete holding periods: 2024-07-01 through 2026-06-30.
- Selection: top 10 stocks by equally weighted four-factor composite score.
- Weighting: equal weight at each rebalance.
- Holding: buy-and-hold within each quarter.
- Benchmark: SPY.
- Transaction cost: 0 bps.

## Factors

- Value: earnings yield, `1 / P/E`.
- Momentum: 12-minus-1 return using adjusted prices approximately 21 and 252 trading days before formation.
- Quality: TTM ROE, winsorized cross-sectionally at the 5th and 95th percentiles before scoring.
- Low Volatility: annualized standard deviation of approximately 252 daily returns. Lower is better.

Scores are rank-normalized from -1 to +1 for each formation date. Missing P/E receives neutral Value score 0. Missing ROE receives neutral Quality score 0. Negative ROE is valid. Tickers without enough price history are excluded only for the affected formation date.

Fundamental inputs are approximated using the latest TTM ratio-table observation with period ending on or before each formation date. This version does not apply a 45-day reporting lag. A production-grade version would use point-in-time fundamentals, reporting lags, historical index membership, delisted securities, transaction costs, liquidity constraints, and more robust corporate-action handling.
