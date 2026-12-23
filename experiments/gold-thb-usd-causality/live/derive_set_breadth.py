#!/usr/bin/env python3
"""Derive SET market breadth from the set_pit_stocks OHLCV panels
(card lab-data-expansion-probe, target 2).

set.or.th serves NO historical breadth — the /api/set/market/
investor-type-chart endpoint only exposes trailing ~5d daily + 13
monthly aggregates (verified 2026-12-19), and the mktstat xls files
carry breadth-adjacent aggregates only. The one honest historical
source is the stock-level panel store itself: count advancers /
decliners / unchanged, up-vs-down volume, and 252-day new
highs/lows across the set_pit_stocks universe.

CAVEATS (documented in docs/reports/data-expansion-probe-2026-12-19.md):
- Universe = the 295 set_pit_stocks panels (the lab's point-in-time
  investable universe), NOT the full ~870-name SET register. Breadth
  here is "breadth of the lab universe".
- Volume is share volume as reported per panel; no baht-value column.
- A stock suspended/halted simply has no row -> contributes nothing
  that day (standard breadth convention).

Input : <data>/set_pit_stocks/<TICKER>.csv  (date,open,high,low,close,volume)
Output: <data>/set_breadth_daily.csv
    date,n_stocks,advancers,decliners,unchanged,
    up_volume,down_volume,pct_adv,adv_dec_ratio,
    new_highs_252,new_lows_252

Usage:
    python3 live/derive_set_breadth.py [--data-dir DIR] [--lookback 252]
"""
import csv
import sys
from collections import defaultdict, deque
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
PANELS = "set_pit_stocks"
OUT = "set_breadth_daily.csv"
# index pseudo-panels stored alongside the stock panels — not stocks
INDEX_PANELS = {"SET", "SET50", "SET100", "MAI"}


def new_extreme_flags(closes, lookback, want_high):
    """flags[i] = closes[i] strictly exceeds (want_high) / undercuts
    (want_low) every close in the prior `lookback` days. O(n) via two
    monotonic deques (window = closes[max(0,i-lookback):i], i.e. the
    `lookback` closes BEFORE i — current element excluded)."""
    n = len(closes)
    flags = [False] * n
    dq_max = deque()   # decreasing values -> front = max
    dq_min = deque()   # increasing values -> front = min
    for i, c in enumerate(closes):
        # window = closes[max(0,i-lookback):i]  (prior `lookback` days)
        lo = max(0, i - lookback)
        # evict out-of-window
        while dq_max and dq_max[0] < lo:
            dq_max.popleft()
        while dq_min and dq_min[0] < lo:
            dq_min.popleft()
        if i > 0 and dq_max and dq_min:
            if want_high and c > closes[dq_max[0]]:
                flags[i] = True
            if not want_high and c < closes[dq_min[0]]:
                flags[i] = True
        # push current into deques (for future windows)
        while dq_max and closes[dq_max[-1]] <= c:
            dq_max.pop()
        dq_max.append(i)
        while dq_min and closes[dq_min[-1]] >= c:
            dq_min.pop()
        dq_min.append(i)
    return flags


def load_panel(path):
    """-> list[(date, close, volume)] sorted by date."""
    rows = []
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            try:
                rows.append((r["date"], float(r["close"]),
                             float(r["volume"])))
            except (KeyError, ValueError):
                continue
    rows.sort(key=lambda x: x[0])
    return rows


def main():
    global DATA
    args = sys.argv[1:]
    if "--data-dir" in args:
        DATA = Path(args[args.index("--data-dir") + 1])
    lookback = 252
    if "--lookback" in args:
        lookback = int(args[args.index("--lookback") + 1])
    panels_dir = DATA / PANELS
    if not panels_dir.is_dir():
        sys.exit(f"no panels dir: {panels_dir}")

    agg = defaultdict(lambda: [0, 0, 0, 0, 0.0, 0.0, 0, 0])
    # date -> [n, adv, dec, unch, up_vol, down_vol, new_hi, new_lo]
    files = [f for f in sorted(panels_dir.glob("*.csv"))
             if f.stem not in INDEX_PANELS]
    for fp in files:
        rows = load_panel(fp)
        if len(rows) < 2:
            continue
        closes = [r[1] for r in rows]
        hi = new_extreme_flags(closes, lookback, True)
        lo = new_extreme_flags(closes, lookback, False)
        for i in range(1, len(rows)):
            d = rows[i][0]
            diff = rows[i][1] - rows[i - 1][1]
            a = agg[d]
            a[0] += 1
            if diff > 0:
                a[1] += 1
                a[4] += rows[i][2]
            elif diff < 0:
                a[2] += 1
                a[5] += rows[i][2]
            else:
                a[3] += 1
            if hi[i]:
                a[6] += 1
            if lo[i]:
                a[7] += 1

    out_path = DATA / OUT
    with open(out_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "n_stocks", "advancers", "decliners",
                    "unchanged", "up_volume", "down_volume",
                    "pct_adv", "adv_dec_ratio",
                    "new_highs_252", "new_lows_252"])
        for d in sorted(agg):
            n, adv, dec, unch, uv, dv, nh, nl = agg[d]
            pct = round(100.0 * adv / n, 2) if n else ""
            ratio = round(adv / dec, 3) if dec else ""
            w.writerow([d, n, adv, dec, unch,
                        int(uv), int(dv), pct, ratio, nh, nl])
    print(f"{OUT}: {len(agg)} trading days from {len(files)} panels "
          f"-> {out_path}")


if __name__ == "__main__":
    main()
