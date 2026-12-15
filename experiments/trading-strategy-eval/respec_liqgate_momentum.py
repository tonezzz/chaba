#!/usr/bin/env python3
"""Re-spec pass for liquidity-gated momentum (card
liq-momentum-demote-or-respec, BEN-2373 follow-up).

Tony's answer on the card: run one re-spec pass — ungated mom6 +
alternative liquidity gates through the canonical basket-Oracle, then
bring the retire/keep decision back with numbers.

This script reuses the frozen Wave-1 basket engine (score_wave1.py) and
the canonical Oracle postprocessor (oracle_replay.py) without changing
either: it loads each universe panel once, then scores a small variant
matrix that varies ONLY the liquidity gate applied to mom6:

* mom6-ungated   — no liquidity filter (pure momentum factor)
* mom6-liq10m    — trailing median turnover >= 10M THB/day
* mom6-liq20m    — >= 20M THB/day
* mom6-liq50m    — >= 50M THB/day (canonical reproduction check)
* mom6-liq100m   — >= 100M THB/day
* mom6-liq200m   — >= 200M THB/day
* mom6-liqrel-q25 — turnover >= 25th percentile of that day's universe
                     (adaptive gate instead of an absolute floor)

Everything else is identical to the canonical strategy: month-end close
rebalance, top-10 equal weight, 0.15% x portfolio-turnover cost,
2016-01-04 start, two-year warmup, SET100 primary + SET50 sensitivity.

Outputs (docs/reports/trading-strategy-eval/respec-liqgate/):
* respec-scorecards.json    — per-variant equity metrics + Oracle capture
* respec-oracle-episodes.csv — per-position canonical Oracle episodes
* respec-position-episodes.csv — underlying economic episodes (provenance)
* respec-oracle-replay.md   — human summary table
"""
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import oracle_replay as oc  # noqa: E402
import score_wave1 as sw   # noqa: E402

REPO = HERE.parent.parent
DEFAULT_DATA = REPO / "experiments" / "gold-thb-usd-causality" / "data"
DEFAULT_OUT = REPO / "docs" / "reports" / "trading-strategy-eval" / "respec-liqgate"

FLOOR_50M = 50_000_000

# variant_id -> (kind, param)
VARIANTS = [
    ("mom6-ungated",    ("none", None)),
    ("mom6-liq10m",     ("floor", 10_000_000)),
    ("mom6-liq20m",     ("floor", 20_000_000)),
    ("mom6-liq50m",     ("floor", FLOOR_50M)),
    ("mom6-liq100m",    ("floor", 100_000_000)),
    ("mom6-liq200m",    ("floor", 200_000_000)),
    ("mom6-liqrel-q25", ("rel_pct", 0.25)),
]

UNIVERSES = [
    # (stocks_sub, benchmark_csv, role)
    ("set100_stocks", "set100.csv", "primary"),
    ("set50_stocks",  "set50.csv",  "sensitivity"),
]


def variant_score(kind, param, mom6, L):
    """mom6 masked by the variant's liquidity gate; NaN = not pickable."""
    if kind == "none":
        return mom6
    if kind == "floor":
        return mom6.where(L.ge(param))
    if kind == "rel_pct":
        thr = L.quantile(param, axis=1)
        return mom6.where(L.ge(thr, axis=0))
    raise ValueError(kind)


def evaluate_variant(P, raw_close, L, bench, mom6, kind, param,
                     start, end, strategy_id, stocks_sub):
    """Mirror score_wave1.evaluate_basket for a custom score, reusing its
    engine primitives so semantics stay identical."""
    score = variant_score(kind, param, mom6, L)
    led, final_eq, picks = sw.run_monthly_score(P, bench, score, start, end)
    metrics = sw.equity_metrics(led, final_eq, picks)
    metrics["n_names"] = int(P.shape[1])
    metrics["cost_model"] = "0.15% x portfolio turnover at rebalance"
    metrics["rebalance"] = "month-end close; new weights earn next day"

    l_at_pick = []
    for ds, names in picks.items():
        d = pd.Timestamp(ds)
        if names and d in L.index:
            vals = L.loc[d, names].dropna()
            if len(vals):
                l_at_pick.append(float(vals.median()))
    if l_at_pick:
        metrics["pick_median_turnover_m_thb"] = {
            "median": sw.r2(np.median(l_at_pick) / 1e6, 1),
            "p10": sw.r2(np.percentile(l_at_pick, 10) / 1e6, 1),
        }

    lots, paths, n_skipped = sw.build_position_lots(
        P, raw_close, picks, strategy_id, stocks_sub, end)
    episodes = sw.build_position_episodes(lots, paths)
    metrics["position_lots"] = int(len(lots))
    metrics["position_episodes"] = int(len(episodes))
    metrics["position_path_rows"] = int(len(paths))
    metrics["position_lots_skipped_unmarkable_entry"] = int(n_skipped)
    return metrics, episodes, paths


def oracle_for(episodes, paths):
    """Canonical basket-Oracle episodes + aggregate for one variant/universe."""
    eps = oc.basket_position_episodes(episodes, paths)
    return eps, oc.aggregate(eps)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(DEFAULT_DATA))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--start", default="2016-01-04")
    ap.add_argument("--end", default=None)
    a = ap.parse_args()
    outdir = Path(a.out)
    outdir.mkdir(parents=True, exist_ok=True)

    # Precompute oracle aggregates per variant: primary set100 headline,
    # set50 nested as sensitivity (same convention as oracle_replay.main).
    oracle_by_variant = {vid: {} for vid, _ in VARIANTS}
    all_oracle_eps = []
    all_position_eps = []
    scorecards = {}

    for stocks_sub, bench_csv, role in UNIVERSES:
        # Registry-equivalent basket def for universe metadata only.
        defn = {"id": "liquidity-gated-momentum",
                "universe": {"benchmarks": {stocks_sub: bench_csv}}}
        P, L, bench, raw_close, _dir = sw.load_stock_panel(
            a.data, stocks_sub, bench_csv)
        warm_start = pd.Timestamp(a.start) - pd.DateOffset(years=2)
        P = P[P.index >= warm_start]
        L = L[L.index >= warm_start]
        bench = bench[bench.index >= warm_start]
        raw_close = raw_close[raw_close.index >= warm_start]
        mom6 = P.pct_change(sw.MOM_N)
        end = a.end or str(P.index[-1].date())

        for vid, (kind, param) in VARIANTS:
            metrics, episodes, paths = evaluate_variant(
                P, raw_close, L, bench, mom6, kind, param,
                a.start, end, vid, stocks_sub)
            oeps, oagg = oracle_for(episodes, paths)
            for e in oeps:
                e["variant_id"] = vid
                e["lane"] = role
            all_oracle_eps.extend(oeps)
            all_position_eps.append(episodes.assign(variant_id=vid))
            scorecards.setdefault(vid, {})[stocks_sub] = {
                "role": role, "metrics": metrics, "oracle": oagg}
            if role == "primary":
                oracle_by_variant[vid]["set100_stocks"] = oagg
            else:
                oracle_by_variant[vid].setdefault("sensitivities", {})[
                    stocks_sub] = oagg
            print(f"{vid:18s} {stocks_sub:14s} ret={metrics['total_ret_pct']:>8}% "
                  f"bench={metrics['benchmark']['total_ret_pct']:>8}% "
                  f"episodes={metrics['position_episodes']:>4} "
                  f"cap_med={((oagg.get('hindsight_capture_pct') or {}).get('median'))}",
                  flush=True)

    # ---- write outputs ----
    epdf = pd.DataFrame(all_oracle_eps)
    if not epdf.empty:
        epdf.to_csv(outdir / "respec-oracle-episodes.csv", index=False)
    posdf = (pd.concat(all_position_eps, ignore_index=True)
             if all_position_eps else pd.DataFrame())
    if not posdf.empty:
        posdf.to_csv(outdir / "respec-position-episodes.csv", index=False)

    payload = {
        "schema_version": "trading-strategy-respec/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "card": "liq-momentum-demote-or-respec",
        "decision_request": "liquidity-gated-momentum-captured-20-66-5e535d",
        "answer": "respec-then-decide",
        "method": ("canonical basket engine (score_wave1.run_monthly_score, "
                   "month-end close, top-10 EW, 0.15% x turnover) + canonical "
                   "position-episode Oracle (oracle_replay); only the "
                   "liquidity gate varies; mom6 = 126d close-to-close"),
        "universe_caveat": ("current SET constituents only — survivorship "
                            "bias; capture ratios are relative to the same "
                            "positions' hindsight oracle so the gate "
                            "comparison stays valid, absolute returns do not"),
        "variants": {vid: {"gate": kind, "param": param}
                     for vid, (kind, param) in VARIANTS},
        "results": scorecards,
        "oracle_headline": {
            vid: {
                "episodes": (oracle_by_variant[vid].get("set100_stocks") or {})
                            .get("episodes"),
                "actual_median_pct": ((oracle_by_variant[vid]
                                       .get("set100_stocks") or {})
                                      .get("actual_return_pct") or {})
                                     .get("median"),
                "oracle_median_pct": ((oracle_by_variant[vid]
                                       .get("set100_stocks") or {})
                                      .get("hindsight_oracle_return_pct") or {})
                                     .get("median"),
                "capture_median_pct": ((oracle_by_variant[vid]
                                        .get("set100_stocks") or {})
                                       .get("hindsight_capture_pct") or {})
                                      .get("median"),
                "capture_mean_pct": ((oracle_by_variant[vid]
                                      .get("set100_stocks") or {})
                                     .get("hindsight_capture_pct") or {})
                                     .get("mean"),
                "set50_sensitivity": (oracle_by_variant[vid]
                                      .get("sensitivities") or {})
                                     .get("set50_stocks", {})
                                     .get("hindsight_capture_pct", {})
                                     .get("median"),
            } for vid, _ in VARIANTS},
    }
    (outdir / "respec-scorecards.json").write_text(
        json.dumps(payload, indent=2) + "\n")

    rows = ["| variant | gate | episodes | actual med % | oracle med % | "
            "capture med % | capture mean % | set50 cap med % |",
            "|---|---|---|---|---|---|---|---|"]
    for vid, (kind, param) in VARIANTS:
        h = payload["oracle_headline"][vid]
        gate = "none" if kind == "none" else (
            f">= {param/1e6:.0f}M" if kind == "floor" else ">= q25 cross-sec")
        rows.append("| {} | {} | {} | {} | {} | {} | {} | {} |".format(
            vid, gate, h["episodes"], h["actual_median_pct"],
            h["oracle_median_pct"], h["capture_median_pct"],
            h["capture_mean_pct"], h["set50_sensitivity"]))
    md = [
        "# Liquidity-gate re-spec — mom6 variants under canonical basket-Oracle",
        "",
        f"Generated: `{payload['generated_at']}` — card `liq-momentum-demote-or-respec`",
        "",
        "Only the liquidity gate varies; engine, costs, universe and window are",
        "identical to the canonical Wave-1 basket lane. `mom6-liq50m` reproduces",
        "the registered `liquidity-gated-momentum` definition (capture -20.66%",
        "on 363 episodes is the merge-time canonical figure; small drift is",
        "possible if source data moved since e630f9ee48f).",
        "",
        "\n".join(rows),
        "",
        "Caveat: current-constituent universe (survivorship bias) — compare",
        "variants against each other, not absolute levels.",
        "",
    ]
    (outdir / "respec-oracle-replay.md").write_text("\n".join(md))
    print(json.dumps({"outdir": str(outdir),
                      "headline": payload["oracle_headline"]}, indent=2))


if __name__ == "__main__":
    main()
