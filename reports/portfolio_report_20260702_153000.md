# Portfolio Factor Report — Selection Mechanics

## Method

Each stock receives four cross-sectional scores from -1 to +1:

- higher Earnings Yield is better for Value;
- higher 12-minus-1 return is better for Momentum;
- higher winsorized TTM ROE is better for Quality;
- lower annualized volatility is better for Low Volatility.

The composite score is the simple average of the four factor scores.

## Why the top names ranked highly

**AAPL (Rank 1, Composite 0.44):** Quality is the primary driver at **0.96**, supported by Momentum (**0.46**) and Low Volatility (**0.58**). Negative Value reduces, but does not reverse, the total score.

**JNJ (Rank 2, Composite 0.38):** Strong Low Volatility (**0.92**) and Value (**0.40**) provide the foundation. Momentum is positive and Quality is only slightly negative.

**KO (Rank 3, Composite 0.29):** The strongest Low Volatility score in the selected set (**0.96**) combines with positive Quality (**0.42**) and modestly positive Value.

**GOOG (Rank 4, Composite 0.26):** Momentum (**0.62**) is the strongest positive contributor, with smaller support from Quality and Value.

## Complete selected portfolio

| Rank | Ticker | Value | Momentum | Quality | Low Vol | Composite | Weight |
|---:|:---|---:|---:|---:|---:|---:|---:|
| 1 | AAPL | -0.25 | 0.46 | 0.96 | 0.58 | 0.44 | 10% |
| 2 | JNJ | 0.40 | 0.29 | -0.08 | 0.92 | 0.38 | 10% |
| 3 | KO | 0.15 | -0.38 | 0.42 | 0.96 | 0.29 | 10% |
| 4 | GOOG | 0.08 | 0.62 | 0.29 | 0.04 | 0.26 | 10% |
| 5 | MS | 0.75 | 0.25 | -0.33 | 0.33 | 0.25 | 10% |
| 6 | MA | -0.04 | -0.88 | 0.96 | 0.79 | 0.21 | 10% |
| 7 | MRK | 0.46 | 0.42 | -0.25 | 0.21 | 0.21 | 10% |
| 8 | HD | 0.33 | -0.92 | 0.96 | 0.42 | 0.20 | 10% |
| 9 | JPM | 0.88 | -0.50 | -0.29 | 0.67 | 0.19 | 10% |
| 10 | PG | 0.71 | -0.79 | 0.00 | 0.83 | 0.19 | 10% |

## Construction outcome

The top ten are selected strictly by descending composite score, with alphabetical ticker ordering used only for exact ties. The portfolio then assigns 10% to each selected stock.

---

*Offline AI demo asset. This commentary was pre-generated from the deterministic model output for demonstration reliability and cost control. It does not use live market news, does not make a buy/sell recommendation, and is not investment advice.*
