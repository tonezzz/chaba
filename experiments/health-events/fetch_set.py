#!/usr/bin/env python3
"""Fetch daily OHLCV for the health-event-study watch list from the
siamchart full EOD archive -> data/set_stocks/<T>.csv.

Adapted from experiments/fdi-sector-impact/fetch_set_archive.py —
same sources/conventions (full archive zip + current-year zip,
archive organized by trading DAY, one CSV per security per day).

Watch list: PR9 CHG BDMS BPK (card pilot names) + SET/SET50/SET100/
SETHD/MAI index rows (same files; SET is the benchmark).

Modes:
  (default)   bootstrap — skip if data/set_stocks populated; else
              download BOTH zips and rebuild every CSV (full history).
  --force     same, ignoring the populated check.
  --refresh   incremental — download ONLY the current-year zip and
              upsert rows into existing CSVs by date.

Run: python3 fetch_set.py [--force|--refresh]   (stdlib only)
"""
import csv
import io
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "data" / "set_stocks"
ZIP_URL = "https://siamchart.com/downloads/set-archive_EOD_1970-LAST.zip"
ZIP_PATH = Path("/tmp/health-set-archive-full.zip")
YEAR_URL = "https://siamchart.com/downloads/set-archive_EOD.zip"
YEAR_PATH = Path("/tmp/health-set-archive-year.zip")
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) chaba-health-event-study"}

WATCH = ["PR9", "CHG", "BDMS", "BPK", "BCH", "SET", "SET50", "SET100",
         "SETHD", "MAI"]


def download(url, path):
    if path.exists() and path.stat().st_size > 1_000_000:
        print(f"reuse {path} ({path.stat().st_size/1e6:.0f}MB)",
              flush=True)
        return
    print(f"downloading {url} ...", flush=True)
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=900) as r, \
            open(path, "wb") as f:
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
    print(f"saved {path} ({path.stat().st_size/1e6:.0f}MB)", flush=True)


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


def _iso(dt):
    return f"{dt[:4]}-{dt[4:6]}-{dt[6:8]}"


def _write_ticker(t, seen):
    rs = sorted(seen.items())
    with open(OUT / f"{t}.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "open", "high", "low", "close", "volume"])
        for dt, (o, h, l, c, v) in rs:
            w.writerow([dt, o, h, l, c, v])
    return len(rs)


def refresh(watch):
    download(YEAR_URL, YEAR_PATH)
    OUT.mkdir(parents=True, exist_ok=True)
    delta = {t: [] for t in watch}
    harvest(YEAR_PATH, delta, watch)
    partial = []
    for t in sorted(watch):
        rs = delta.get(t) or []
        if not rs:
            continue
        path = OUT / f"{t}.csv"
        seen = {}
        if path.exists():
            with open(path, newline="") as f:
                for row in csv.DictReader(f):
                    seen[row["date"]] = [row["open"], row["high"],
                                         row["low"], row["close"],
                                         row["volume"]]
        else:
            partial.append(t)
        for dt, o, h, l, c, v in rs:
            seen[_iso(dt)] = [o, h, l, c, v]
        n = _write_ticker(t, seen)
        print(f"  {t}: {n} rows", flush=True)
    if partial:
        print(f"!! {len(partial)} tickers have ONLY current-year data "
              f"(no prior CSV): {','.join(sorted(partial))}", flush=True)
    print("refresh done", flush=True)


def main():
    force = "--force" in sys.argv
    do_refresh = "--refresh" in sys.argv
    watch = set(WATCH)
    if do_refresh and not (OUT.exists() and any(OUT.glob("*.csv"))):
        print(f"{OUT} empty/missing — --refresh needs existing "
              "history; running full bootstrap instead", flush=True)
        do_refresh = False
    if do_refresh:
        refresh(watch)
        return
    if OUT.exists() and not force:
        n = len(list(OUT.glob("*.csv")))
        if n >= len(watch):
            print(f"{OUT} already populated ({n} files) — use --force")
            return
    download(ZIP_URL, ZIP_PATH)
    download(YEAR_URL, YEAR_PATH)
    OUT.mkdir(parents=True, exist_ok=True)
    rows = {t: [] for t in watch}
    harvest(ZIP_PATH, rows, watch)
    harvest(YEAR_PATH, rows, watch)
    # merge both zips' rows per ticker
    for t in sorted(watch):
        seen = {}
        for dt, o, h, l, c, v in rows[t]:
            seen[_iso(dt)] = [o, h, l, c, v]
        n = _write_ticker(t, seen)
        print(f"{t}: {n} rows", flush=True)
    print("bootstrap done", flush=True)


if __name__ == "__main__":
    main()
