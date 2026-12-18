#!/usr/bin/env python3
"""Pooled avoid-long overlay study — card lab-event-window-fade-study.

Leg (b) of the fade follow-up: OPS-0077 showed scheduled-event windows
are adversely selected for TH longs. Per-class avoid rules in
backtest.py score one class at a time; this script asks the actionable
question — does flattening a buy-and-hold basket during the UNION of
all 4 TH scheduled-class windows [t-5, t0+5] improve its
risk-adjusted return, and does that beat doing the same to random
windows?

Per basket (autos, electronics, operations, petrochem_utilities, SET):

  REAL:   merged flat mask over scored event windows -> daily strategy
          ret (basket simple ret off-window, 0 on-window, one sell+buy
          per merged stretch) -> Sharpe/total/maxDD vs always-long
          basket buy-and-hold.
  PLACEBO: B draws; per class sample n_scored anchors WITH replacement
          from that class's era-matched, scorable-window-pre-filtered,
          exclusion-tiered anchor pool (identical design to
          backtest.py's placebo — tiers 20/10/0 recorded per
          basket x class). Same merge -> same metrics.

Tests (draw-level, honest for overlapping windows):
  p_sharpe = P(placebo draw delta-Sharpe >= real delta-Sharpe)
             — did event-calendar avoidance beat random-calendar?
  p_edge   = P(placebo draw mean avoid-edge >= real mean avoid-edge)
             — per-window analogue of backtest.py's p_beat.

Overlay proposal gate (card spec): delta_sharpe > 0.1 AND
n_merged_windows >= 30 AND p_sharpe < 0.10.

Run: .venv/bin/python research/avoid_overlay.py [--draws 200]
     [--seed 7] [--classes bot_mpc,...] [--baskets a,b]
Outputs (data/, gitignored): avoid_overlay_{baskets,draws}.csv +
avoid_overlay_summary.json
"""
import argparse
import json
import math
import os
import sys

import numpy as np
import pandas as pd
import yaml

ROOT = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(ROOT)
sys.path.insert(0, EXP)
sys.path.insert(0, ROOT)
import backtest as bt                       # noqa: E402
import event_calendar as ec                 # noqa: E402

OUT = os.path.join(EXP, "data")
CLASSES_YML = os.path.join(ROOT, "event_classes.yml")
TRADING_DAYS = 252
# window fixed by card spec: enter t-5, exit t0+5 (OPS-0077 'pre' geom)
ENTRY_OFF, EXIT_OFF = -5, 5
# cost fractions — same defaults as backtest.py CLI
COMMISSION_BPS, SPREAD_BPS, STT_BPS = 15.0, 15.0, 10.0
CB = (COMMISSION_BPS + SPREAD_BPS) / 1e4          # buy  = 0.30%
CS = (COMMISSION_BPS + SPREAD_BPS + STT_BPS) / 1e4  # sell = 0.40%
TH_CLASSES = ["bot_mpc", "set_index_review", "motor_show",
              "moc_trade_monthly"]
BASKETS = ["autos", "electronics", "operations",
           "petrochem_utilities", "SET"]


def perf(r):
    """Sharpe/total/ann/maxDD for a daily simple-return array."""
    r = np.asarray(r, dtype=float)
    n = len(r)
    eq = np.cumprod(1.0 + r)
    total = float(eq[-1] - 1.0)
    ann = float((1.0 + total) ** (TRADING_DAYS / n) - 1.0) \
        if total > -1 else np.nan
    peak = np.maximum.accumulate(eq)
    maxdd = float(np.max(1.0 - eq / peak))
    sd = float(np.std(r, ddof=1))
    sharpe = float(np.mean(r) / sd * math.sqrt(TRADING_DAYS)) \
        if sd > 0 else np.nan
    return {"total_ret": total, "ann_ret": ann, "maxdd": maxdd,
            "sharpe": sharpe}


def anchor_pool(panel, bench_n, t0is):
    """Era-matched, scorable-window pre-filtered anchor pool — the same
    construction as backtest.run_rule's placebo block. Returns
    (base_valid, excl_used) where excl_used is the tier (20/10/0) whose
    filtered pool first reaches >=50 anchors."""
    lo_i = max(0, -ENTRY_OFF)
    hi_i = bench_n - 1 - EXIT_OFF
    span = EXIT_OFF - ENTRY_OFF
    fwd_ok = (~panel.isna()).astype(np.int8)
    c = np.concatenate([[0], np.cumsum(fwd_ok.values)])
    era_lo = max(lo_i, (t0is[0] - 60) if t0is else lo_i)
    era_hi = min(hi_i, (t0is[-1] + 60) if t0is else hi_i)
    base_valid = []
    for i in range(era_lo, era_hi + 1):
        a, b = i + ENTRY_OFF + 1, i + EXIT_OFF + 1
        if c[b] - c[a] == span:
            base_valid.append(i)
    excl_used = None
    valid = []
    for excl in (20, 10, 0):
        if excl:
            cand = [i for i in base_valid
                    if all(abs(i - t) > excl for t in t0is)]
        else:
            cand = list(base_valid)
        if len(cand) >= 50 or excl == 0:
            excl_used = excl
            valid = cand
            break
    return valid, excl_used, len(base_valid)


def avoid_curve(intervals, simple_ret):
    """Vectorized always-long-minus-flat curve. Returns (r, flat)."""
    n = len(simple_ret)
    flat = np.zeros(n, dtype=bool)
    cost = np.zeros(n)
    for e, x in bt.merge_flat_intervals(intervals):
        flat[e + 1:x + 1] = True
        cost[e] += CS
        cost[x] += CB
    r = np.where(flat, 0.0, np.nan_to_num(simple_ret)) - cost
    return r, flat


def avoid_edge(w):
    """Per-window edge vs always-long for skipping a window with simple
    return w — identical formula to backtest.trade_pnl(direction=avoid).
    """
    return (1.0 - CS) - (1.0 + w) * (1.0 + CB)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--draws", type=int, default=200)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--classes", default=",".join(TH_CLASSES))
    ap.add_argument("--baskets", default=",".join(BASKETS))
    args = ap.parse_args()
    rng = np.random.default_rng(args.seed)

    cls_ids = args.classes.split(",")
    basket_names = args.baskets.split(",")

    spec = yaml.safe_load(open(CLASSES_YML))
    classes = {c["id"]: c for c in spec["classes"]}

    print("building TH panels ...", flush=True)
    bench, panels = bt.build_panels_th()
    bench_n = len(bench)
    bench_dates = bench["date"].values
    print(f"bench rows={bench_n} panels={sorted(panels)}", flush=True)

    basket_rows, draw_rows = [], []
    for bname in basket_names:
        if bname not in panels:
            print(f"!! no panel for {bname}", flush=True)
            continue
        panel = panels[bname].reset_index(drop=True)
        simple_ret = np.array(
            [float(np.expm1(v)) if isinstance(v, float)
             and not np.isnan(v) else np.nan for v in panel.values])

        # basket buy-and-hold benchmark (constant across draws)
        bh_r = np.nan_to_num(simple_ret)
        bh = perf(bh_r)

        # ---- collect real windows + per-class anchor pools ----------
        real_intervals, real_edges, pools = [], [], {}
        cls_meta = {}
        for cid in cls_ids:
            cls = classes.get(cid)
            if cls is None:
                continue
            evs = bt.class_events_th(cls, "th")
            t0is = sorted({t for t in
                           (ec.t0_index(bench_dates, e["date"])
                            for e in evs) if t is not None})
            n_scored = 0
            for ev in evs:
                if ev["kind"] != "scheduled":
                    continue
                t0i = ec.t0_index(bench_dates, ev["date"])
                if t0i is None:
                    continue
                e_idx, x_idx = t0i + ENTRY_OFF, t0i + EXIT_OFF
                g = bt.window_logret(panel, e_idx, x_idx)
                if g is None:
                    continue
                w = float(np.expm1(g))
                real_intervals.append((e_idx, x_idx))
                real_edges.append(avoid_edge(w))
                n_scored += 1
            valid, excl, n_base = anchor_pool(panel, bench_n, t0is)
            pools[cid] = valid
            cls_meta[cid] = {"n_events_scored": n_scored,
                             "n_anchor_pool": len(valid),
                             "pool_base": n_base,
                             "placebo_excl_td": excl,
                             "era": [str(pd.Timestamp(
                                 bench_dates[t0is[0] - 60]).date()),
                                 str(pd.Timestamp(
                                     bench_dates[min(
                                         bench_n - 1,
                                         t0is[-1] + 60)]).date())]
                                 if t0is else None}
            print(f"  {bname}/{cid}: scored={n_scored} "
                  f"pool={len(valid)} excl={excl} era={cls_meta[cid]['era']}",
                  flush=True)

        # ---- real overlay -------------------------------------------
        r_real, flat = avoid_curve(real_intervals, simple_ret)
        st = perf(r_real)
        merged = bt.merge_flat_intervals(real_intervals)
        real_edge_mean = float(np.mean(real_edges)) \
            if real_edges else np.nan
        row = {
            "basket": bname,
            "n_class_windows": len(real_intervals),
            "n_merged_windows": len(merged),
            "flat_day_share": float(flat.mean()),
            "sharpe_avoid": st["sharpe"], "total_avoid": st["total_ret"],
            "ann_avoid": st["ann_ret"], "maxdd_avoid": st["maxdd"],
            "sharpe_bh": bh["sharpe"], "total_bh": bh["total_ret"],
            "ann_bh": bh["ann_ret"], "maxdd_bh": bh["maxdd"],
            "delta_sharpe": st["sharpe"] - bh["sharpe"],
            "delta_total": st["total_ret"] - bh["total_ret"],
            "mean_avoid_edge": real_edge_mean,
            "classes": json.dumps(cls_meta)}
        basket_rows.append(row)
        print(f"  {bname}: windows={len(real_intervals)} "
              f"merged={len(merged)} flat%={flat.mean():.3f} "
              f"sharpe {bh['sharpe']:.3f}->{st['sharpe']:.3f} "
              f"(d={st['sharpe'] - bh['sharpe']:+.3f}) "
              f"edge={real_edge_mean:+.4f}", flush=True)

        # ---- placebo draws ------------------------------------------
        d_sharpe, d_edge = [], []
        for d in range(args.draws):
            iv, ed = [], []
            for cid in cls_ids:
                pool = pools.get(cid) or []
                n = cls_meta.get(cid, {}).get("n_events_scored", 0)
                if not pool or n == 0:
                    continue
                pick = rng.integers(0, len(pool), size=n)
                for pi in pick:
                    i = int(pool[pi])
                    e_idx, x_idx = i + ENTRY_OFF, i + EXIT_OFF
                    g = bt.window_logret(panel, e_idx, x_idx)
                    if g is None:
                        continue
                    iv.append((e_idx, x_idx))
                    ed.append(avoid_edge(float(np.expm1(g))))
            if not iv:
                continue
            rd, _ = avoid_curve(iv, simple_ret)
            sd = perf(rd)
            d_sharpe.append(sd["sharpe"] - bh["sharpe"])
            d_edge.append(float(np.mean(ed)))
            draw_rows.append({"basket": bname, "draw": d,
                              "delta_sharpe": sd["sharpe"] - bh["sharpe"],
                              "mean_edge": float(np.mean(ed)),
                              "n_windows": len(iv)})
        ds = np.asarray(d_sharpe)
        de = np.asarray(d_edge)
        p_sharpe = float((ds >= row["delta_sharpe"]).mean()) \
            if len(ds) else np.nan
        p_edge = float((de >= real_edge_mean).mean()) \
            if len(de) and not np.isnan(real_edge_mean) else np.nan
        row.update({"placebo_draws": len(ds),
                    "plac_delta_sharpe_mean": float(ds.mean())
                    if len(ds) else np.nan,
                    "plac_delta_sharpe_p90": float(np.quantile(ds, 0.9))
                    if len(ds) else np.nan,
                    "plac_edge_mean": float(de.mean())
                    if len(de) else np.nan,
                    "p_sharpe": p_sharpe, "p_edge": p_edge,
                    "propose_overlay": bool(
                        row["delta_sharpe"] > 0.1
                        and row["n_merged_windows"] >= 30
                        and p_sharpe < 0.10)})
        print(f"    placebo: dSharpe mean={row['plac_delta_sharpe_mean']:+.3f} "
              f"p={p_sharpe:.3f} | edge mean={row['plac_edge_mean']:+.4f} "
              f"p={p_edge:.3f} | propose={row['propose_overlay']}",
              flush=True)

    os.makedirs(OUT, exist_ok=True)
    bdf = pd.DataFrame(basket_rows)
    ddf = pd.DataFrame(draw_rows)
    bdf.to_csv(os.path.join(OUT, "avoid_overlay_baskets.csv"),
               index=False)
    ddf.to_csv(os.path.join(OUT, "avoid_overlay_draws.csv"),
               index=False)
    summ = {"generated": str(pd.Timestamp.now()), "seed": args.seed,
            "draws": args.draws, "entry_off": ENTRY_OFF,
            "exit_off": EXIT_OFF, "classes": cls_ids,
            "baskets": basket_names, "cost": {"buy_frac": CB,
            "sell_frac": CS},
            "gate": "delta_sharpe>0.1 & n_merged>=30 & p_sharpe<0.10",
            "baskets": basket_rows}
    json.dump(summ, open(os.path.join(
        OUT, "avoid_overlay_summary.json"), "w"), indent=1, default=str)
    print("\nwrote", OUT + "/avoid_overlay_*")


if __name__ == "__main__":
    main()
