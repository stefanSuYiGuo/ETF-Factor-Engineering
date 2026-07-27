# Portfolio Factor Report — Methodology and Results Review

## Model specification

- **Universe:** 49 eligible companies after the demo exclusion
- **Selection date:** 2026-06-30
- **Value:** inverse positive P/E
- **Momentum:** adjusted-price return from approximately t-252 to t-21
- **Quality:** winsorized TTM ROE
- **Low Volatility:** annualized standard deviation of daily adjusted returns
- **Combination:** 25% per normalized factor
- **Selection:** top 10
- **Weighting:** 10% per selected stock

## Results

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

## Result interpretation

The top-ranked stock, AAPL, is driven by very strong Quality and positive Momentum. JNJ and KO are more defensive. GOOG contributes the strongest Momentum profile. MS, JPM, and PG are more Value-oriented. MA and HD demonstrate how strong Quality and Low Volatility can offset weak Momentum.

## Data and modeling caveats

P/E and ROE observation dates can differ across companies because reporting periods differ. Quality is winsorized to reduce the influence of extreme ROE values. Missing Value or Quality data would receive a neutral normalized score, although the selected ten shown here all have completed factor outputs.

The methodology is deliberately simpler than a production multi-factor index and should not be described as an official replication.

---

*Offline AI demo asset. This commentary was pre-generated from the deterministic model output for demonstration reliability and cost control. It does not use live market news, does not make a buy/sell recommendation, and is not investment advice.*
