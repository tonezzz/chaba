#!/usr/bin/env python3
"""TR/breaks sensitivity driver — card trading-corporate-action-total-return.

Runs score_wave1.evaluate_basket for the two basket strategies across
their universes under 4 panel configurations:

  raw            price panel = raw close, no break mask   (baseline)
  raw_breaks     raw close + detector series-break mask
  tr             tr_close panel, no break mask
  tr_breaks      tr_close + detector series-break mask

Writes one JSON with per-run equity metrics. Run on tony-dell:

  ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/.venv/bin/python \
    tr_sensitivity.py --data <gold-lab data dir> \
      --events corporate-actions-v1.jsonl \
      --breaks series-breaks.json --out tr-sensitivity.json
"""
import argparse
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import score_wave1 as sw  # noqa: E402

STRATEGIES = ("neglect-liquidity", "liquidity-gated-momentum")
COMBOS = [
    ("raw", "raw", None),
    ("raw_breaks", "raw", True),
    ("tr", "total-return", None),
    ("tr_breaks", "total-return", True),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--breaks", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--start", default="2016-01-04")
    args = ap.parse_args()

    registry = sw.load_registry()
    results = {}
    for sid in STRATEGIES:
        defn = sw.strategy_def(registry, sid)
        univs = [defn["universe"]["primary"]] + \
            defn["universe"].get("sensitivity", [])
        for univ in univs:
            for label, pm, use_breaks in COMBOS:
                sb = sw.load_series_breaks(args.breaks, univ) \
                    if use_breaks else None
                key = f"{sid}|{univ}|{label}"
                print(f"[run] {key}", file=sys.stderr, flush=True)
                try:
                    metrics, _lots, _paths, _eps = sw.evaluate_basket(
                        args.data, defn, univ, start=args.start,
                        price_mode=pm, series_breaks=sb)
                    bench = metrics.get("benchmark") or {}
                    results[key] = {
                        "window": metrics.get("window"),
                        "years": metrics.get("years"),
                        "total_ret_pct": metrics.get("total_ret_pct"),
                        "cagr_pct": metrics.get("cagr_pct"),
                        "sharpe": metrics.get("sharpe"),
                        "maxdd_pct": metrics.get("maxdd_pct"),
                        "exposure_pct": metrics.get("exposure_pct"),
                        "excess_total_vs_benchmark_pct":
                            metrics.get("excess_total_vs_benchmark_pct"),
                        "n_rebalances": metrics.get("n_rebalances"),
                        "avg_rebal_turnover_pct":
                            metrics.get("avg_rebal_turnover_pct"),
                        "bench_total_ret_pct":
                            bench.get("total_ret_pct"),
                        "bench_cagr_pct": bench.get("cagr_pct"),
                        "bench_sharpe": bench.get("sharpe"),
                        "bench_maxdd_pct": bench.get("maxdd_pct"),
                        "price_mode": metrics.get("price_mode", "raw"),
                        "price_panel_dir":
                            metrics.get("price_panel_dir", univ),
                    }
                except Exception as e:
                    results[key] = {"error":
                                    f"{type(e).__name__}: {e}"}
                    print(f"[run] {key} FAILED {e}",
                          file=sys.stderr, flush=True)
    Path(args.out).write_text(json.dumps(
        {"generated_by": "tr_sensitivity.py",
         "note": "raw vs raw+series-breaks-mask vs total-return vs "
                 "TR+breaks-mask; benchmark leg stays price-return",
         "results": results}, indent=2, default=str) + "\n")
    print(json.dumps(results, indent=2, default=str))


if __name__ == "__main__":
    main()
