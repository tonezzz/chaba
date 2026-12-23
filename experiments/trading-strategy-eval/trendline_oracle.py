#!/usr/bin/env python3
"""Oracle replay postprocessor for the trendline God family basket cells
(phase-1, card trading-trendline-god-family-phase1-score).

The freeze record (docs/reports/trading-strategy-eval/
trendline-god-family-phase0-2026-12-19.md §2) requires an Oracle replay
for the basket expression and a documented N/A for index legs.

trendline_eval.py ledgers do not emit the score_wave1.py
basket-position lots/episodes/paths artifacts, so the canonical
position-episode Oracle path does not apply. This postprocessor uses
the same episode machinery as oracle_replay.mai_episodes — canonical
BUY->SELL round-trips replayed on the ledger's signal series ``px``
(the funnel basket total-return index B for basket-ew cells), with the
actual return taken NET from the ledger equity ratio (which already
charges signal flips AND monthly cohort-rebalance turnover).

Oracle entries/exits are charged the same flat 0.15%/side model as the
MAI lane; the path-dependent monthly cohort-turnover cost is NOT
charged to oracle episodes (documented caveat — it flatters oracle
capture slightly on basket cells).

Index legs are N/A per the freeze (single-instrument mark-only
expressions; no basket positions to replay).

Usage:
  python trendline_oracle.py --phase1-dir docs/reports/trading-strategy-eval/trendline-phase1
"""
import argparse
import json
from pathlib import Path

import pandas as pd

import oracle_replay as ore

ROOT = Path(__file__).resolve().parent
COST_SIDE = ore.COST_BASKET_SIDE  # 0.0015


def cell_episodes(ledger_path):
    """BUY->SELL round-trip oracle episodes for one basket-cell ledger."""
    sid = ledger_path.stem.replace("ledger_", "")
    df = ore.load_ledger(ledger_path)
    eps = []
    open_i = None
    for i, row in df.iterrows():
        action = str(row.get("action") or "")
        if action == "BUY":
            open_i = int(i)
        elif action == "SELL" and open_i is not None:
            ep = ore.window_episode(
                df, open_i, int(i), "px",
                f"{sid}-r{len(eps) + 1:03d}",
                "canonical-roundtrip-oracle", sid,
                str(row.get("holdings") or "")[:240])
            if ep:
                eq_before = float(df.loc[open_i - 1, "eq"]) \
                    if open_i > 0 else 1.0
                eq_exit = float(df.loc[int(i), "eq"])
                net_actual = (eq_exit / eq_before - 1) * 100
                ep["actual_gross_return_pct"] = ep["actual_return_pct"]
                ep["actual_return_pct"] = ore.r2(net_actual, 4)
                for prefix in ("hindsight", "constrained"):
                    gross = ep.get(f"{prefix}_return_pct")
                    if gross is None:
                        continue
                    ep[f"{prefix}_gross_return_pct"] = gross
                    net_oracle = ((1 + gross / 100) *
                                  (1 - COST_SIDE) ** 2 - 1) * 100
                    if net_oracle <= 0:
                        ep[f"{prefix}_return_pct"] = None
                        ep[f"{prefix}_capture_pct"] = None
                        ep[f"{prefix}_regret_pp"] = None
                        ep[f"{prefix}_entry_date"] = None
                        ep[f"{prefix}_exit_date"] = None
                        continue
                    ret_pct = ore.r2(net_oracle, 4)
                    ep[f"{prefix}_return_pct"] = ret_pct
                    ep[f"{prefix}_capture_pct"] = ore.r2(
                        net_actual / ret_pct * 100, 2)
                    ep[f"{prefix}_regret_pp"] = ore.r2(
                        ret_pct - net_actual, 4)
                eps.append(ep)
            open_i = None
    return eps


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--phase1-dir", required=True,
                    help="dir containing ledger_trend-*_basket-ew_*.csv")
    ap.add_argument("--outdir", default=None,
                    help="output dir (default = phase1-dir)")
    args = ap.parse_args()
    p1 = Path(args.phase1_dir)
    outdir = Path(args.outdir) if args.outdir else p1
    outdir.mkdir(parents=True, exist_ok=True)

    all_eps, summaries = [], {}
    for led in sorted(p1.glob("ledger_trend-*_basket-ew_*.csv")):
        sid = led.stem.replace("ledger_", "")
        eps = cell_episodes(led)
        all_eps.extend(eps)
        summaries[sid] = ore.aggregate(eps)

    epdf = pd.DataFrame(all_eps)
    epdf.to_csv(outdir / "trendline-oracle-episodes.csv", index=False)
    payload = {
        "schema_version": "trading-strategy-oracle-replay/v1",
        "generated_at": pd.Timestamp.now(tz="UTC").isoformat(
            timespec="seconds"),
        "card": "trading-trendline-god-family-phase1-score",
        "family": "trendline-god-family",
        "method": {
            "episodes": "canonical BUY->SELL round-trips per basket cell "
                        "ledger; oracle machinery shared with "
                        "oracle_replay.mai_episodes (window_episode/"
                        "best_trade) replayed on the ledger px series = "
                        "funnel basket TR index B",
            "actual": "net equity ratio across the episode (charges "
                      "signal flips AND monthly cohort-turnover costs)",
            "oracle_cost": "flat 0.15%/side on oracle entries/exits; "
                           "monthly cohort-turnover NOT charged to oracle "
                           "episodes (caveat: flatters oracle capture "
                           "slightly on basket cells)",
            "index_legs": "N/A per phase-0 freeze — single-instrument "
                          "mark-only expressions, no basket positions",
        },
        "summaries": summaries,
    }
    (outdir / "trendline-oracle-replay.json").write_text(
        json.dumps(payload, indent=2) + "\n")

    rows = [{
        "cell": sid,
        "episodes": s.get("episodes"),
        "actual_med_%": (s.get("actual_return_pct") or {}).get("median"),
        "oracle_med_%": (s.get("hindsight_oracle_return_pct") or {})
        .get("median"),
        "capture_med_%": (s.get("hindsight_capture_pct") or {})
        .get("median"),
        "regret_med_pp": (s.get("hindsight_regret_pp") or {})
        .get("median"),
        "constr_capture_med_%":
            (s.get("constrained_capture_pct") or {}).get("median"),
    } for sid, s in summaries.items()]
    md = ["# Trendline family Oracle replay — basket cells (phase 1)\n",
          f"Generated: `{payload['generated_at']}`\n",
          "Canonical BUY→SELL round-trips on the funnel basket TR index "
          "B per basket-ew cell; actual returns net of all ledger costs "
          "(signal flips + monthly cohort turnover); oracle charged "
          "flat 0.15%/side only. Index legs N/A per freeze.\n",
          ore.md_table(rows),
          "\nFull detail: `trendline-oracle-replay.json` + "
          "`trendline-oracle-episodes.csv`.\n"]
    (outdir / "trendline-oracle-replay.md").write_text("\n".join(md))
    print(json.dumps({"ok": True, "episodes": len(all_eps),
                      "cells": {k: v.get("episodes")
                                for k, v in summaries.items()},
                      "outdir": str(outdir)}, indent=2))


if __name__ == "__main__":
    main()
