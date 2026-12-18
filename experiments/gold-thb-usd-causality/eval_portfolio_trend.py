#!/usr/bin/env python3
"""In-sample eval: do portfolio_snapshot.py's v1 trend rules (or any
simple trend variant) beat buy-and-hold on the 8 tracked series, net
of plausible costs?  (card fund-index-trend-rule-eval, OPS-2417)

Series (data/, gitignored — scp from tony-dell lab dir):
  k-fixed-a / k-wpbalanced / k-treasury / k-fixedpro  fund NAV (kind=fund)
  tdex-set50                                       TDEX SET50 ETF (kind=etf)
  set / set50 / mai                                indices (kind=index;
                                                  traded via ETFs ~ same cost)

Rules — long/flat, signal at close of day t, position earns from t+1
(same fill="close" convention as live/paper_trade.py).  Warmup (NaN
signal) = flat, EXCEPT v1-flat-dn which follows the literal advice
map: only a confirmed downtrend (close<SMA50 AND close<SMA200) goes
flat; warming/mixed/uptrend all = HOLD = invested.

  v1-flat-dn  flat only in confirmed downtrend (the actionable reading
              of HOLD/AVOID-new-buys; "avoid" applied symmetrically)
  sma50       long iff close > SMA50
  sma200      long iff close > SMA200
  dualma      long iff SMA50 > SMA200
  s50s200     long iff close>SMA50 AND close>SMA200 (strict uptrend)
  tsmom6      long iff 126d return > 0
  tsmom12     long iff 252d return > 0  (classic TSMOM)

Costs: round-trip fraction charged half per side on each position
flip; B&H pays one entry half.  Grids: fund {0, 10, 25}bps RT,
etf/index {0, 15, 25}bps RT (card spec: fund NAV ~0-25bps, SET ETF
~15-25bps).

Usage (from repo root):
    uv run --no-project --with pandas --with numpy \
        python experiments/gold-thb-usd-causality/eval_portfolio_trend.py
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"

ASSETS = [
    ("K-FA", "k-fixed-a.csv",      "nav",   "fund"),
    ("K-WP", "k-wpbalanced.csv",  "nav",   "fund"),
    ("K-TR", "k-treasury.csv",    "nav",   "fund"),
    ("K-FX", "k-fixedpro.csv",    "nav",   "fund"),
    ("TDX",  "tdex-set50.csv",    "close", "etf"),
    ("SET",  "set.csv",           "close", "index"),
    ("S50",  "set50.csv",         "close", "index"),
    ("MAI",  "mai.csv",           "close", "index"),
]

COST_GRIDS = {
    "fund":  [0.0, 0.0010, 0.0025],
    "etf":   [0.0, 0.0015, 0.0025],
    "index": [0.0, 0.0015, 0.0025],
}
# measured offer/bid (data/*, 2026-12): K-FA/K-TR/K-FX ~0.1bps RT
# (frictionless direct), K-WP ~50bps front-end load on offer -> use
# 50bps-RT grid for it.  TDX/index proxies priced at card's 15-25bps.
ASSET_COST_GRID = {"K-WP": [0.0, 0.0025, 0.005]}
ANN = 252


def load(fname, col):
    p = DATA / fname
    if not p.exists():
        return None
    df = pd.read_csv(p, parse_dates=["date"]).set_index("date").sort_index()
    s = pd.to_numeric(df[col], errors="coerce").dropna()
    return s[~s.index.duplicated(keep="last")] if len(s) else None


def fund_spread(fname):
    """Median (offer-bid)/nav in bps — the tradable NAV spread."""
    p = DATA / fname
    if not p.exists():
        return np.nan
    df = pd.read_csv(p)
    for c in ("nav", "offer", "bid"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df.dropna(subset=["nav", "offer", "bid"])
    df = df[(df["offer"] > 0) & (df["bid"] > 0)]
    if df.empty:
        return np.nan
    return float(((df["offer"] - df["bid"]) / df["nav"] * 1e4).median())


def positions(px):
    """-> dict rule -> pd.Series of 0/1 target positions (close-t)."""
    sma50 = px.rolling(50).mean()
    sma200 = px.rolling(200).mean()
    r126 = px / px.shift(126) - 1
    r252 = px / px.shift(252) - 1
    dn = (px < sma50) & (px < sma200)          # NaN-safe: False
    up_both = (px > sma50) & (px > sma200)
    sig = {
        # literal v1 advice map: only confirmed downtrend = AVOID;
        # warming/mixed/uptrend all HOLD -> invested (incl. warmup)
        "v1-flat-dn": (~dn).astype(float),
        "sma50": (px > sma50).astype(float),
        "sma200": (px > sma200).astype(float),
        "dualma": (sma50 > sma200).astype(float),
        "s50s200": up_both.astype(float),
        "tsmom6": (r126 > 0).astype(float),
        "tsmom12": (r252 > 0).astype(float),
    }
    # warmup honesty: NaN comparisons -> False -> 0 already; except
    # v1-flat-dn which stays 1 through warmup by design (HOLD default).
    return {k: v.fillna(0.0) for k, v in sig.items()}


def backtest(px, pos, cost_rt):
    """pos[t] decided at close t, earns from t+1. Returns metrics."""
    ret = px.pct_change()
    pos = pos.reindex(px.index).fillna(0.0)
    held = pos.shift(1).fillna(0.0)             # position during day t
    strat_ret = (held * ret).fillna(0.0)
    flips = int((pos.diff().abs().fillna(0.0) > 0).sum())
    # charge half-RT per flip at close of day t (reduces wealth then)
    wealth = 1.0
    eq = np.empty(len(px))
    for i in range(len(px)):
        if i > 0:
            wealth *= 1.0 + strat_ret.iloc[i]
            if pos.iloc[i] != pos.iloc[i - 1]:
                wealth *= 1.0 - cost_rt / 2.0
        eq[i] = wealth
    eq = pd.Series(eq, index=px.index)
    total = eq.iloc[-1] / eq.iloc[0] - 1
    yrs = max((px.index[-1] - px.index[0]).days / 365.25, 1e-9)
    cagr = (1 + total) ** (1 / yrs) - 1 if total > -1 else -1.0
    dd = (eq / eq.cummax() - 1).min()
    sd = strat_ret.std()
    sharpe = (strat_ret.mean() / sd * np.sqrt(ANN)
              if sd and not np.isnan(sd) else np.nan)
    return {
        "ret%": total * 100, "cagr%": cagr * 100, "maxdd%": dd * 100,
        "sharpe": sharpe, "expo%": float(held.mean() * 100),
        "flips": flips,
    }


def buyhold(px, cost_rt):
    """B&H: invested from first close; pays one entry half-cost."""
    m = backtest(px, pd.Series(1.0, index=px.index), 0.0)
    tot = (1 + m["ret%"] / 100) * (1 - cost_rt / 2) - 1
    yrs = max((px.index[-1] - px.index[0]).days / 365.25, 1e-9)
    m["ret%"] = tot * 100
    m["cagr%"] = ((1 + tot) ** (1 / yrs) - 1) * 100 if tot > -1 else -100
    return m


def main():
    rows = []
    for key, fname, col, kind in ASSETS:
        px = load(fname, col)
        if px is None or len(px) < 260:
            print(f"{key:5s} SKIP ({fname}: "
                  f"{'missing' if px is None else len(px)} rows)")
            continue
        pos = positions(px)
        grid = ASSET_COST_GRID.get(key, COST_GRIDS[kind])
        hi = grid[-1]
        bh_hi = buyhold(px, hi)
        bh_g = buyhold(px, 0.0)
        spread_bps = fund_spread(fname) if kind == "fund" else np.nan
        for rule, p in pos.items():
            g = backtest(px, p, 0.0)
            n_hi = backtest(px, p, hi)
            # mid cost too where grid has 3 levels
            n_mid = backtest(px, p, grid[1]) if len(grid) > 2 else n_hi
            rows.append(dict(
                asset=key, kind=kind, rule=rule,
                n=len(px), start=str(px.index[0].date()),
                end=str(px.index[-1].date()),
                spread_bps=spread_bps,
                gross_ret=g["ret%"], net_hi=n_hi["ret%"],
                net_mid=n_mid["ret%"],
                bh_gross=bh_g["ret%"], bh_net=bh_hi["ret%"],
                dd=n_hi["maxdd%"], sharpe=n_hi["sharpe"],
                expo=n_hi["expo%"], flips=n_hi["flips"],
                bh_dd=bh_hi["maxdd%"], bh_sharpe=buyhold_sharpe(px),
            ))
    df = pd.DataFrame(rows)
    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 50)
    for key, _, _, _ in ASSETS:
        sub = df[df.asset == key]
        if sub.empty:
            continue
        print(f"\n=== {key} ===")
        print(sub[["rule", "n", "gross_ret", "net_mid", "net_hi",
                   "bh_gross", "bh_net", "dd", "bh_dd", "sharpe",
                   "bh_sharpe", "expo", "flips"]].to_string(
            index=False, float_format=lambda x: f"{x:8.2f}"))
    out = HERE / "eval_portfolio_trend_results.csv"
    df.to_csv(out, index=False)
    print(f"\nwrote {out}")


def buyhold_sharpe(px):
    ret = px.pct_change().dropna()
    sd = ret.std()
    return ret.mean() / sd * np.sqrt(ANN) if sd else np.nan


if __name__ == "__main__":
    sys.exit(main())
