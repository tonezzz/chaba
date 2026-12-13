#!/usr/bin/env python3
"""Liquidity-premium disentangle — is the mom6 basket edge just the
neglect/illiquidity premium? (card set-factor-liquidity-premium, OPS-2222)

Same conventions as live/set_factor_paper.py (the lookahead-fixed
factor_test.py variant): monthly month-end rebalance at close, top-10
equal weight, weights drift between rebalances, cost 0.15% x portfolio
turnover, window --from -> --to (default data end).

Factor under test: trailing-12m median daily turnover in THB
(close*volume — CSVs carry no turnover column; volume is shares).
L = (close*volume).rolling(252, min_periods=126).median() per stock on
its own trading days, then ffilled onto the bench calendar (a slow
median tolerates a few missing days; close is ffilled the same way).

Runs (score panels; NaN = ineligible):
  mom6        : close.pct_change(126)                      [reference]
  liq_desc    : +L   top-10 most-traded  (liquid ~ index?)
  liq_asc     : -L   bottom-10 least-traded (neglect premium)
  mom6_liq    : mom6 where L > cross-sectional median(L)  (mom in liquid half)
  mom6_illiq  : mom6 where L <= cross-sectional median(L) (mom in thin half)

Usage:
  .venv/bin/python research/liquidity_premium_test.py \
      --data data --stocks set50_stocks --bench set50.csv \
      --from 2016-01-04 --to 2026-12-11 --out /tmp/liqout
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
IDX = {"SET", "SET50", "SET100", "SETHD", "MAI"}
COST = 0.0015
TOPN = 10


def load(data_dir, stocks_sub, bench_csv):
    """Close panel + trailing-turnover panel on the bench calendar."""
    STK = Path(data_dir) / stocks_sub
    px, tv = {}, {}
    for f in sorted(STK.glob("*.csv")):
        t = f.stem
        if t in IDX:
            continue
        df = pd.read_csv(f, parse_dates=["date"]).set_index("date") \
            .sort_index()
        c = df["close"].astype(float)
        v = df["volume"].astype(float)
        px[t] = c
        tv[t] = (c * v).replace([np.inf, -np.inf], np.nan).dropna()
    bench = pd.read_csv(Path(data_dir) / bench_csv,
                        parse_dates=["date"]).set_index("date") \
        ["close"].astype(float).sort_index()
    cal = bench.index
    P = pd.DataFrame(px).sort_index().reindex(cal, method="ffill")
    # turnover median on native trading days, then ffill to cal
    T = pd.DataFrame(tv).sort_index()
    L = T.rolling(252, min_periods=126).median() \
        .reindex(cal, method="ffill")
    L = L.reindex(columns=P.columns)
    return P, L, bench


def score_panels(P, L):
    mom6 = P.pct_change(126)
    med = L.median(axis=1)                      # cross-sectional median
    elig_liq = L.gt(med, axis=0)                # above-median turnover
    S = {
        "mom6": mom6,
        "liq_desc": L,
        "liq_asc": -L,
        "mom6_liq": mom6.where(elig_liq),
        "mom6_illiq": mom6.where(~elig_liq & L.notna()),
    }
    return S


def run(P, bench, S, start, end=None):
    """set_factor_paper.run() verbatim, generalized to a score panel."""
    start_ts = pd.Timestamp(start)
    end_ts = pd.Timestamp(end) if end else None
    rebal = set(P.loc[P.index >= start_ts].resample("ME").last().index)
    eq = 1.0
    cur_w = pd.Series(0.0, index=P.columns)
    bidx = bench.index[bench.index >= start_ts]
    bench_b0 = float(bench.loc[bidx[0]]) if len(bidx) \
        else float(bench.iloc[-1])
    prev_px = None
    rows = []
    picks = {}
    for d in P.index:
        if end_ts is not None and d > end_ts:
            break
        if prev_px is not None and d >= start_ts:
            r = (P.loc[d] / prev_px - 1).fillna(0.0)
            eq *= 1 + float((cur_w * r).sum())
            rows.append(dict(
                date=str(d.date()), eq=round(eq, 6),
                bench_eq=round(float(bench.loc[d] / bench_b0), 6),
                n_hold=int((cur_w > 0).sum()),
                holdings=",".join(cur_w[cur_w > 0].index)[:200]))
        prev_px = P.loc[d]
        if d in rebal:
            sc = S.loc[d].dropna()
            pick = sc.nlargest(TOPN).index
            picks[str(d.date())] = list(pick)
            new_w = pd.Series(0.0, index=P.columns)
            new_w[pick] = 1.0 / len(pick)
            to = float((new_w - cur_w).abs().sum())
            eq *= 1 - COST * to
            cur_w = new_w
            if rows:
                rows[-1]["turnover_bps"] = round(to * 1e4, 1)
                rows[-1]["eq"] = round(eq, 6)
    for r_ in rows:
        r_.setdefault("turnover_bps", 0.0)
    return pd.DataFrame(rows), eq, picks


def metrics(led, picks):
    eq = pd.Series(led["eq"].astype(float).values,
                   index=pd.to_datetime(led["date"]))
    bench_eq = pd.Series(led["bench_eq"].astype(float).values,
                         index=eq.index)
    yrs = (eq.index[-1] - eq.index[0]).days / 365.25
    dr = eq.pct_change().dropna()
    bdr = bench_eq.pct_change().dropna()
    return {
        "window": [str(eq.index[0].date()), str(eq.index[-1].date())],
        "years": round(yrs, 2),
        "total_ret_pct": round((float(eq.iloc[-1]) - 1) * 100, 2),
        "cagr_pct": round((float(eq.iloc[-1]) ** (1 / yrs) - 1) * 100, 2)
        if yrs else None,
        "sharpe": round(float(dr.mean() / dr.std() * np.sqrt(252)), 2)
        if len(dr) > 2 and dr.std() else None,
        "maxdd_pct": round(float((eq / eq.cummax() - 1).min()) * 100, 2),
        "bench_ret_pct": round(
            (float(bench_eq.iloc[-1]) / float(bench_eq.iloc[0]) - 1)
            * 100, 2),
        "bench_cagr_pct": round(
            ((float(bench_eq.iloc[-1])
              / float(bench_eq.iloc[0])) ** (1 / yrs) - 1) * 100, 2)
        if yrs else None,
        "bench_sharpe": round(
            float(bdr.mean() / bdr.std() * np.sqrt(252)), 2)
        if len(bdr) > 2 and bdr.std() else None,
        "bench_maxdd_pct": round(
            float((bench_eq / bench_eq.cummax() - 1).min()) * 100, 2),
        "n_rebalances": len(picks),
    }


def bench_metrics(bench, start, end):
    """Index buy-hold stats over the same window (independent of port)."""
    b = bench.loc[(bench.index >= pd.Timestamp(start))
                  & (bench.index <= pd.Timestamp(end))]
    b = b / b.iloc[0]
    yrs = (b.index[-1] - b.index[0]).days / 365.25
    dr = b.pct_change().dropna()
    return {
        "total_ret_pct": round((float(b.iloc[-1]) - 1) * 100, 2),
        "cagr_pct": round((float(b.iloc[-1]) ** (1 / yrs) - 1) * 100, 2),
        "sharpe": round(float(dr.mean() / dr.std() * np.sqrt(252)), 2)
        if len(dr) > 2 and dr.std() else None,
        "maxdd_pct": round(float((b / b.cummax() - 1).min()) * 100, 2),
    }


def overlap(picks_a, picks_b):
    """Mean |intersection| of monthly pick sets."""
    common = sorted(set(picks_a) & set(picks_b))
    if not common:
        return None
    vals = [len(set(picks_a[d]) & set(picks_b[d])) for d in common]
    return round(float(np.mean(vals)), 2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--stocks", required=True)
    ap.add_argument("--bench", required=True,
                    help="primary bench csv (also compared vs the other)")
    ap.add_argument("--bench2", default=None,
                    help="second bench csv for cross-bench stats")
    ap.add_argument("--from", dest="start", default="2016-01-04")
    ap.add_argument("--to", dest="end", default=None)
    ap.add_argument("--runs", default="mom6,liq_desc,liq_asc,"
                                      "mom6_liq,mom6_illiq")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    OUT = Path(a.out)
    OUT.mkdir(parents=True, exist_ok=True)

    P, L, bench = load(a.data, a.stocks, a.bench)
    # warmup for 252d turnover median + 126d mom6
    P = P[P.index >= pd.Timestamp(a.start) - pd.DateOffset(years=2)]
    L = L[L.index >= pd.Timestamp(a.start) - pd.DateOffset(years=2)]
    bench = bench[bench.index >= pd.Timestamp(a.start)
                  - pd.DateOffset(years=2)]
    bench2 = None
    if a.bench2:
        bench2 = pd.read_csv(Path(a.data) / a.bench2,
                             parse_dates=["date"]).set_index("date")[
            "close"].astype(float).sort_index()
        bench2 = bench2[bench2.index >= pd.Timestamp(a.start)
                        - pd.DateOffset(years=2)]

    S = score_panels(P, L)
    end = a.end or str(P.index[-1].date())
    result = {"universe": a.stocks, "n_names": int(P.shape[1]),
              "window": [a.start, end], "cost": COST, "topn": TOPN,
              "turnover_def": "median daily close*volume, 252d "
                              "(min 126), THB",
              "runs": {}, "picks_overlap": {}}
    all_picks = {}
    for name in [r.strip() for r in a.runs.split(",") if r.strip()]:
        led, eq, picks = run(P, bench, S[name], a.start, end)
        led.to_csv(OUT / f"ledger_{a.stocks}_{name}.csv", index=False)
        m = metrics(led, picks)
        tos = led["turnover_bps"].astype(float)
        tos = tos[tos > 0]
        m["avg_rebal_turnover_pct"] = round(
            float(tos.mean()) / 100, 2) if len(tos) else None
        m["final_holdings"] = led["holdings"].iloc[-1]
        # liquidity of the basket at selection time (median THB/day
        # of the 10 picks' trailing-12m median turnover, per rebalance)
        l_at_pick = [float(L.loc[pd.Timestamp(d), p].median())
                     for d, p in picks.items()
                     if pd.Timestamp(d) in L.index]
        if l_at_pick:
            m["pick_med_turnover_m_thb"] = {
                "median": round(float(np.median(l_at_pick)) / 1e6, 1),
                "p10": round(float(np.percentile(l_at_pick, 10))
                             / 1e6, 1),
            }
        result["runs"][name] = m
        all_picks[name] = picks
        print(f"[{a.stocks}] {name:<12} ret={m['total_ret_pct']:+.1f}% "
              f"cagr={m['cagr_pct']:+.1f}% sharpe={m['sharpe']} "
              f"maxdd={m['maxdd_pct']}%", flush=True)

    # bench buy-hold stats over identical window
    result["bench"] = {Path(a.bench).stem: bench_metrics(
        bench, a.start, end)}
    if bench2 is not None:
        result["bench"][Path(a.bench2).stem] = bench_metrics(
            bench2, a.start, end)

    # pick overlaps vs liq_desc and vs mom6 (diagnostic for verdict)
    ref = "liq_desc" if "liq_desc" in all_picks else "mom6"
    for name, pk in all_picks.items():
        if name == ref:
            continue
        result["picks_overlap"][f"{name}__vs__{ref}"] = overlap(
            pk, all_picks[ref])
    if "mom6" in all_picks and "liq_desc" in all_picks:
        result["picks_overlap"]["mom6__vs__liq_desc"] = overlap(
            all_picks["mom6"], all_picks["liq_desc"])
        result["picks_overlap"]["mom6_liq__vs__liq_desc"] = overlap(
            all_picks.get("mom6_liq", {}), all_picks["liq_desc"])

    result["picks"] = all_picks
    with open(OUT / f"summary_{a.stocks}.json", "w") as f:
        json.dump(result, f, indent=2)
    print(json.dumps({"wrote": str(OUT / f'summary_{a.stocks}.json')}))


if __name__ == "__main__":
    main()
