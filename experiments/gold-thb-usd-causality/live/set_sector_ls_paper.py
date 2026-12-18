#!/usr/bin/env python3
"""SET sector-LS paper ledger — gated dollar-neutral variant, v2 rules.

Card: sector-ls-v2-cover-on-demotion-rule-real-0fca7f (OPS-2621).
Sibling of set_sector_paper.py (long-only sector-mom12 ledger). Mark-
only monthly ledger for the LS structure that tested better in-sample
(gated fine-sector mom12 dollar-neutral: Sharpe 0.75 vs LO 0.55,
set-sector-ls-2026-12-15.md) — now with the execution-realistic
upgrades from research/set_sector_ls_v2.py:

  - stock-level baskets (EW members inside top/bottom-tercile fine
    sectors; short leg restricted to SET100-PIT members)
  - cover-on-demotion: a shorted name leaving SET100 mid-hold is
    force-covered at the first trading day after valid_to
  - real borrow cost: 3.5%/yr accrued daily on outstanding short
    notional + 10bp per-roll short-side spread (borrow_ann/roll_bps
    flags); 15% WHT on the lender side noted, not modeled
  - no short entry across an XD/XR/XW/XB/SPLIT ex-date inside the
    hold month (T-1 check encoded as hold-window exclusion)
  - uptick rule flagged per entry (prior-day close-close <= -10%);
    penalty off by default (monthly holds — execution risk noted)
  - regime6m gate identical to the LO ledger (flat when SET
    trailing-6m <= 0); ATO/ATC assumed avoided by month-end-close
    rebalance convention

NOT a tradable-instruction ledger: mark-only, group/stock-level
weights, no borrow-inventory check (SBL coverage ~70% notional per
set-short-leg-feasibility-2026-12-18.md — substitution assumed).
Exists to accumulate forward OOS evidence for the LS structure;
rerun monthly alongside set-sector-paper.

Run (on tony-dell):
  .venv/bin/python live/set_sector_ls_paper.py --from 2007-01-01 \
      --tag sector-mom12-ls --regime6m
  .venv/bin/python live/set_sector_ls_paper.py --from 2026-12-14 \
      --tag sector-mom12-ls-oos --regime6m   # forward-only rows
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "live"))
sys.path.insert(0, str(ROOT / "research"))
import set_sector_ls_v2 as v2         # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "data"))
    ap.add_argument("--stocks", default="set_pit_stocks")
    ap.add_argument("--sectors", default="set_pit_sectors.csv")
    ap.add_argument("--pit", default="set_constituents_pit.csv")
    ap.add_argument("--from", dest="start", default="2007-01-01")
    ap.add_argument("--to", dest="end", default=None)
    ap.add_argument("--min-members", type=int, default=2)
    ap.add_argument("--score", type=int, default=12)
    ap.add_argument("--regime6m", action="store_true",
                    help="flat months when SET trailing-6m <= 0")
    ap.add_argument("--borrow-ann", type=float, default=v2.BORROW_ANN)
    ap.add_argument("--roll-bps", type=float, default=v2.ROLL_BPS)
    ap.add_argument("--tag", default="sector-mom12-ls")
    ap.add_argument("--out", default=str(Path.home() / "set-eval"
                                          / "paper"))
    a = ap.parse_args()

    prep = v2.prepare(a.data, a.stocks, a.sectors, a.pit, a.min_members)
    if a.end:
        prep["me"] = prep["me"][prep["me"] <= pd.Timestamp(a.end)]

    cfg = dict(lookback=a.score, regime_gate=bool(a.regime6m),
               cost_long=v2.COST, borrow_ann=a.borrow_ann,
               roll_bps=a.roll_bps, demote_cover=True,
               ca_exclude=True, uptick_bps=0.0,
               uptick_drop=v2.UPTICK_DROP)
    led, stats, covers = v2.simulate(prep, a.start,
                                     a.end or str(prep["me"][-1]),
                                     cfg)
    if led.empty:
        print(json.dumps({"tag": a.tag, "note": "no rows"}))
        return

    # benchmark equity columns (same convention as set_sector_paper)
    bench, ew_all, me = prep["bench"], prep["ew_all"], prep["me"]
    beq = eweq = 1.0
    bench_eq, ew_eq = [], []
    for _, r in led.iterrows():
        d = pd.Timestamp(r["date"])
        dn = pd.Timestamp(r["earn_month"])
        beq *= 1 + float(bench.loc[dn] / bench.loc[d] - 1)
        ewv = ew_all.get(dn, np.nan)
        eweq *= 1 + (float(ewv) if np.isfinite(ewv) else 0.0)
        bench_eq.append(round(beq, 6))
        ew_eq.append(round(eweq, 6))
    led["bench_eq"] = bench_eq
    led["ew_eq"] = ew_eq

    OUT = Path(a.out)
    OUT.mkdir(parents=True, exist_ok=True)
    suffix = f"{a.tag}_mom{a.score}" + ("_regime6m" if a.regime6m
                                      else "") + "_lsv2"
    led.to_csv(OUT / f"ledger_ls_{suffix}.csv", index=False)
    s = {
        "strategy": "fine-sector mom%d dollar-neutral LS (top-tercile "
                    "long / bottom-tercile short, stock-level baskets), "
                    "mark-only, v2 execution rules" % a.score,
        "regime6m_gate": bool(a.regime6m),
        "cost_long": v2.COST, "borrow_ann": a.borrow_ann,
        "roll_bps": a.roll_bps,
        "rules": "cover-on-SET100-demotion; no borrow across "
                 "XD/XR/XW/XB/SPLIT; uptick flagged; recall unmodeled",
        "window": [led["date"].iloc[0], led["earn_month"].iloc[-1]],
        "n_months": int(len(led)),
        "invested_months": int(led["invested"].sum()),
        "cover_events_total": int(led["cover_events"].sum()),
        "total_ret_pct": round((led["eq"].iloc[-1] - 1) * 100, 2),
        "bench_ret_pct": round(float(
            led["bench_eq"].iloc[-1] / led["bench_eq"].iloc[0] - 1)
            * 100, 2),
        "ew_ret_pct": round(float(
            led["ew_eq"].iloc[-1] / led["ew_eq"].iloc[0] - 1) * 100, 2),
        "tag": a.tag,
        **{k: stats[k] for k in
           ("ann_pct", "hit_rate", "t_stat", "cagr_pct", "sharpe_mo",
            "maxdd_pct", "avg_borrow_fee_mo_pct", "avg_to_short",
            "avg_to_long", "cover_drag_total_pct") if k in stats},
    }
    with open(OUT / f"summary_ls_{suffix}.json", "w") as f:
        json.dump(s, f, indent=2)
    if covers:
        (OUT / f"covers_ls_{suffix}.json").write_text(
            json.dumps(covers, indent=2))
    print(json.dumps(s, indent=2))


if __name__ == "__main__":
    main()
