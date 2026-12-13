#!/usr/bin/env python3
"""Per-name liquidity sanity for a stocks universe dir.

For each <T>.csv under --stocks: rows, first/last date, median daily
turnover in THB (close*volume), and % of months the name sat in the
top-10 mom6 basket (monthly rebalance, lookahead-free score at
month-end). No liquidity floor exists in factor_test.py /
set_factor_paper.py — this is a sanity report, not a filter.

Usage: python3 universe_liquidity.py --data DIR --stocks SUBDIR \
         [--start 2016-01-01] [--topn 10]
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

IDX = {"SET", "SET50", "SET100", "SETHD", "MAI"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--stocks", required=True)
    ap.add_argument("--start", default="2016-01-01")
    ap.add_argument("--topn", type=int, default=10)
    a = ap.parse_args()
    STK = Path(a.data) / a.stocks
    start = pd.Timestamp(a.start)

    close, turn, picks = {}, {}, {t: 0 for t in
                                [f.stem for f in STK.glob("*.csv")]
                                if t not in IDX}
    for f in sorted(STK.glob("*.csv")):
        t = f.stem
        if t in IDX:
            continue
        df = pd.read_csv(f, parse_dates=["date"]).set_index("date")
        c = df["close"].astype(float).sort_index()
        v = df["volume"].astype(float).sort_index()
        close[t] = c
        turn[t] = (c * v).replace([np.inf, -np.inf], np.nan).dropna()
    P = pd.DataFrame(close).sort_index()
    cal = P.index
    P = P.reindex(cal, method="ffill")
    P = P.loc[P.index >= start - pd.DateOffset(years=1)]
    mom6 = P.pct_change(126)
    n_rebal = 0
    for d in P.loc[P.index >= start].resample("ME").last().index:
        sc = mom6.loc[:d].iloc[-1].dropna()
        for t in sc.nlargest(a.topn).index:
            picks[t] = picks.get(t, 0) + 1
        n_rebal += 1

    rows = []
    for t in sorted(close):
        tn = turn[t]
        rows.append(dict(
            ticker=t,
            rows=len(close[t]),
            first=str(close[t].index[0].date()),
            last=str(close[t].index[-1].date()),
            med_turnover_m_thb=round(float(tn.median() / 1e6), 1)
            if len(tn) else None,
            pct_months_top10=round(100 * picks.get(t, 0) / n_rebal, 1)))
    rep = pd.DataFrame(rows).sort_values("med_turnover_m_thb")
    pd.set_option("display.width", 160)
    print(rep.to_string(index=False))
    print(f"\nn={len(rep)} names, {n_rebal} monthly rebalances "
          f"since {start.date()}")
    print("median turnover across universe: "
          f"{rep['med_turnover_m_thb'].median():.1f}M THB/day")
    low = rep[rep["med_turnover_m_thb"] < 50]
    print(f"names <50M THB/day median turnover: {len(low)}")
    if len(low):
        print(low[["ticker", "med_turnover_m_thb",
                   "pct_months_top10"]].to_string(index=False))


if __name__ == "__main__":
    main()
