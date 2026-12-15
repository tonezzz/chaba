#!/usr/bin/env python3
"""Harvest daily OHLCV for the fdi-sector-impact watch list from the
siamchart full EOD archive -> data/set_stocks/<T>.csv.

Same sources/conventions as
experiments/gold-thb-usd-causality/live/fetch_set50_stocks.py:
  ZIP_URL   full archive 1970..~1y-stale (~102MB, every SET security)
  YEAR_URL  current-year zip (keeps series current through today)
Archive is organized by trading DAY (one CSV per day covering every
security), so delisted names are present for the days they traded.

Watch list: data/watch.txt (generated from sector_map.yml) UNION the
SET50+held single-stock list imported from
gold-thb-usd-causality/live/fetch_set50_stocks.py (OPS-2607 — per-stock
news candidates promote to single-ticker baskets that need prices) UNION
EXTRA indexes (SET/SET50/SET100/SETHD/MAI always included).

Modes:
  (default)   bootstrap — skip if data/set_stocks populated; else
              download BOTH zips and rebuild every CSV (full history).
  --force     same, ignoring the populated check.
  --refresh   incremental — download ONLY the current-year zip and
              upsert rows into existing CSVs by date. Tickers with no
              existing CSV get current-year-only history (run --force
              once for full history on them).

Run: .venv/bin/python fetch_set_archive.py [--force|--refresh]
Needs pyyaml (sector_map.yml -> watch.txt generation).
"""
import csv
import importlib.util
import io
import sys
import urllib.request
import zipfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "data" / "set_stocks"
WATCH_FILE = ROOT / "data" / "watch.txt"
ZIP_URL = "https://siamchart.com/downloads/set-archive_EOD_1970-LAST.zip"
ZIP_PATH = Path("/tmp/fdi-set-archive-full.zip")
YEAR_URL = "https://siamchart.com/downloads/set-archive_EOD.zip"
YEAR_PATH = Path("/tmp/fdi-set-archive-year.zip")
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) chaba-lab-collector"}
EXTRA = ["SET", "SET50", "SET100", "SETHD", "MAI"]
SET50_SRC = (ROOT.parent / "gold-thb-usd-causality" / "live" /
             "fetch_set50_stocks.py")


def _set50_extra():
    """SET50 TICKERS + HELD from the gold lab's canonical list."""
    try:
        spec = importlib.util.spec_from_file_location(
            "fetch_set50_stocks", SET50_SRC)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return set(mod.TICKERS) | set(mod.HELD)
    except Exception as ex:
        print(f"!! SET50 source {SET50_SRC} unreadable "
              f"({type(ex).__name__}: {ex}) — stock coverage limited "
              "to watch.txt", flush=True)
        return set()


def ensure_watch_file():
    """data/watch.txt is generated (gitignored): union of every ticker in
    sector_map.yml's TH baskets. Regenerate only when missing so manual
    additions survive."""
    if WATCH_FILE.exists():
        return
    smap = yaml.safe_load(
        open(ROOT / "sector_map.yml"))["th"]
    syms = sorted({t for ts in smap.values() for t in ts})
    WATCH_FILE.parent.mkdir(parents=True, exist_ok=True)
    WATCH_FILE.write_text("\n".join(syms) + "\n")
    print(f"generated {WATCH_FILE} ({len(syms)} tickers from "
          "sector_map.yml)", flush=True)


def symbols():
    ensure_watch_file()
    syms = {l.strip().upper() for l in open(WATCH_FILE) if l.strip()} \
        if WATCH_FILE.exists() else set()
    syms |= _set50_extra() | set(EXTRA)
    return syms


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
    """seen: {iso_date: [o,h,l,c,v]} -> sorted CSV."""
    rs = sorted(seen.items())
    with open(OUT / f"{t}.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "open", "high", "low", "close", "volume"])
        for dt, (o, h, l, c, v) in rs:
            w.writerow([dt, o, h, l, c, v])
    return len(rs)


def refresh(watch):
    """Year-zip upsert: merge current-year rows into existing CSVs."""
    download(YEAR_URL, YEAR_PATH)
    OUT.mkdir(parents=True, exist_ok=True)
    delta = {t: [] for t in watch}
    harvest(YEAR_PATH, delta, watch)
    partial = []
    n_upd = 0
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
        n_upd += 1
        print(f"  {t}: {n} rows", flush=True)
    if partial:
        print(f"!! {len(partial)} tickers have ONLY current-year data "
              f"(no prior CSV): {','.join(sorted(partial)[:20])}"
              + (" ..." if len(partial) > 20 else "")
              + " — run --force once for full history", flush=True)
    print(f"refresh done: {n_upd} tickers upserted", flush=True)


def main():
    force = "--force" in sys.argv
    do_refresh = "--refresh" in sys.argv
    watch = symbols()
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
    misses = []
    for t, rs in sorted(rows.items()):
        if not rs:
            misses.append(t)
            continue
        seen = {}
        for r in rs:
            seen[_iso(r[0])] = r[1:]
        n = _write_ticker(t, seen)
        print(f"  {t}: {n} rows "
              f"{min(seen)}..{max(seen)}", flush=True)
    if misses:
        print(f"no archive rows for {len(misses)}: {','.join(misses)}")


if __name__ == "__main__":
    main()
