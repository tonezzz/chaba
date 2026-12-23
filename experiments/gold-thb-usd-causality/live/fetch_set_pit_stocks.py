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

--refresh: daily incremental mode (set-factor-paper job) — harvests
only the current-year zip and upserts data/set_pit_stocks/<T>.csv
(same convention as set_stock_screen: history preserved, current-year
rows refreshed/added). The year zip is cached per calendar day at
base.YEAR_PATH, usually already warm from the 07:20 screen run.

Run on tony-dell: python3 live/fetch_set_pit_stocks.py [--force|--refresh]
"""
import csv
import io
import sys
import time
import urllib.request
import zipfile
from datetime import date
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


def _year_rows(watch):
    """Harvest {sym: {iso_date: [o,h,l,c,v]}} from the current-year zip,
    downloading it first unless today's copy is already cached."""
    fresh = base.YEAR_PATH.exists() and \
        time.strftime("%Y-%m-%d",
                      time.localtime(base.YEAR_PATH.stat().st_mtime)) \
        == date.today().isoformat()
    if not fresh:
        print("downloading year zip ...")
        req = urllib.request.Request(base.YEAR_URL, headers=base.UA)
        with urllib.request.urlopen(req, timeout=300) as r, \
                open(base.YEAR_PATH, "wb") as f:
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
    z = zipfile.ZipFile(base.YEAR_PATH)
    names = sorted(n for n in z.namelist() if n.endswith(".csv"))
    rows = {t: {} for t in watch}
    bad = 0
    for name in names:
        try:
            with z.open(name) as fh:
                text = io.TextIOWrapper(fh, encoding="utf-8",
                                        errors="replace")
                for line in text:
                    p = line.rstrip("\n").split(",")
                    if len(p) < 7 or p[0] not in watch:
                        continue
                    dt = p[1]
                    iso = f"{dt[:4]}-{dt[4:6]}-{dt[6:8]}"
                    rows[p[0]][iso] = p[2:7]
        except Exception:
            bad += 1
    print(f"year zip: {len(names)} day-files ({bad} bad)")
    return rows


def _upsert(t, new_rows):
    """Merge year-zip rows into OUT/<t>.csv; rewrite only on change.
    Returns number of newly added dates (0 = file untouched or absent
    with no rows)."""
    path = OUT / f"{t}.csv"
    merged = {}
    if path.exists():
        with open(path) as f:
            for r in csv.DictReader(f):
                merged[r["date"]] = [r["open"], r["high"], r["low"],
                                     r["close"], r["volume"]]
    changed = False
    n_new = 0
    for d, v in new_rows.items():
        if d not in merged:
            n_new += 1
            changed = True
        elif merged[d] != v:
            changed = True
        merged[d] = v
    if not merged or not changed:
        return 0
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "open", "high", "low", "close", "volume"])
        for d in sorted(merged):
            w.writerow([d] + merged[d])
    return n_new


def refresh():
    watch = symbols()
    OUT.mkdir(parents=True, exist_ok=True)
    rows = _year_rows(watch)
    touched = total_new = 0
    for t in sorted(watch):
        n = _upsert(t, rows.get(t, {}))
        if n:
            touched += 1
            total_new += n
    print(f"refresh: {touched} series gained {total_new} new rows "
          f"-> {OUT}")


def main():
    if "--refresh" in sys.argv:
        refresh()
        return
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
