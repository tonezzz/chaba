#!/usr/bin/env python3
"""gold_trail_ledger.py — reconstruct closed-trade ledger for the gold
trail overlay variants (BEN-2588 QC coverage gap).

trail_shadow.jsonl only records daily state (pos/state) since the
shadow window opened — far too thin for backtest_qc.py. This script
replays trail_overlay.trail_frame over the FULL hazard CSV history
(1991->today, ~10k daily rows per leg) and emits one JSONL record per
position round-trip in the same schema as set_trail_trades.jsonl:

  {"variant": "<leg>_<vname>", "ticker": "<leg>", "entry_date",
   "exit_date", "entry_px", "exit_px", "ret_gross_pct",
   "ret_net_pct", "reason": "stop", "days", "open"}

Position convention matches trail_overlay/jh_trade_eval: pos[t-1]
earns ret[t]. A trade = maximal run of pos==1; entry at close of the
first pos=1 day, exit at close of the first pos=0 day after the run
(the stop day still earns its return — conservative, same as the
portfolio stats in set_trail_backtest).

Cost: 0.15% RT per round-trip (GLD/XAUT-class ETF spread+commission);
backtest_qc.py stress-tests 0.15/0.30/0.60/1.00% anyway.

Usage:
  .venv/bin/python live/gold_trail_ledger.py [--out PATH]
      [--index-out PATH]   # also emit per-leg px CSV for regime split
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import trail_overlay as to  # noqa: E402

COST_RT = 0.15  # % per round-trip
OUT_DIR = Path.home() / "gold-eval" / "forecast"


def trades_for(fr, ret):
    """fr: trail_frame DataFrame [pos,state,peak_ratio]; ret: daily
    return Series aligned to fr.index. Returns list of trade dicts."""
    pos = fr["pos"].values.astype(int)
    n = len(pos)
    px = (1.0 + ret.fillna(0.0)).cumprod().astype(float)
    dates = fr.index
    trades = []
    i = 0
    while i < n:
        if pos[i] != 1:
            i += 1
            continue
        a = i                      # entry day (pos flips 0->1, or i==0)
        while i + 1 < n and pos[i + 1] == 1:
            i += 1
        b = i                      # last pos==1 day of the run
        # exit day = first pos==0 day after run; if run reaches the
        # end of data the trade is still open.
        if b + 1 < n:
            e = b + 1
            open_ = False
        else:
            e = b
            open_ = True
        entry_px = float(px.iloc[a])
        exit_px = float(px.iloc[e])
        gross = (exit_px / entry_px - 1.0) * 100.0
        net = gross - COST_RT
        trades.append({
            "entry_date": str(dates[a].date()),
            "exit_date": str(dates[e].date()),
            "entry_px": round(entry_px, 6),
            "exit_px": round(exit_px, 6),
            "ret_gross_pct": round(gross, 4),
            "ret_net_pct": round(net, 4),
            "reason": "stop",
            "days": int(e - a),
            "open": open_,
        })
        i = b + 1
    return trades


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(OUT_DIR / "gold_trail_trades.jsonl"))
    ap.add_argument("--index-out", default=str(OUT_DIR / "gold_trail_index.csv"))
    args = ap.parse_args()

    rows = []
    index_frames = {}
    for leg, (fname, ret_col) in to.LEGS.items():
        loaded = to.load_leg(leg)
        if loaded is None:
            print(f"{leg}: hazard csv missing", file=sys.stderr)
            continue
        df, _ = loaded
        ret = df[ret_col]
        for vname, (K, reentry, gk) in to.VARIANTS.items():
            fr = to.trail_frame(df, ret_col, K, reentry, gate_kind=gk)
            vtrades = trades_for(fr, ret)
            for tr in vtrades:
                tr["variant"] = f"{leg}_{vname}"
                tr["ticker"] = leg
                rows.append(tr)
            print(f"{leg}/{vname}: {len(vtrades)} round-trips",
                  file=sys.stderr)
        # regime benchmark: leg's own price index (px), USD leg is
        # canonical — THB leg regime calls are ~identical
        if leg == "usd":
            index_frames["usd"] = pd.DataFrame(
                {"date": df.index, "close": (1.0 + ret.fillna(0.0)
                                             ).cumprod()})

    with open(args.out, "w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    print(f"wrote {len(rows)} trades -> {args.out}", file=sys.stderr)

    if index_frames:
        idx = index_frames["usd"]
        idx.to_csv(args.index_out, index=False)
        print(f"wrote regime index -> {args.index_out}", file=sys.stderr)


if __name__ == "__main__":
    main()
