import altair as alt
import pandas as pd
import streamlit as st

from final_dashboard_backtest import BETA_BENCHMARK, SECTORS, backtest, performance
from final_group_backtest import load_inputs, perf_stats

st.set_page_config(page_title="Low-Beta Sectors", layout="wide")
st.markdown("""
<style>
[data-testid="stHeader"] { background: transparent; }
[data-testid="stMainBlockContainer"] { max-width: 1200px; padding-top: 3.2rem; }
.st-key-hero {
    background: linear-gradient(112deg, #102f30 15%, #1b5148);
    border-radius: 20px; padding: 1.65rem 2rem;
}
.st-key-hero h1 {
    color: #f5fffa; font-family: Georgia, serif; font-weight: 400;
    font-size: clamp(2.45rem, 5.2vw, 4.5rem); letter-spacing: -.045em;
}
.st-key-hero p { color: #cce9df; }
.st-key-controls, .st-key-performance, .st-key-metrics, .st-key-holdings, .st-key-risk {
    background: #fff; border: 1px solid #dce7e0;
    border-radius: 16px; padding: .45rem .9rem;
}
[data-testid="stMetric"] {
    background: #fff; border: 1px solid #dce7e0;
    border-radius: 16px; padding: 1rem 1.15rem;
}
[data-testid="stMetricValue"] { color: #00695f; font-weight: 650; }
[data-testid="stMetricLabel"] p { color: #38524b; font-size: .86rem; }
[data-baseweb="tab"] { padding-inline: 1rem; }
@media (max-width: 640px) {
    .st-key-hero { padding: 1rem 1.2rem; }
    [data-baseweb="tab"] { padding-inline: .5rem; }
}
</style>
""", unsafe_allow_html=True)

with st.container(key="hero"):
    st.title("Low-Beta Sectors")
    st.write("A defensive U.S. equity strategy across nine SPDR sector ETFs.")

with st.container(key="controls"):
    st.markdown("**Backtest settings**")
    lookback_col, holdings_col, frequency_col = st.columns(3)
    lookback = lookback_col.segmented_control(
        "Beta lookback", [24, 36, 60], default=36, required=True,
        format_func=lambda months: f"{months} months",
        help="How much return history is used to estimate each sector’s beta.",
    )
    count = holdings_col.segmented_control(
        "Sectors held", [2, 3, 4, 5], default=3, required=True,
        help="The portfolio holds the selected number of lowest-beta sectors.",
    )
    frequency = frequency_col.segmented_control(
        "Rebalancing", ["Monthly", "Quarterly"], default="Monthly", required=True,
        help="How often the portfolio selects sectors and resets to equal weights.",
    )
    cost_bp = st.slider("Trading cost (basis points per purchase or sale)", 0, 50, 10)
    st.caption("All settings use January 2004 through November 2026. The full-period base case is in Comparisons.")

@st.cache_data(ttl=3600, show_spinner="Fetching Yahoo Finance and FRED data…")
def load_data():
    return load_inputs()


try:
    sector_returns, rates, spy = load_data()
    growth, returns, weights, rolling_beta, bills, gross, turnover, estimated_beta = backtest(
        sector_returns, rates, spy, lookback, count, frequency, cost_bp=cost_bp, details=True,
    )
except (ValueError, OSError, KeyError) as exc:
    st.error(f"Unable to load the backtest. {exc}")
    st.stop()

metrics = performance(returns, bills)
gross_metrics = performance(gross, bills)
alpha_card, sharpe_card, beta_card = st.columns(3)
alpha_card.metric("Annualized alpha vs. SPY", metrics.loc["Annualized alpha vs. SPY", "Portfolio"])
sharpe_card.metric("Sharpe ratio", metrics.loc["Sharpe ratio", "Portfolio"])
beta_card.metric("Alpha t-statistic", metrics.loc["Alpha t-statistic (OLS)", "Portfolio"])
alpha_t = float(metrics.loc["Alpha t-statistic (OLS)", "Portfolio"])
if abs(alpha_t) < 1.97:
    st.caption("Net alpha is not statistically significant at the 5% level using conventional OLS standard errors.")

colors = alt.Scale(
    domain=["Portfolio", "SPY", BETA_BENCHMARK],
    range=["#00776a", "#465f9e", "#a85b18"],
)


def style_chart(chart):
    return chart.configure(background="white").configure_axis(
        labelColor="#52675f", titleColor="#324c43", gridColor="#e6eee9", domain=False, ticks=False,
    ).configure_legend(
        labelColor="#324c43", titleColor="#324c43",
    ).configure_view(stroke=None)


def line_chart(data, label):
    tidy = data.rename_axis("Date").reset_index().melt("Date", var_name="Series", value_name=label)
    base = alt.Chart(tidy).encode(x=alt.X("Date:T", title=None, axis=alt.Axis(format="%Y")))
    hover = alt.selection_point(
        name=f"inspect_{label.lower()}", fields=["Date"], nearest=True,
        on="pointerover", empty=False, clear="pointerout",
    )
    lines = base.mark_line(strokeWidth=2.5).encode(
        y=alt.Y(f"{label}:Q", title=None, scale=alt.Scale(zero=False)),
        color=alt.Color("Series:N", scale=colors, legend=alt.Legend(title=None, orient="top")),
        strokeDash=alt.StrokeDash(
            "Series:N", scale=alt.Scale(domain=colors.domain, range=[[1, 0], [6, 3], [2, 3]]),
            legend=None,
        ),
    )
    guide = base.transform_pivot("Series", value=label, groupby=["Date"])
    targets = guide.mark_point(opacity=0).add_params(hover)
    rule = guide.mark_rule(color="#81958c").encode(
        opacity=alt.condition(hover, alt.value(0.6), alt.value(0)),
        tooltip=[
            alt.Tooltip("Date:T", format="%b %Y"),
            *[alt.Tooltip(series, type="quantitative", format=".2f") for series in data.columns],
        ],
    ).transform_filter(hover)
    return (lines + targets + rule).properties(height=320)


overview, holdings_tab, risk_tab, comparisons, methodology = st.tabs(
    ["Performance", "Holdings", "Market risk", "Comparisons", "Methodology"]
)


def show_cost_diagnostics(net, gross, rf, turnover):
    drag_bp = 120_000 * (gross["Portfolio"] - net["Portfolio"]).mean()
    annual_turnover = 12 * turnover.mean()
    gross_alpha = perf_stats(gross["Portfolio"], rf, gross["SPY"])["Alpha (ann.)"]
    break_even = (
        f"{10_000 * gross_alpha / annual_turnover:,.0f} bp"
        if annual_turnover > 0 and gross_alpha > 0 else "—"
    )
    drag_card, break_even_card = st.columns(2)
    drag_card.metric("Annual trading-cost drag", f"{drag_bp:,.0f} bp")
    break_even_card.metric("Estimated break-even one-way cost", break_even)
    st.caption("Break-even cost divides gross annualized alpha by annualized turnover. It is an estimate based on this sample.")


with overview:
    with st.container(key="performance"):
        st.subheader("Growth of 1.00 invested")
        st.caption(f"{returns.index[0]:%b %Y} to {returns.index[-1]:%b %Y} · Portfolio is net of trading costs. All series start at 1.00.")
        st.altair_chart(style_chart(line_chart(growth, "Value")), theme=None)
    with st.container(key="metrics"):
        st.subheader("Performance measures")
        report = metrics.rename(columns={"Portfolio": "Portfolio net"})
        report.insert(0, "Portfolio gross", gross_metrics["Portfolio"])
        st.table(report)
        show_cost_diagnostics(returns, gross, bills, turnover)
        active = returns["Portfolio"] - returns["SPY"]
        st.caption(
            f"The portfolio’s annualized return gap versus SPY is {12 * active.mean():+.2%}, "
            f"with {12 ** 0.5 * active.std():.2%} annualized tracking error. "
            "The information ratio is the return gap divided by tracking error."
        )

with holdings_tab:
    with st.container(key="holdings"):
        st.subheader("Sector holdings")
        st.caption("Weights at the start of each return month.")
        held = weights.gt(0)
        sets = held.apply(lambda row: " / ".join(row.index[row]), axis=1)
        most_common = sets.value_counts(normalize=True)
        st.write(f"**Most common holdings:** {most_common.index[0]} ({most_common.iloc[0]:.1%} of months).")
        if len(most_common) == 1:
            st.caption("The holdings never rotate in this scenario. The strategy behaves like a static sector tilt.")
        else:
            st.caption(f"{len(most_common)} distinct combinations. A dominant combination can indicate a persistent defensive tilt.")
        st.caption(f"Annualized turnover is {12 * turnover.mean():.1%} of portfolio value, counting buys and sells.")
        st.line_chart(turnover.rename("Trading volume / portfolio value"), height=145)
        holdings = weights.rename_axis("Date").reset_index().melt("Date", var_name="Sector", value_name="Weight")
        heatmap = alt.Chart(holdings).mark_rect().encode(
            x=alt.X("yearmonth(Date):T", title=None),
            y=alt.Y("Sector:N", sort=list(SECTORS), title=None),
            color=alt.Color("Weight:Q", scale=alt.Scale(range=["#edf3ef", "#00776a"]), legend=alt.Legend(format=".0%")),
            tooltip=[alt.Tooltip("Date:T", format="%b %Y"), "Sector:N", alt.Tooltip("Weight:Q", format=".1%")],
        ).properties(height=200)
        st.altair_chart(style_chart(heatmap), theme=None)

with risk_tab:
    with st.container(key="risk"):
        st.subheader("Rolling beta vs. SPY")
        st.caption("Realized beta over 36 months of excess returns. The lookback control sets the window used to select holdings.")
        st.altair_chart(style_chart(line_chart(rolling_beta.dropna(), "Beta")), theme=None)
        st.subheader("Estimated portfolio beta")
        st.caption("Shown in the month it is estimated. It sets the beta-matched benchmark’s SPY weight for the following month.")
        st.line_chart(estimated_beta, height=230)

with comparisons:
    st.subheader("Monthly vs. quarterly")
    comparison_rows = {}
    for schedule in ("Monthly", "Quarterly"):
        _, net, _, _, rf, before_cost, traded, _ = backtest(
            sector_returns, rates, spy, lookback, count, schedule, cost_bp=cost_bp, details=True,
        )
        before = performance(before_cost, rf)
        after = performance(net, rf)
        comparison_rows[schedule] = {
            "Gross CAGR": before.loc["CAGR", "Portfolio"],
            "Net CAGR": after.loc["CAGR", "Portfolio"],
            "Net Sharpe": after.loc["Sharpe ratio", "Portfolio"],
            "Annualized turnover": f"{12 * traded.mean():.1%}",
        }
    st.table(pd.DataFrame.from_dict(comparison_rows, orient="index"))

    st.subheader("Net Sharpe across all lookbacks and sector counts")
    st.caption(f"{frequency} rebalancing at {cost_bp} bp per trade, January 2004 to November 2026.")
    robust = {}
    for window in (24, 36, 60):
        robust[f"{window} months"] = {}
        for sectors in range(2, 6):
            _, net, _, _, rf = backtest(sector_returns, rates, spy, window, sectors, frequency, cost_bp=cost_bp)
            robust[f"{window} months"][f"{sectors} sectors"] = performance(net, rf).loc["Sharpe ratio", "Portfolio"]
    st.table(pd.DataFrame.from_dict(robust, orient="index"))

    st.subheader("Full-period base case")
    _, base, _, _, base_rf, base_gross, base_turnover, _ = backtest(
        sector_returns, rates, spy, cost_bp=cost_bp, start="2002-01-01", details=True,
    )
    st.caption("36-month lookback · 3 sectors · Monthly · January 2002 to November 2026")
    base_report = performance(base, base_rf).rename(columns={"Portfolio": "Portfolio net"})
    base_report.insert(0, "Portfolio gross", performance(base_gross, base_rf)["Portfolio"])
    st.table(base_report)
    show_cost_diagnostics(base, base_gross, base_rf, base_turnover)

with methodology:
    st.subheader("Strategy and investor fit")
    st.write(
        "This long-only, unlevered U.S. equity strategy is designed for drawdown-averse investors "
        "with a horizon of at least 10 years. It aims to reduce losses in market declines and can "
        "lag in strong bull markets. Research on low-beta investing motivates the test, but evidence "
        "from leveraged long–short stock portfolios does not establish that a long-only sector "
        "portfolio will earn positive alpha."
    )

    st.subheader("Signals and benchmarks")
    st.write(
        "At each rebalance, the portfolio equally weights the sectors with the lowest trailing "
        "betas against SPY. Beta is estimated from monthly excess returns through the signal month. "
        "The trade is assumed to occur at that month’s close, and the new weights earn the following "
        "month’s return. Quarterly weights drift between trades."
    )
    st.write(
        "The beta-matched benchmark resets monthly. Its SPY weight is the holdings-weighted average "
        "of trailing sector betas available at the signal date. The balance earns the T-bill proxy. "
        "The benchmark weight is uncapped."
    )

    st.subheader("Data and trading costs")
    st.write(
        "Yahoo Finance supplies dividend-adjusted monthly prices. Returns begin in January 1999, "
        "the full-period base case begins in January 2002, and interactive comparisons use "
        "January 2004–November 2026. The group notebook approximates the monthly cash return by "
        "dividing FRED’s same-month average three-month T-bill yield (TB3MS, in percent) by 1,200. "
        "The published average is a proxy for the month’s cash return."
    )
    st.write(
        "Turnover adds purchases and sales relative to weights after market drift. The selected "
        "one-way cost times turnover is subtracted from the gross monthly portfolio return. "
        "The model excludes initial entry costs, benchmark trading costs and taxes."
    )

    st.subheader("Reading the results")
    st.write(
        "Alpha is the annualized regression intercept on monthly excess returns versus SPY. "
        "Its t-statistic uses conventional OLS standard errors. Sharpe measures excess return per "
        "unit of excess-return volatility. Information ratio measures active return per unit of "
        "tracking error. Persistent holdings can make the strategy behave like a defensive sector tilt."
    )
    st.write(
        "Key risks include sector concentration, interest-rate sensitivity, noisy beta estimates, "
        "and crowding. XLRE and XLC are excluded for lack of full history. Sector composition changed "
        "with the 2018 communications carve-out and the 2023 move of Visa and Mastercard from "
        "technology to financials."
    )
    st.caption("Black, Jensen & Scholes (1972) · Baker, Bradley & Wurgler (2011) · Frazzini & Pedersen (2014)")
