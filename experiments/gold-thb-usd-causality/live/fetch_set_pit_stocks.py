#!/usr/bin/env python3
"""Harvest daily OHLCV for every symbol in data/set_constituents_pit.csv
from the siamchart full EOD archive -> data/set_pit_stocks/<T>.csv.

Stock-level PIT backtests need price series for names that have since
delisted. The archive is organized by trading DAY (one CSV per day
covering every security), so delisted names ARE present for the days
they traded — series simply end at delisting. Callers must handle
terminal returns via set_constituents_pit.csv valid_to (a series that
ends while the symbol is still a member = delisted/suspended).

Reuses fetch_set50_stocks' download()/harvest(); WATCH is monkeypatched
to the PIT symbol set. Index rows kept for joins.

Run on tony-dell: python3 live/fetch_set_pit_stocks.py [--force]
"""
import csv
import sys
from pathlib import Path

import fetch_set50_stocks as base

ROOT = Path(__file__).resolve().parent.parent
PIT = ROOT / "data" / "set_constituents_pit.csv"
OUT = ROOT / "data" / "set_pit_stocks"
EXTRA = ["SET", "SET50", "SET100", "SETHD", "MAI"]


def symbols():
    syms = set()
    with open(PIT) as f:
        for r in csv.DictReader(f):
            syms.add(r["symbol"].strip().upper())
    return syms | set(EXTRA)


def main():
    force = "--force" in sys.argv
    watch = symbols()
    if OUT.exists() and not force:
        n = len(list(OUT.glob("*.csv")))
        if n >= len(watch):
            print(f"{OUT} already populated ({n} files) — use --force")
            return
    base.download()
    OUT.mkdir(parents=True, exist_ok=True)
    base.WATCH = watch
    rows = {t: [] for t in watch}
    base.harvest(base.ZIP_PATH, rows)
    base.harvest(base.YEAR_PATH, rows)
    misses = []
    for t, rs in sorted(rows.items()):
        if not rs:
            misses.append(t)
            continue
        seen = {}
        for r in rs:
            seen[r[0]] = r
        rs = sorted(seen.values())
        with open(OUT / f"{t}.csv", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["date", "open", "high", "low", "close", "volume"])
            for dt, o, h, l, c, v in rs:
                w.writerow([f"{dt[:4]}-{dt[4:6]}-{dt[6:8]}",
                            o, h, l, c, v])
    print(f"wrote {len(rows) - len(misses)} series -> {OUT}")
    if misses:
        print(f"no archive rows for {len(misses)}: {','.join(misses)}")


if __name__ == "__main__":
    main()
