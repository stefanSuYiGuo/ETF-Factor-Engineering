"""Homepage for the four-factor stock selection demo."""

import streamlit as st

from src.navigation import (
    CALCULATION_PAGE,
    FACTOR_LAB_PAGE,
    HISTORICAL_SIMULATION_PAGE,
    switch_to_registered_page,
)

START_STATE_KEY = "start_factor_calculation"
HISTORICAL_START_STATE_KEY = "start_historical_simulation"


st.set_page_config(
    page_title="Four-Factor Stock Selection Demo",
    layout="wide",
)

st.markdown(
    """
    <style>
    div[data-testid="stButton"] > button[kind="primary"] {
        min-height: 3.35rem;
        padding: 0.75rem 1.25rem;
    }
    div[data-testid="stButton"] > button[kind="primary"] p {
        font-size: 1.08rem;
        font-weight: 700;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

title_col, action_col = st.columns([3.6, 1.4])
with title_col:
    st.title("AI-Assisted Simplified Four-Factor Stock Selection Demo")
    st.markdown(
        "### An educational prototype inspired by publicly disclosed "
        "multi-factor investment concepts."
    )
with action_col:
    st.write("")
    st.write("")
    start_modeling = st.button(
        "Start Modeling",
        type="primary",
        width="stretch",
    )
    start_historical = st.button(
        "Run Backtesting",
        width="stretch",
    )
    st.caption("Run a simplified quarterly historical simulation against SPY.")
    open_factor_lab = st.button(
        "Open Factor Lab",
        width="stretch",
    )
    st.caption("Test factor weights, compare scenarios, and review rebalance trades.")

if start_modeling:
    st.session_state[START_STATE_KEY] = True
    switch_to_registered_page(CALCULATION_PAGE)
if start_historical:
    st.session_state[HISTORICAL_START_STATE_KEY] = True
    switch_to_registered_page(HISTORICAL_SIMULATION_PAGE)
if open_factor_lab:
    switch_to_registered_page(FACTOR_LAB_PAGE)
st.warning(
    "This application is a simplified educational prototype. It is not an "
    "official Goldman Sachs implementation, an investable index, investment "
    "advice, or a performance claim."
)

st.header("Project Background")
st.markdown(
    """
The project begins with the **top 50 US companies by market capitalization**.
The original source universe contains 50 companies, but **SpaceX / SPCX is
excluded from this demo because no `stock_snapshot` data is being provided for
it**. The effective calculation universe will therefore contain **49
companies**.

The model will later use P/E ratios, trailing-twelve-month (TTM) return on
equity, and adjusted daily stock prices. Python will perform all deterministic
calculations. AI may later explain calculated results, but it will not calculate
factor scores.

P/E and ROE observation dates may differ across companies because companies
have different reporting periods. For each company, the demo uses the latest
available observation as of the model selection date.
"""
)

st.header("Data Used")
universe_col, fundamentals_col, prices_col = st.columns(3)

with universe_col:
    st.subheader("Universe Data")
    st.markdown(
        """
- Company name
- Ticker
- Market capitalization
- Country
"""
    )

with fundamentals_col:
    st.subheader("Fundamental Snapshot")
    st.markdown(
        """
- P/E ratio
- P/E observation date
- TTM ROE
- ROE observation date
"""
    )

with prices_col:
    st.subheader("Daily Price Data")
    st.markdown(
        """
- Trading date
- Ticker
- Adjusted closing price
- Approximately 12 months of history
"""
    )

st.info(
    "The methodology remains visible here. Use **Start Modeling** above to "
    "calculate and review the four individual raw factors."
)

st.header("Four-Factor Methodology")
value_tab, momentum_tab, quality_tab, volatility_tab = st.tabs(
    ["Value", "Momentum", "Quality", "Low Volatility"]
)

with value_tab:
    st.subheader("Value — Earnings Yield")
    st.latex(r"\mathrm{ValueRaw}_i = \frac{1}{\mathrm{PE}_i}")
    st.markdown(
        """
- A lower positive P/E produces a higher earnings yield.
- A higher earnings yield represents a stronger Value signal.
"""
    )
    st.markdown("**Illustrative example — not real company data**")
    st.table(
        {
            "Stock": ["Stock A", "Stock B", "Stock C"],
            "P/E": [10, 20, 40],
            "Earnings Yield": ["10.0%", "5.0%", "2.5%"],
        }
    )
    st.markdown("**Planned missing-data rule**")
    st.markdown(
        """
- If P/E is missing, zero, or negative, the Value score will later be set to 0.
- A score of 0 represents a neutral factor score.
- The stock will not be excluded solely because Value data is unavailable.
- The result will be marked as **“Value data unavailable.”**
"""
    )

with momentum_tab:
    st.subheader("Momentum — 12-Month Return Excluding the Most Recent Month")
    st.latex(r"\mathrm{Momentum}_i = \frac{P_{t-21}}{P_{t-252}} - 1")
    st.markdown(
        """
- $P_{t-252}$ is the adjusted price approximately 12 months earlier.
- $P_{t-21}$ is the adjusted price approximately one month earlier.
- The most recent 21 trading days are skipped.
- No beta adjustment or volatility adjustment is applied in this simplified demo.
"""
    )
    st.markdown("**Illustrative example**")
    st.table(
        {
            "Input": [
                "12-month-earlier adjusted price",
                "One-month-earlier adjusted price",
                "Momentum",
            ],
            "Value": ["100", "125", "125 / 100 − 1 = 25%"],
        }
    )

with quality_tab:
    st.subheader("Quality — Return on Equity")
    st.latex(r"\mathrm{QualityRaw}_i = \mathrm{ROE}_i")
    st.markdown(
        """
- Higher TTM ROE represents a stronger Quality signal.
- The same ROE measure is used for banks, insurers, technology companies, and
  industrial companies.
- This is a deliberate simplification.
"""
    )
    st.markdown("**Planned outlier treatment: 5th/95th percentile winsorization**")
    st.markdown(
        """
- Values below the cross-sectional 5th percentile will be replaced with the
  5th-percentile value.
- Values above the cross-sectional 95th percentile will be replaced with the
  95th-percentile value.
- The original ROE will still be retained for display.
- The winsorized ROE will later be used for ranking.

In plain English, this limits the influence of one extremely high or low ROE so
that it cannot dominate the model.
"""
    )

with volatility_tab:
    st.subheader("Low Volatility — Annualized Volatility of Daily Returns")
    st.latex(r"r_{i,t} = \frac{P_{i,t}}{P_{i,t-1}} - 1")
    st.latex(r"\mathrm{Vol}_i = \mathrm{StdDev}(r_{i,t}) \times \sqrt{252}")
    st.markdown(
        """
- Daily returns are calculated from adjusted closing prices.
- Approximately 252 daily returns are used.
- Volatility is annualized using the square root of 252.
- Lower volatility is better.
- Stocks can be ranked directly from lowest volatility to highest volatility.
- Market capitalization is not part of this simplified Low Volatility factor.
"""
    )
    st.latex(r"\mathrm{LowVolRaw}_i = -\mathrm{Vol}_i")
    st.caption(
        "The implementation may instead retain positive volatility and rank it "
        "directly from lowest to highest."
    )

st.header("Model Flow")
st.caption(
    "Current and planned workflow — raw-factor calculation is implemented; "
    "scoring, ranking, and selection remain planned."
)
st.markdown(
    """
**Top 50 US companies**  
→ **Exclude unavailable demo observations such as SpaceX**  
→ **49-company effective universe**  
→ **Calculate four raw factors**  
→ **Handle missing values and extreme values**  
→ **Convert factor values into comparable scores**  
→ **Combine factor scores**  
→ **Rank stocks**  
→ **Select a portfolio**
"""
)

st.header("Key Simplifications")
left_col, right_col = st.columns(2)
with left_col:
    st.markdown(
        """
- Value uses only inverse P/E.
- Quality uses only TTM ROE.
- Momentum is not beta-adjusted.
- Momentum is not volatility-adjusted.
"""
    )
with right_col:
    st.markdown(
        """
- Low Volatility does not include inverse market capitalization.
- No sector, industry, country, or beta constraints are currently applied.
- No turnover optimization is currently applied.
- This is not an exact replication of the official ActiveBeta methodology.
"""
    )
