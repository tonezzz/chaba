#!/usr/bin/env python3
"""Artifact-scrubbed rescore for god-pit-liquidity-premium.

The raw set_pit_stocks panel contains unadjusted corporate actions:
overnight ~10x jumps (e.g. U 0.04->3.12 on 2018-11-05, INOX 0.47->4.48
on 2026-05-13, TRC 0.15->1.49 on 2024-11-07) that are impossible under
SET daily price bands (~±30%) and fabricate returns when the name is
held through the event. This script re-runs the same variants with any
single-day stock move |ret| > SCRUB_BAND zeroed (treated as a
non-trading gap: the post-event price level is kept, the fake move is
not earned). Both the strategy legs and the EW/median universe benches
are scrubbed identically.

Run on tony-dell:
  python3 scrub_god_pit_liq.py \
      --data ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
      --out <report-dir>
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import score_wave1 as sw           # noqa: E402
import score_god_pit_liq as gpl    # noqa: E402

SCRUB_BAND = 0.35   # SET daily band ~30%; beyond = corporate-action artifact


def scrub_returns(P):
    """Daily return matrix with impossible moves zeroed."""
    R = P / P.shift(1) - 1.0
    R = R.mask(R.abs() > SCRUB_BAND, 0.0).fillna(0.0)
    return R


def run_monthly_ret(P, R, bench, score, start, end=None, frac=None,
                    topn=None, cost=gpl.COST, eligible=None):
    """score_god_pit_liq.run_monthly_dyn but returns come from matrix R
    (already scrubbed) instead of raw price ratios."""
    assert (frac is None) != (topn is None)
    start_ts = pd.Timestamp(start)
    end_ts = pd.Timestamp(end) if end else None
    rebal = set(P.loc[P.index >= start_ts].resample("ME").last().index)
    eq = 1.0
    cur_w = pd.Series(0.0, index=P.columns)
    bidx = bench.index[bench.index >= start_ts]
    bench_b0 = float(bench.loc[bidx[0]])
    rows, picks = [], {}
    dates = list(P.index)
    for i, d in enumerate(dates):
        if end_ts is not None and d > end_ts:
            break
        if i > 0 and d >= start_ts:
            ret = R.loc[d].reindex(P.columns).fillna(0.0)
            eq *= 1 + float((cur_w * ret).sum())
            rows.append({
                "date": str(d.date()), "eq": round(eq, 6),
                "bench_eq": round(float(bench.loc[d] / bench_b0), 6),
                "n_hold": int((cur_w > 0).sum()),
                "holdings": ",".join(cur_w[cur_w > 0].index)[:240],
            })
        if d in rebal:
            sc_ = score.loc[d].dropna()
            if eligible is not None:
                sc_ = sc_[sc_.index.isin(eligible(d))]
            n = (max(1, int(np.ceil(frac * len(sc_)))) if frac is not None
                 else topn)
            pick = sc_.nlargest(min(n, len(sc_))).index
            picks[str(d.date())] = list(pick)
            new_w = pd.Series(0.0, index=P.columns)
            if len(pick):
                new_w[pick] = 1.0 / len(pick)
            turnover = float((new_w - cur_w).abs().sum())
            eq *= 1 - cost * turnover
            cur_w = new_w
            if rows:
                rows[-1]["turnover_bps"] = round(turnover * 1e4, 1)
                rows[-1]["eq"] = round(eq, 6)
    for row in rows:
        row.setdefault("turnover_bps", 0.0)
    return pd.DataFrame(rows), eq, picks


def ew_bench_ret(R, eligible):
    """EW-mean / cross-sectional-median daily return bench from scrubbed R."""
    out = {}
    for kind in ("mean", "median"):
        eq = 1.0
        vals = []
        for d in R.index:
            r = R.loc[d]
            r = r[r.index.isin(eligible(d))]
            v = float(getattr(r, kind)()) if len(r) else 0.0
            eq *= 1 + v
            vals.append(eq)
        out[kind] = pd.Series(vals, index=R.index)
    return out["mean"], out["median"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--start", default=gpl.START)
    ap.add_argument("--end", default=None)
    ap.add_argument("--live-days", type=int, default=gpl.LIVE_DAYS)
    args = ap.parse_args()

    data_dir = Path(args.data)
    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)

    P, L, _b, raw_close, _dir = sw.load_stock_panel(
        data_dir, gpl.STOCKS_SUB, gpl.BENCH_CAL)
    first_raw, last_raw = gpl.raw_span(raw_close)
    gate = gpl.make_gate(first_raw, last_raw, live_days=args.live_days)

    R_raw = P / P.shift(1) - 1.0
    R = R_raw.mask(R_raw.abs() > SCRUB_BAND, 0.0).fillna(0.0)
    n_art = int((R_raw.abs() > SCRUB_BAND).sum().sum())
    print(f"panel {P.shape[1]}x{len(P.index)}; scrubbed cell-days={n_art}",
          file=sys.stderr)

    bench_ew, bench_med = ew_bench_ret(R, gate)

    warm_start = pd.Timestamp(args.start) - pd.DateOffset(years=2)
    Pw = P[P.index >= warm_start]
    Lw = L[L.index >= warm_start]
    Rw = R[R.index >= warm_start]

    variants = [("decile", dict(frac=0.10)), ("quintile", dict(frac=0.20)),
                ("bottom10", dict(topn=10))]
    for fl in gpl.FLOORS[1:]:
        variants.append((f"decile_floor{int(fl/1e6)}m",
                         dict(frac=0.10, floor=float(fl))))

    results = {}
    end = args.end or str(P.index[-1].date())
    for vname, kw in variants:
        floor = kw.pop("floor", 0.0)
        score = -Lw
        if floor > 0:
            score = score.where(Lw >= floor)
        frac = kw.get("frac"); topn = kw.get("topn")
        led, final_eq, picks = run_monthly_ret(
            Pw, Rw, bench_ew, score, args.start, end,
            frac=frac, topn=topn, eligible=gate)
        metrics = sw.equity_metrics(led, final_eq, picks)
        metrics.update({
            "scrub_band": SCRUB_BAND,
            "scrubbed_impossible_move_cell_days": n_art,
            "liquidity_floor_thb_per_day": floor or None,
            "selection": (f"bottom-{int(frac*100)}%" if frac is not None
                          else f"bottom-{topn}"),
            "bench_median": gpl.bench_stats(bench_med, led),
            "subperiods": gpl.subperiod_table(led),
        })
        led.to_csv(outdir / f"ledger_scrub_{vname}.csv", index=False)
        results[vname] = metrics
        print(f"[scrub {vname}] ret={metrics['total_ret_pct']}% "
              f"bench={metrics['benchmark']['total_ret_pct']}% "
              f"sharpe={metrics['sharpe']}", file=sys.stderr)

    scorecard = {
        "schema_version": "god-pit-liquidity-premium-scrub/v1",
        "generated_at": pd.Timestamp.now(tz="UTC").isoformat(
            timespec="seconds"),
        "strategy": "god-pit-liquidity-premium",
        "card": "god-pit-native-liquidity-premium",
        "window": [args.start, end],
        "scrub": {
            "band_abs_daily_ret": SCRUB_BAND,
            "rule": "single-day |stock return| > band zeroed "
                    "(non-trading gap); applied to strategy legs AND "
                    "EW/median benches identically",
            "motivation": "unadjusted corporate actions in "
                          "set_pit_stocks (par changes) fabricate "
                          "~10x overnight moves; e.g. U 2018-11-05, "
                          "INOX 2026-05-13, TRC 2024-11-07",
            "scrubbed_cell_days": n_art,
        },
        "variants": results,
    }
    (outdir / "scrub-scorecard.json").write_text(
        json.dumps(scorecard, indent=2) + "\n")
    print(json.dumps({k: {"ret": v["total_ret_pct"],
                          "bench": v["benchmark"]["total_ret_pct"],
                          "sharpe": v["sharpe"]}
                      for k, v in results.items()}, indent=2))


if __name__ == "__main__":
    main()
