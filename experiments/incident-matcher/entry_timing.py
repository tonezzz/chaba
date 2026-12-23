#!/usr/bin/env python3
"""Entry-timing sensitivity for the matcher (OPS-2559 wave-riding rules).

The card's honest caveat: 'getting ahead' = 'getting positioned at the
first credible signal'. This measures how the edge decays as entry is
delayed past the event: for each main pattern, recompute net excess at
entry_lag 0..4 (exit_td fixed at the pattern's 20) over ALL candidate
events (not walk-forward — this is a measurement, not a trade sim).

Run: python3 entry_timing.py
"""
import json, os, sys
import numpy as np
import pandas as pd

import matcher as M
import run_backtest as RB

ROOT = os.path.dirname(os.path.abspath(__file__))
FOCUS = ["ts-peer-long", "ts-announcer-fade", "ts-supplier-long",
         "fdi-th-inbound-fade", "fdi-us-inbound-fade",
         "macro-th-surprise-follow"]


def main():
    events = M.load_all_events()
    fps = [M.fingerprint(e) for e in events]
    pats = {p["id"]: p for p in RB.PATTERNS if p["id"] in FOCUS}
    # pre-load bench + instrument returns once
    for lag in range(5):
        print(f"--- entry_lag={lag} ---")
        for pid in FOCUS:
            pat = pats[pid]
            xs = []
            for ev in events:
                if not RB.pattern_matches(pat, ev):
                    continue
                for p in RB.event_positions(pat, ev, None):
                    mk = p["market"]
                    td = RB.trade_dates(mk, ev["date"], lag,
                                        pat["exit_td"])
                    if td is None:
                        continue
                    e, x = td
                    rs = RB.ret_series(mk, p["instrument"], p["unit"])
                    bs = RB.bench_series(mk)
                    if rs is None:
                        continue
                    rs_a = rs.reindex(bs.index)
                    _, _, exc = RB.window_stats(rs_a, bs, e, x, p["side"])
                    xs.append(exc - RB.COST_RT.get(mk, 0.005))
            if xs:
                a = np.array(xs)
                sd = a.std(ddof=1) if len(a) > 1 else 0
                t = a.mean() / (sd / np.sqrt(len(a))) if sd else 0
                print(f"  {pid:30s} n={len(a):4d} mean={a.mean():+.4f} "
                      f"t={t:+.2f} hit={(a>0).mean():.2f}")


if __name__ == "__main__":
    main()
