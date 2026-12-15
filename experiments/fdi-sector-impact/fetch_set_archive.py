#!/usr/bin/env python3
"""Harvest daily OHLCV for the fdi-sector-impact watch list from the
siamchart full EOD archive -> data/set_stocks/<T>.csv.

Same sources/conventions as
experiments/gold-thb-usd-causality/live/fetch_set50_stocks.py:
  ZIP_URL   full archive 1970..~1y-stale (~102MB, every SET security)
  YEAR_URL  current-year zip (keeps series current through today)
Archive is organized by trading DAY (one CSV per day covering every
security), so delisted names are present for the days they traded.

Watch list: data/watch.txt (generated from sector_map.yml).
Indexes SET/SET50/SET100/SETHD/MAI always included.

Run: .venv/bin/python fetch_set_archive.py [--force]
Stdlib only.
"""
import csv
import io
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "data" / "set_stocks"
WATCH_FILE = ROOT / "data" / "watch.txt"
ZIP_URL = "https://siamchart.com/downloads/set-archive_EOD_1970-LAST.zip"
ZIP_PATH = Path("/tmp/fdi-set-archive-full.zip")
YEAR_URL = "https://siamchart.com/downloads/set-archive_EOD.zip"
YEAR_PATH = Path("/tmp/fdi-set-archive-year.zip")
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) chaba-lab-collector"}
EXTRA = ["SET", "SET50", "SET100", "SETHD", "MAI"]


def symbols():
    syms = {l.strip().upper() for l in open(WATCH_FILE) if l.strip()}
    return syms | set(EXTRA)


def download():
    for url, path in ((ZIP_URL, ZIP_PATH), (YEAR_URL, YEAR_PATH)):
        if path.exists() and path.stat().st_size > 1_000_000:
            print(f"reuse {path} ({path.stat().st_size/1e6:.0f}MB)",
                  flush=True)
            continue
        print(f"downloading {url} ...", flush=True)
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=900) as r, \
                open(path, "wb") as f:
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
        print(f"saved {path} ({path.stat().st_size/1e6:.0f}MB)",
              flush=True)


def harvest(zpath, rows, watch):
    z = zipfile.ZipFile(zpath)
    names = sorted(n for n in z.namelist() if n.endswith(".csv"))
    bad = 0
    for i, name in enumerate(names):
        try:
            with z.open(name) as fh:
                text = io.TextIOWrapper(fh, encoding="utf-8",
                                        errors="replace")
                for line in text:
                    p = line.rstrip("\n").split(",")
                    if len(p) < 7 or p[0] not in watch:
                        continue
                    rows[p[0]].append(p[1:7])
        except Exception:
            bad += 1
        if (i + 1) % 2000 == 0:
            print(f"  {zpath.name}: {i+1}/{len(names)} files ...",
                  flush=True)
    print(f"{zpath.name}: {len(names)} files, {bad} bad", flush=True)


def main():
    force = "--force" in sys.argv
    watch = symbols()
    if OUT.exists() and not force:
        n = len(list(OUT.glob("*.csv")))
        if n >= len(watch):
            print(f"{OUT} already populated ({n} files) — use --force")
            return
    download()
    OUT.mkdir(parents=True, exist_ok=True)
    rows = {t: [] for t in watch}
    harvest(ZIP_PATH, rows, watch)
    harvest(YEAR_PATH, rows, watch)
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
        print(f"  {t}: {len(rs)} rows {rs[0][0]}..{rs[-1][0]}", flush=True)
    if misses:
        print(f"no archive rows for {len(misses)}: {','.join(misses)}")


if __name__ == "__main__":
    main()
