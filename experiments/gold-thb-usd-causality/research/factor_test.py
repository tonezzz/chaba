#!/usr/bin/env python3
"""Ad-hoc factor test: monthly-rebalanced top-N baskets vs SET50.

Candidates: 12m momentum, 6m momentum, 12-1 momentum, momentum/vol,
low-vol60. Equal weight, 0.15% cost on turnover, daily drift between
rebalances. Window: --start (default 2016-01-01) -> data end.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
IDX = {"SET", "SET50", "SET100", "SETHD", "MAI"}
COST = 0.0015
TOPN = 10

# argv: [start] [--data DIR] [--stocks SUBDIR] [--bench CSV]
args = [a for a in sys.argv[1:] if not a.startswith("--")]
opts = {sys.argv[i]: sys.argv[i + 1]
        for i in range(1, len(sys.argv) - 1)
        if sys.argv[i] in ("--data", "--stocks", "--bench")}
DATA = Path(opts["--data"]) if "--data" in opts else ROOT / "data"
STK = DATA / (opts.get("--stocks", "set50_stocks"))
BENCH_CSV = opts.get("--bench", "set50.csv")

start = pd.Timestamp(args[0] if args else "2016-01-01")

px = {}
for f in sorted(STK.glob("*.csv")):
    t = f.stem
    if t in IDX:
        continue
    df = pd.read_csv(f, parse_dates=["date"]).set_index("date")
    px[t] = df["close"].astype(float).sort_index()
P = pd.DataFrame(px).sort_index()
bench = pd.read_csv(DATA / BENCH_CSV, parse_dates=["date"]
                    ).set_index("date")["close"].astype(float).sort_index()
cal = bench.index
P = P.reindex(cal, method="ffill")
P = P.loc[P.index >= start - pd.DateOffset(years=2)]  # warmup room
cal = P.index

mom6 = P.pct_change(126)
mom12 = P.pct_change(252)
mom12m1 = P.shift(21).pct_change(231)
vol60 = P.pct_change().rolling(60).std()


def backtest(score, label):
    rebal = set(P.loc[start:].resample("ME").last().index)
    eq, cur_w = 1.0, pd.Series(0.0, index=P.columns)
    eqs, prev_px = [], None
    b0 = bench.loc[bench.index[bench.index >= start][0]]
    for d in cal:
        if d < start:
            prev_px = P.loc[d]
            continue
        if d in rebal:
            sc = score(d).dropna()
            pick = sc.nlargest(TOPN).index
            new_w = pd.Series(0.0, index=P.columns)
            new_w[pick] = 1.0 / len(pick)
            eq *= 1 - COST * float((new_w - cur_w).abs().sum())
            cur_w = new_w
        if prev_px is not None:
            r = (P.loc[d] / prev_px - 1).fillna(0.0)
            eq *= 1 + float((cur_w * r).sum())
        prev_px = P.loc[d]
        eqs.append(eq)
    eqs = pd.Series(eqs, index=cal[cal >= start])
    yrs = (eqs.index[-1] - eqs.index[0]).days / 365.25
    b1 = bench.loc[eqs.index[-1]]
    bh = b1 / b0 - 1
    dd = float((eqs / eqs.cummax() - 1).min())
    dr = eqs.pct_change().dropna()
    sh = float(dr.mean() / dr.std() * np.sqrt(252)) if dr.std() else np.nan
    print(f"{label:<22} ret={eq - 1:+.1%} cagr={(eq ** (1 / yrs) - 1):+.1%} "
          f"sharpe={sh:.2f} maxdd={dd:.1%} | SET50 bh={bh:+.1%}")


S = lambda m: lambda d: m.loc[:d].iloc[-1]
backtest(S(mom12), "top10 mom12")
backtest(S(mom6), "top10 mom6")
backtest(S(mom12m1), "top10 mom12-1")
backtest(lambda d: (mom12.loc[:d].iloc[-1]
                    / (vol60.loc[:d].iloc[-1] + 1e-9)), "top10 mom12/vol60")
backtest(lambda d: -vol60.loc[:d].iloc[-1], "top10 low-vol60")
backtest(lambda d: mom6.loc[:d].iloc[-1]
         / (vol60.loc[:d].iloc[-1] + 1e-9), "top10 mom6/vol60")
