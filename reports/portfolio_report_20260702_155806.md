# Portfolio Factor Report — Portfolio Construction Perspective

## Construction result

The model ranks eligible stocks by a 25/25/25/25 composite of Value, Momentum, Quality, and Low Volatility. The top ten are then equal weighted.

## Rank structure

The composite-score range within the selected portfolio is **0.19 to 0.44**. AAPL and JNJ have a visible lead over the lower half of the selected group, while ranks 6 through 10 are tightly clustered between **0.19 and 0.21**.

That clustering matters: the bottom portion of the selected portfolio is likely to be more sensitive to modest changes in factor weights or input data.

## Factor structure

The selected portfolio has positive average scores in Value, Quality, and Low Volatility. Momentum is negative on average. The model therefore produces a portfolio that is supported more by valuation, profitability, and defensive price behavior than by uniform recent price strength.

## Selected portfolio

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

## Equal-weight implication

Each stock receives 10%, regardless of whether its composite score is 0.44 or 0.19. This keeps the demo transparent, but it intentionally ignores the magnitude of score differences.

---

*Offline AI demo asset. This commentary was pre-generated from the deterministic model output for demonstration reliability and cost control. It does not use live market news, does not make a buy/sell recommendation, and is not investment advice.*
