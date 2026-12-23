#!/usr/bin/env python3
"""SET50-PIT mom6 edge-exhaustion stress — card
edge-exhaust-mom6-pit-verify (OPS-2538, 2026-12-15). Research-only:
never writes ~/set-eval/paper.

Runs the LIVE rule unmodified — live/set_pit_factor_paper.py
run_pit() imported and called directly (custom lookbacks injected by
monkeypatching spf.scores_pit with causal pct_change frames, same
convention as the live mom6 = pct_change(126)) — over four tests:

  1. perturbation grid: lookback {63,126,189,252}d (~3/6/9/12m)
     x topn {5,10,15} x min-turnover {0,25M,50M,100M THB/day median}
  2. cost sensitivity on the canonical cell: COST per side
     {0.15,0.30,0.50,1.00}% (spf.COST patched per run; restored after)
  3. walk-forward: pick (lb,topn) on trailing 3y total_ret, trade the
     next 1y, roll 2017->2025; vs fixed canonical lb126/tn10
  4. regime split: daily strategy-minus-bench excess (bps/day and
     cumulative pp) conditioned on SET50 bench 126d momentum sign and
     drawdown bucket (bench_up / bench_bear dd<-15% / bench_other;
     mom>0 takes precedence in the 3-way label)

Usage (on tony-dell; needs the lab data dir — set_pit_stocks/ and
set50.csv are gitignored, they live in the exec checkout):
  ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/.venv/bin/python \
      research/mom6_pit_stress.py \
      --data-dir ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
      --out /tmp/mom6_stress.json
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

EXP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(EXP / "live"))
import set_factor_paper as sf  # noqa: E402
import set_pit_factor_paper as spf  # noqa: E402

START = "2016-01-01"
LB_LOOKBACKS = (63, 126, 189, 252)          # ~3/6/9/12 trading months
TOPNS = (5, 10, 15)
MIN_TOS = (None, 25e6, 50e6, 100e6)         # THB/day median turnover
COSTS = (0.0015, 0.003, 0.005, 0.01)        # per unit |dw| = per side
CANON_LB, CANON_TN = 126, 10


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=str(EXP / "data"),
                    help="dir with set_pit_stocks/ + set50.csv + "
                         "set_constituents_pit.csv consumers")
    ap.add_argument("--index", default="SET50")
    ap.add_argument("--bench", default="set50.csv")
    ap.add_argument("--stocks", default="set_pit_stocks")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    DATA = Path(a.data_dir)

    P, bench, L = sf.load(DATA, a.stocks, a.bench, want_turnover=True)
    last_date = spf.last_raw_dates(DATA, a.stocks)
    warm = pd.DateOffset(years=2)
    P = P[P.index >= pd.Timestamp(START) - warm]
    bench = bench[bench.index >= pd.Timestamp(START) - warm]
    L = L[L.index >= pd.Timestamp(START) - warm]
    print(f"P {P.shape}, bench {bench.shape}, "
          f"L {'yes' if L is not None else 'no'}", file=sys.stderr)

    # canonical mom6 == pct_change(126); inject the other lookbacks the
    # same causal way (scores are trailing, no lookahead)
    SCORES = {f"lb{lb}": P.pct_change(lb) for lb in LB_LOOKBACKS}
    spf.scores_pit = lambda _P, kind: SCORES[kind]

    def sim(lb, topn, min_to=None, cost=None, start=START, end=None,
            keep_led=False):
        old = spf.COST
        if cost is not None:
            spf.COST = cost
        try:
            led, eq = spf.run_pit(P, bench, last_date, a.index,
                                  f"lb{lb}", topn, start, end,
                                  min_turnover=min_to, turnover=L)
        finally:
            spf.COST = old
        if led.empty:
            return None
        eqs = led["eq"].astype(float)
        dr = eqs.pct_change().dropna()
        yrs = (pd.Timestamp(led["date"].iloc[-1])
               - pd.Timestamp(led["date"].iloc[0])).days / 365.25
        be = led["bench_eq"].astype(float)
        r = dict(
            total_ret=round((eq - 1) * 100, 2),
            cagr=round((eq ** (1 / yrs) - 1) * 100, 2) if yrs else None,
            sharpe=round(float(dr.mean() / dr.std() * np.sqrt(252)), 2)
            if len(dr) > 2 and dr.std() else None,
            maxdd=round(float((eqs / eqs.cummax() - 1).min()) * 100, 2),
            bench_ret=round(float(be.iloc[-1] / be.iloc[0] - 1) * 100, 2),
            excess=round((eq - 1) * 100
                         - float(be.iloc[-1] / be.iloc[0] - 1) * 100, 2),
            n_rt=int((led.get("turnover_bps", 0) > 0).sum()))
        return (r, led) if keep_led else r

    out = {"window": [START, str(P.index[-1].date())],
           "canonical": {"lb": CANON_LB, "topn": CANON_TN,
                         "cost_per_side": spf.COST}}

    # --- 1) perturbation grid (canonical cost) ---
    grid = []
    for lb in LB_LOOKBACKS:
        for tn in TOPNS:
            for mt in MIN_TOS:
                r = sim(lb, tn, mt)
                grid.append(dict(lb=lb, topn=tn,
                                 min_to=(mt or 0) / 1e6,
                                 **{k: v for k, v in r.items()}))
                print("grid", lb, tn, mt, "->", r["total_ret"],
                      r["sharpe"], file=sys.stderr)
    out["perturbation"] = sorted(grid, key=lambda r: -r["sharpe"])
    out["perturbation_stats"] = dict(
        n_cells=len(grid),
        n_positive_excess=sum(1 for r in grid if r["excess"] > 0),
        excess_med=round(float(np.median([r["excess"]
                                          for r in grid])), 2),
        sharpe_med=round(float(np.median([r["sharpe"]
                                          for r in grid])), 2))

    # --- 2) cost sensitivity on canonical cell ---
    costs = []
    for c in COSTS:
        r = sim(CANON_LB, CANON_TN, None, cost=c)
        costs.append(dict(cost_per_side=c, **r))
        print("cost", c, "->", r["total_ret"], r["sharpe"],
              file=sys.stderr)
    out["cost_sensitivity"] = costs

    # --- 3) walk-forward: trailing-3y select, next-1y trade ---
    folds, canon_folds = [], []
    for yr in range(2017, 2026):
        tr0, tr1, te1 = (f"{yr-3}-01-01", f"{yr}-01-01",
                         f"{yr+1}-01-01")
        best, best_r = None, None
        for lb in LB_LOOKBACKS:
            for tn in TOPNS:
                r = sim(lb, tn, None, start=tr0, end=tr1)
                if r and (best_r is None or r["total_ret"] > best_r):
                    best, best_r = (lb, tn), r["total_ret"]
        rt = sim(best[0], best[1], None, start=tr1, end=te1)
        rc = sim(CANON_LB, CANON_TN, None, start=tr1, end=te1)
        folds.append(dict(year=yr, pick=f"lb{best[0]}-tn{best[1]}",
                          train_ret=round(best_r, 2),
                          test_ret=rt["total_ret"] if rt else None,
                          test_bench=rt["bench_ret"] if rt else None,
                          test_sharpe=rt["sharpe"] if rt else None,
                          test_maxdd=rt["maxdd"] if rt else None,
                          canon_ret=rc["total_ret"] if rc else None,
                          canon_bench=rc["bench_ret"] if rc else None))
        canon_folds.append(rc["total_ret"] if rc else 0.0)
        print("wf", yr, best, best_r, "->", folds[-1]["test_ret"],
              file=sys.stderr)
    out["walk_forward"] = folds
    out["wf_canon_sum_ret"] = round(float(np.sum(canon_folds)), 2)
    out["wf_pick_sum_ret"] = round(float(np.nansum(
        [f["test_ret"] or 0 for f in folds])), 2)

    # --- 4) regime split on canonical ledger: excess vs bench ---
    rc, led = sim(CANON_LB, CANON_TN, None, keep_led=True)
    led["date"] = pd.to_datetime(led["date"])
    led = led.set_index("date").sort_index()
    eqs = led["eq"].astype(float)
    be = led["bench_eq"].astype(float)
    led["strat_ret"] = eqs.pct_change()
    led["bench_ret"] = be.pct_change()
    led["xs"] = led["strat_ret"] - led["bench_ret"]
    led["bench_mom126"] = be.pct_change(126)
    led["bench_dd"] = be / be.cummax() - 1
    led["regime"] = np.select(
        [led["bench_mom126"] > 0, led["bench_dd"] < -0.15],
        ["bench_up", "bench_bear"], default="bench_other")
    led["mom_sign"] = np.where(led["bench_mom126"] > 0, "mom+", "mom-")
    reg = {}
    for col in ("regime", "mom_sign"):
        g = led.groupby(col)["xs"].agg(["mean", "count", "sum"])
        reg[col] = {k: dict(xs_bps_day=round(float(v["mean"]) * 1e4, 2),
                            xs_bps_ann=round(float(v["mean"]) * 252
                                             * 1e4, 1),
                            n=int(v["count"]),
                            xs_tot_pp=round(float(v["sum"]) * 100, 2))
                    for k, v in g.iterrows()}
    g2 = led.groupby("regime")[["strat_ret", "bench_ret"]].mean() \
        * 1e4 * 252
    reg["abs_ann_bps"] = {k: dict(strat=round(float(v["strat_ret"]), 1),
                                  bench=round(float(v["bench_ret"]), 1))
                          for k, v in g2.iterrows()}
    reg["xs_pos_rate"] = round(float((led["xs"] > 0).mean()), 4)
    reg["n_days"] = int(len(led))
    out["regime_split"] = reg

    txt = json.dumps(out, indent=1, default=str)
    if a.out:
        Path(a.out).write_text(txt)
    print(txt)


if __name__ == "__main__":
    main()
