#!/usr/bin/env python3
"""vi_screen_backtest.py — Phase 1+2 for card vi-value-investor.

Point-in-time VI screens on the SET50 fundamentals+valuation panel
(vi_value_panel.jsonl, built by vi_value_panel.py) vs buy-hold.

SCREENS (all ranks are cross-sectional percentiles within each
month-end snapshot — PIT-safe by construction; thresholds on raw
fields are absolute):

  cheap_triple : ey>=p66  AND pb<=p33  AND dy>=p66
                cheap on all three axes simultaneously
  ey_value     : ey>=p66  AND roe_ttm>=0.08
                high earnings yield, still profitable
  div_cash     : dy>=p66  AND dy>=0.03  AND ocf_to_ni>=0.8
                real dividend yield with cash-flow cover
  qual_value   : roe_ttm>=p66 AND ey>=p50 AND rev_growth_yoy>0
                quality-at-reasonable-price
  cheap_book   : book_yield>=p66 AND lev_equity<=p66
                cheap book value without distress leverage
  ew_univ      : CONTROL — every name with a usable panel row,
                equal weight (isolates stock-picking from the
                equal-weight/universe effect)

Backtest conventions mirror live/set_factor_paper.py:
  * rebalance at each month-end close (bench = set50.csv calendar)
  * equal weight, weights drift with prices between rebalances
  * cost 0.15% x turnover per rebalance
  * max 15 names per screen (top by primary metric when more pass)
  * benchmarks: SET50 index close, equal-weight full universe
  * survivorship caveat: universe = current 51 SET50 names only
    (set-pit-constituents card is backlog); window 2023-02..2026-11
    is set by panel coverage (needs FY(Y-1)+prior-year quarterlies).

Usage:
  vi_screen_backtest.py [--data DIR] [--from 2023-02-01]
                        [--to 2026-11-30] [--topn 15] [--json OUT]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
IDX = {"SET", "SET50", "SET100", "SETHD", "MAI"}
COST = 0.0015
FACT = "set50_factsheets"


def pct_rank(s: pd.Series) -> pd.Series:
    return s.rank(pct=True)


def screens_at(row: dict) -> dict:
    """Boolean screen membership for one panel row (already has
    cross-sectional pct fields attached by caller)."""
    out = {}
    ey, pb, dy = row.get("ey"), row.get("pb"), row.get("dy")
    roe, by, lev = row.get("roe_ttm"), row.get("book_yield"), \
        row.get("lev_equity")
    ocf_ni, rg = row.get("ocf_to_ni"), row.get("rev_growth_yoy")
    out["cheap_triple"] = bool(
        ey is not None and pb is not None and dy is not None
        and row["ey_p"] >= 0.66 and row["pb_p"] <= 0.34
        and row["dy_p"] >= 0.66)
    out["ey_value"] = bool(
        ey is not None and roe is not None
        and row["ey_p"] >= 0.66 and roe >= 0.08)
    out["div_cash"] = bool(
        dy is not None and ocf_ni is not None
        and row["dy_p"] >= 0.66 and dy >= 0.03 and ocf_ni >= 0.8)
    out["qual_value"] = bool(
        roe is not None and rg is not None and ey is not None
        and row["roe_p"] >= 0.66 and row["ey_p"] >= 0.50 and rg > 0)
    out["cheap_book"] = bool(
        by is not None and lev is not None
        and row["by_p"] >= 0.66 and row["lev_p"] <= 0.66)
    out["ew_univ"] = True
    return out


def attach_ranks(rows):
    """Add cross-sectional pct ranks per month-end to each row."""
    df = pd.DataFrame(rows)
    for col, name in (("ey", "ey_p"), ("pb", "pb_p"), ("dy", "dy_p"),
                      ("roe_ttm", "roe_p"), ("book_yield", "by_p"),
                      ("lev_equity", "lev_p")):
        df[name] = df.groupby("date")[col].rank(pct=True)
    return df


def load_prices(data: Path):
    px = {}
    for f in sorted((data / "set50_stocks").glob("*.csv")):
        t = f.stem
        if t in IDX:
            continue
        df = pd.read_csv(f, parse_dates=["date"]).set_index("date")
        px[t] = df["close"].astype(float).sort_index()
    bench = pd.read_csv(data / "set50.csv", parse_dates=["date"]) \
        .set_index("date")["close"].astype(float).sort_index()
    return px, bench


def month_ends(px_wide, bench):
    cal = bench.index
    P = px_wide.reindex(cal, method="ffill")
    me = P.resample("ME").last().dropna(how="all").index
    return P, me


def backtest(P, bench, picks_by_date, topn, start, end):
    """picks_by_date: {Timestamp: [tickers]} — equal weight, drift,
    0.15% turnover cost. Returns daily equity + bench series."""
    start_ts, end_ts = pd.Timestamp(start), pd.Timestamp(end)
    eq = 1.0
    cur = pd.Series(0.0, index=P.columns)
    bmask = bench.index >= start_ts
    b0 = float(bench.loc[bmask].iloc[0]) if bmask.any() \
        else float(bench.iloc[0])
    prev = None
    out_eq, out_b, out_n = [], [], []
    picks = {pd.Timestamp(k): v for k, v in picks_by_date.items()}
    for d in P.index:
        if d < start_ts:
            prev = P.loc[d]
            continue
        if d > end_ts:
            break
        if prev is not None:
            r = (P.loc[d] / prev - 1).fillna(0.0)
            eq *= 1 + float((cur * r).sum())
        # rebalance at month-end close
        if d in picks:
            names = [t for t in picks[d] if t in P.columns][:topn]
            new_w = pd.Series(0.0, index=P.columns)
            if names:
                new_w[names] = 1.0 / len(names)
            turn = float((new_w - cur).abs().sum())
            eq *= 1 - COST * turn
            cur = new_w
        out_eq.append(eq)
        out_b.append(float(bench.loc[d] / b0))
        out_n.append(int((cur > 0).sum()))
        prev = P.loc[d]
    idx = P.index[(P.index >= start_ts) & (P.index <= end_ts)]
    return (pd.Series(out_eq, index=idx), pd.Series(out_b, index=idx),
            pd.Series(out_n, index=idx))


def stats(eq, bench_eq):
    r = eq.pct_change().dropna()
    b = bench_eq.pct_change().dropna()
    days = len(r)
    yrs = days / 252
    tot = float(eq.iloc[-1] / eq.iloc[0])
    cagr = tot ** (1 / yrs) - 1 if yrs > 0 else float("nan")
    sharpe = float(r.mean() / r.std() * np.sqrt(252)) \
        if r.std() > 0 else float("nan")
    btot = float(bench_eq.iloc[-1] / bench_eq.iloc[0])
    dd = float((eq / eq.cummax() - 1).min())
    return {"tot_ret": round(tot - 1, 4), "cagr": round(cagr, 4),
            "sharpe": round(sharpe, 3), "maxdd": round(dd, 4),
            "bench_ret": round(btot - 1, 4),
            "bench_cagr": round(btot ** (1 / yrs) - 1
                                if yrs > 0 else float("nan"), 4),
            "bench_sharpe": round(
                float(b.mean() / b.std() * np.sqrt(252))
                if b.std() > 0 else float("nan"), 3)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "data"))
    ap.add_argument("--from", dest="start", default="2023-02-01")
    ap.add_argument("--to", dest="end", default="2026-11-30")
    ap.add_argument("--topn", type=int, default=15)
    ap.add_argument("--json", default=None)
    args = ap.parse_args()
    data = Path(args.data)

    rows = [json.loads(l) for l in
            open(data / FACT / "vi_value_panel.jsonl")]
    df = attach_ranks(rows)
    df = df[(df["date"] >= args.start) & (df["date"] <= args.end)]

    # screen membership per row
    mem = df.apply(lambda r: pd.Series(screens_at(r.to_dict())), axis=1)
    df = pd.concat([df.reset_index(drop=True),
                    mem.reset_index(drop=True)], axis=1)

    # picks at each month-end: screen members with fresh price
    picks = {}
    primary = {"cheap_triple": "ey", "ey_value": "ey", "div_cash": "dy",
               "qual_value": "roe_ttm", "cheap_book": "book_yield",
               "ew_univ": "mktcap"}
    for date, g in df.groupby("date"):
        p = {}
        for s in primary:
            cand = g[g[s] & g["price"].notna()]
            if s == "ew_univ":
                p[s] = list(cand["ticker"])
                continue
            cand = cand.sort_values(primary[s], ascending=False)
            p[s] = list(cand["ticker"])
        picks[pd.Timestamp(date)] = p

    px_map, bench = load_prices(data)
    P = pd.DataFrame({t: s for t, s in px_map.items()}).sort_index()
    P = P.reindex(bench.index, method="ffill")

    results = {}
    curves = {}
    for s in list(primary) + ["SET50"]:
        if s == "SET50":
            bidx = bench.index[(bench.index >= pd.Timestamp(args.start))
                               & (bench.index <= pd.Timestamp(args.end))]
            b0 = float(bench.loc[bidx[0]])
            eq = bench.loc[bidx] / b0
            curves[s] = eq
            results[s] = stats(eq, eq)
            continue
        pk = {d: v[s] for d, v in picks.items()}
        eq, beq, n = backtest(P, bench, pk, args.topn,
                              args.start, args.end)
        curves[s] = eq
        results[s] = stats(eq, beq)
        results[s]["avg_hold"] = round(float(n.mean()), 1)

    # equal-weight universe benchmark (daily rebalanced)
    all_names = sorted({r["ticker"] for r in rows})
    cols = [t for t in all_names if t in P.columns]
    ew_px = P[cols].dropna(how="all")
    rets = ew_px.pct_change().fillna(0)
    ew_daily = (1 + rets.mean(axis=1)).cumprod()
    ew_daily = ew_daily[(ew_daily.index >= pd.Timestamp(args.start))
                        & (ew_daily.index <= pd.Timestamp(args.end))]
    ew_daily = ew_daily / ew_daily.iloc[0]
    bench_al = bench.loc[ew_daily.index]
    b0 = float(bench_al.iloc[0])
    results["EW_UNIVERSE"] = stats(ew_daily, bench_al / b0)
    curves["EW_UNIVERSE"] = ew_daily

    print(f"window {args.start}..{args.end}  topn={args.topn}")
    hdr = f"{'screen':<14}{'tot%':>8}{'cagr%':>8}{'sharpe':>8}" \
          f"{'maxDD%':>8}{'bench%':>8}{'vs_bench':>9}{'avgN':>6}"
    print(hdr)
    for s, st in results.items():
        ex = st["tot_ret"] - st["bench_ret"]
        print(f"{s:<14}{st['tot_ret']*100:>8.1f}"
              f"{st['cagr']*100:>8.1f}{st['sharpe']:>8.2f}"
              f"{st['maxdd']*100:>8.1f}{st['bench_ret']*100:>8.1f}"
              f"{ex*100:>+8.1f}{st.get('avg_hold', float('nan')):>6.1f}")

    if args.json:
        Path(args.json).write_text(json.dumps(
            {"window": [args.start, args.end], "topn": args.topn,
             "results": results}, indent=2))


if __name__ == "__main__":
    main()
