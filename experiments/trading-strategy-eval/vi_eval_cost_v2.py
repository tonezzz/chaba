#!/usr/bin/env python3
"""vi_eval_cost_v2.py — re-score vi-evaluate.py portfolio sims with
per-name trading costs (card trading-cost-model-v2-pername, OPS-2585).

vi-evaluate.py's book sim is quarterly-rebalanced top-quintile EW over
the TH-80 universe with a FLAT cost drag: mean_turnover x cost_rate
subtracted from every period. This script reruns the identical
selection/return path for chosen strategies (default: the dividend-owner
skill — the edge-exhaust survivor) but charges each traded name its
cost_model_v2 per-side bps at the score date:

  period cost_frac = (1/n_top) * sum_{s in symdiff(prev,new)} rate_s(sd)

(names staying keep weight 1/n — the eval's coarse no-drift convention;
names leaving sell 1/n, entering buy 1/n). Falls back to the panel's
per-date median, then --fallback-bps, for names missing from the panel
(e.g. CPAXT/DIF which are not SET PIT names).

Legs: flat (published drag @ BASE_COST and @0.30%), v2-x1, v2-x2.

Usage:
  python3 experiments/trading-strategy-eval/vi_eval_cost_v2.py \
      --strategies skill-dividend-owner --out docs/reports/edge-exhaust
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ve = _load("vi_evaluate", SCRIPTS / "vi-evaluate.py")


def members_per_date(signals, rows, fwd, bench, score_dates,
                     horizons=(3,)):
    """Replicates evaluate()'s portfolio-sim member selection for mo=3.
    Returns {sd: (members, n_top, pret, bm)}."""
    mo = 3
    by_date: dict[str, list[str]] = {}
    for (sym, sd) in signals:
        by_date.setdefault(sd, []).append(sym)
    out = {}
    for sd in score_dates:
        syms = [s for s in by_date.get(sd, [])
                if (s, sd) in fwd and mo in fwd[(s, sd)]]
        if len(syms) < ve.MIN_PER_DATE:
            continue
        order = sorted(syms, key=lambda s: -signals[(s, sd)])
        n_top = max(ve.TOP_N_MIN, len(order) // 5)
        members = order[:n_top]
        pret = sum(fwd[(s, sd)][mo] for s in members) / len(members)
        bm = bench.get((sd, mo))
        if bm is None:
            continue
        out[sd] = (members, n_top, pret, bm)
    return out


def compound(rs):
    x = 1.0
    for r in rs:
        x *= 1.0 + r
    return x


def sim_legs(per, cost_panel, fallback_bps):
    """per = {sd: (members, n_top, pret, bm)} insertion-ordered.
    Returns leg -> {periods, cagr, excess, mean_cost_frac}."""
    cp_med = cost_panel.median(axis=1)
    cp_cols = set(cost_panel.columns)

    def rate(sym_bk, sd):
        sym = sym_bk[:-3] if sym_bk.endswith(".BK") else sym_bk
        d = pd.Timestamp(sd)
        if sym in cp_cols:
            # nearest panel date <= sd (score dates are quarter-ends,
            # usually trading days themselves)
            idx = cost_panel.index
            i = idx.searchsorted(d, side="right") - 1
            if i >= 0:
                v = cost_panel[sym].iloc[i]
                if pd.notna(v):
                    return float(v) / 1e4
        m = cp_med.get(d)
        if m is not None and pd.notna(m):
            return float(m) / 1e4
        return fallback_bps / 1e4

    sds = list(per)
    prev = set()
    rows = []
    for sd in sds:
        members, n_top, pret, bm = per[sd]
        cur = set(members)
        if prev:
            changed = cur ^ prev
            to_frac = len(changed) / n_top     # eval's turnover def
        else:
            changed, to_frac = set(), 0.0
        # per-name cost: each changed name trades 1/n_top per side
        c_v2 = sum(rate(s, sd) for s in changed) / n_top
        rows.append({"sd": sd, "pret": pret, "bm": bm,
                     "to_frac": to_frac, "cost_v2": c_v2,
                     "changed": sorted(changed)})
        prev = cur
    if len(rows) < ve.MIN_SIM_DATES:
        return {}
    years = (pd.Timestamp(sds[-1]) - pd.Timestamp(sds[0])).days \
        / 365.25 + 0.25
    bench_cagr = compound([r["bm"] for r in rows]) ** (1 / years) - 1
    legs = {}
    for name, cost_of in (
            ("flat-0.15", lambda r: r["to_frac"] * ve.BASE_COST),
            ("flat-0.30", lambda r: r["to_frac"] * 0.0030),
            ("v2-x1", lambda r: r["cost_v2"]),
            ("v2-x2", lambda r: 2 * r["cost_v2"])):
        net = [r["pret"] - cost_of(r) for r in rows]
        tot = compound(net)
        cagr = tot ** (1 / years) - 1
        legs[name] = {
            "cagr": cagr, "excess": cagr - bench_cagr,
            "total_gross": compound([r["pret"] for r in rows]) - 1,
            "total_net": tot - 1,
            "bench_total": compound([r["bm"] for r in rows]) - 1,
            "mean_period_cost_frac": statistics.mean(
                cost_of(r) for r in rows),
            "mean_turnover": statistics.mean(
                r["to_frac"] for r in rows[1:]) if len(rows) > 1 else 0,
        }
    return {"legs": legs, "rows": rows, "years": years,
            "bench_cagr": bench_cagr}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--strategies", default="skill-dividend-owner",
                    help="comma list of vi-evaluate strategy ids "
                         "(builtins or skill-<id>)")
    ap.add_argument("--thai", type=int, default=80)
    ap.add_argument("--cost-panel",
                    default=str(ROOT / "data" / "cost-model-v2"
                                / "cost_panel.pkl"))
    ap.add_argument("--fallback-bps", type=float, default=15.0)
    ap.add_argument("--out", default="docs/reports/edge-exhaust")
    a = ap.parse_args()

    cost_panel = pd.read_pickle(a.cost_panel)

    (universe, per_sym, rows, fwd, bench,
     score_dates) = ve.prepare_data(a.thai, 0, False, 6)
    print(f"data ready: {len(per_sym)} syms x {len(score_dates)} dates",
          flush=True)

    strat_map, unknown = ve.resolve_strategies(a.strategies)
    if unknown:
        print(f"unknown strategies: {unknown}", file=sys.stderr)
        return 2

    results = {"generated_at": datetime.now(timezone.utc).isoformat(),
               "cost_panel": a.cost_panel,
               "fallback_bps": a.fallback_bps,
               "model": "period cost = sum_{changed names} "
                        "rate_sym(sd)/n_top; rate in bps/side",
               "strategies": {}}
    for sid, spec in strat_map.items():
        signals = ve.compute_signals(rows, sid, spec)
        per = members_per_date(signals, rows, fwd, bench, score_dates)
        r = sim_legs(per, cost_panel, a.fallback_bps)
        if not r:
            results["strategies"][sid] = {"error": "INSUFFICIENT-DATA"}
            continue
        # which names drive cost (v2-x1 attribution)
        attr = {}
        for row in r["rows"]:
            for s in row["changed"]:
                attr[s] = attr.get(s, 0.0) + 1
        entry = {"n_periods": len(r["rows"]), "years": r["years"],
                 "bench_cagr": r["bench_cagr"],
                 "legs": r["legs"],
                 "names_changed_count": dict(
                     sorted(attr.items(), key=lambda kv: -kv[1])[:20])}
        results["strategies"][sid] = entry
        for lname, lv in r["legs"].items():
            print(f"  {sid} {lname}: cagr={lv['cagr']*100:+.1f}% "
                  f"excess={lv['excess']*100:+.1f}% "
                  f"cost/period={lv['mean_period_cost_frac']*1e4:.1f}bps",
                  flush=True)

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    stamp = f"{datetime.now():%Y-%m-%d}"
    (out / f"vi-eval-costv2-{stamp}.json").write_text(
        json.dumps(results, indent=1, default=str))
    print(f"wrote {out}/vi-eval-costv2-{stamp}.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
