"""Strategy and metrics extracted from the group notebook."""

import numpy as np
import pandas as pd
import statsmodels.api as sm
import yfinance as yf

SECTORS = {'XLK': 'Technology', 'XLF': 'Financials', 'XLE': 'Energy',
           'XLV': 'Health Care', 'XLY': 'Cons. Discretionary', 'XLP': 'Cons. Staples',
           'XLI': 'Industrials', 'XLB': 'Materials', 'XLU': 'Utilities'}

TICKERS = list(SECTORS)

MARKET = 'SPY'

START = '1998-12-01'

END = '2026-12-01'

LOOKBACK = 36

K = 3

REBALANCE = 'monthly'

COST = 0.001

COMMON_START = '2004-01-01'

def backtest(rets, rf, mkt, lookback=LOOKBACK, k=K, rebalance=REBALANCE, cost=COST):
    """Low-beta sector strategy. Returns (monthly results, weights held, trailing betas)."""
    # 1. Trailing betas from excess returns: cov / var
    ex, mkt_ex = rets.sub(rf, axis=0), mkt - rf
    beta = ex.rolling(lookback).cov(mkt_ex).div(mkt_ex.rolling(lookback).var(), axis=0)

    # 2. Target at month-end t: equal weights on the k lowest betas (NaN before the first beta)
    low = beta.rank(axis=1, method='first') <= k
    target = low.div(low.sum(axis=1), axis=0)

    # 3. Rebalancing dates: every month-end, or quarter-ends only
    rebal = target.notna().all(axis=1)
    if rebalance == 'quarterly':
        rebal &= target.index.month.isin([3, 6, 9, 12])
    dates = rets.index[rets.index >= rebal.idxmax()]

    w = target.loc[dates[0]]                         # initial purchase, not charged (as for SPY)
    rows, held = [], {}
    for t, t1 in zip(dates[:-1], dates[1:]):         # decide at the close of t, earn month t+1
        turnover = 0.0
        if rebal.loc[t]:
            turnover = (target.loc[t] - w).abs().sum()
            w = target.loc[t]
        gross = (w * rets.loc[t1]).sum()
        rows.append({'date': t1, 'gross': gross, 'net': gross - cost * turnover,
                     'turnover': turnover, 'beta_p': (w * beta.loc[t]).sum()})
        held[t1] = w
        w = w * (1 + rets.loc[t1]) / (1 + gross)     # weights drift with prices until the next trade

    res = pd.DataFrame(rows).set_index('date')
    res['bench'] = res['beta_p'] * mkt + (1 - res['beta_p']) * rf    # beta-matched benchmark
    return res, pd.DataFrame(held).T, beta

def wealth(r):
    """Value of 1 invested, starting at 1 one month before the first return."""
    v = (1 + r).cumprod()
    v.loc[v.index[0] - pd.DateOffset(months=1)] = 1.0
    return v.sort_index()

def perf_stats(r, rf, mkt, turnover=None):
    """Performance measures of the monthly returns r against the market (SPY)."""
    rf, mkt = rf.loc[r.index], mkt.loc[r.index]
    ex, mkt_ex, active = r - rf, mkt - rf, r - mkt
    v = wealth(r)
    hwm = v.cummax()                                     # high-water mark
    if r.equals(mkt):                                    # SPY against itself
        alpha, t_alpha, beta, ir = 0.0, np.nan, 1.0, np.nan
    else:
        ols = sm.OLS(ex, sm.add_constant(mkt_ex)).fit()  # R_ex = alpha + beta * R_M,ex + e
        alpha, t_alpha, beta = 12 * ols.params.iloc[0], ols.tvalues.iloc[0], ols.params.iloc[1]
        ir = 12 * active.mean() / (np.sqrt(12) * active.std())
    return pd.Series({
        'Ann. return': 12 * r.mean(),
        'CAGR': v.iloc[-1] ** (12 / len(r)) - 1,
        'Volatility': np.sqrt(12) * r.std(),
        'Sharpe ratio': 12 * ex.mean() / (np.sqrt(12) * ex.std()),
        'Alpha (ann.)': alpha,
        't-stat alpha': t_alpha,
        'Beta': beta,
        'Tracking error': np.sqrt(12) * active.std(),
        'Information ratio': ir,
        'Max drawdown': ((hwm - v) / hwm).max(),
        'Turnover (ann.)': np.nan if turnover is None else 12 * turnover.loc[r.index].mean()})

PCT = ['Ann. return', 'CAGR', 'Volatility', 'Alpha (ann.)', 'Tracking error',
       'Max drawdown', 'Turnover (ann.)']

def fmt(table):
    """Display format: % for return-type rows, 2 decimals for ratios."""
    return table.apply(lambda row: row.map(
        lambda x: '' if pd.isna(x) else f'{x:.2%}' if row.name in PCT else f'{x:.2f}'), axis=1)


def load_inputs():
    daily = yf.download(TICKERS + [MARKET], start=START, end=END, interval="1d",
                        auto_adjust=True, progress=False)["Close"]
    prices = daily.groupby(daily.index.to_period("M")).last()[TICKERS + [MARKET]]
    prices.index = prices.index.to_timestamp()
    expected = pd.date_range(START, END, freq="MS", inclusive="left")
    if not prices.index.equals(expected) or prices.isna().any().any():
        raise ValueError("Yahoo Finance did not return the full monthly price sample through November 2026.")
    tbill = pd.read_csv("https://fred.stlouisfed.org/graph/fredgraph.csv?id=TB3MS",
                        index_col=0, parse_dates=True)["TB3MS"]
    returns = (prices / prices.shift(1) - 1).dropna()
    rf = (tbill / 100 / 12).reindex(returns.index)
    if returns.empty or rf.isna().any():
        raise ValueError("The group backtest requires complete monthly returns and T-bill rates.")
    return returns[TICKERS], rf, returns[MARKET]
