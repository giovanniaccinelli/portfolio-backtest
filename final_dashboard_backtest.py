"""Adapt the group notebook's results for the Streamlit dashboard."""

import numpy as np
import pandas as pd

from final_group_backtest import COMMON_START, SECTORS, backtest as group_backtest, fmt, perf_stats, wealth

BETA_BENCHMARK = "Beta-matched SPY"


def backtest(sectors, rates, spy, lookback=36, sectors_held=3, frequency="Monthly",
             cost_bp=0, start=COMMON_START, details=False):
    result, held, _ = group_backtest(
        sectors, rates, spy, lookback, sectors_held, frequency.lower(), cost_bp / 10_000,
    )
    result = result.loc[start:]
    returns = result[["net", "bench"]].rename(columns={"net": "Portfolio", "bench": BETA_BENCHMARK})
    returns.insert(1, "SPY", spy.loc[result.index])
    gross = returns.assign(Portfolio=result["gross"])
    bills = rates.loc[result.index]
    market = returns["SPY"] - bills
    rolling_beta = returns.sub(bills, axis=0).rolling(36).cov(market).div(market.rolling(36).var(), axis=0)
    output = wealth(returns).rename_axis("Date"), returns, held.loc[result.index], rolling_beta, bills
    estimated_beta = result["beta_p"].rename("Portfolio estimated beta")
    estimated_beta.index = estimated_beta.index - pd.DateOffset(months=1)
    return (*output, gross, result["turnover"], estimated_beta) if details else output


def performance(returns, bills):
    stats = pd.DataFrame({
        name: perf_stats(returns[name], bills, returns["SPY"]) for name in returns.columns
    })
    metrics = fmt(stats).replace("", "—").rename(index={
        "Alpha (ann.)": "Annualized alpha vs. SPY",
        "t-stat alpha": "Alpha t-statistic (OLS)",
        "Information ratio": "Information ratio vs. SPY",
    })
    metrics = metrics.drop(index="Turnover (ann.)")
    active = returns["Portfolio"] - returns[BETA_BENCHMARK]
    tracking_error = active.std()
    label = "Information ratio vs. beta-matched SPY"
    metrics.loc[label] = "—"
    if tracking_error > 0:
        metrics.loc[label, "Portfolio"] = f"{np.sqrt(12) * active.mean() / tracking_error:.2f}"
    return metrics
