#!/usr/bin/env python3
"""Extract SET50 constituent daily OHLCV from the siamchart full archive.

One-time bootstrap for stock-level analysis (OPS-2222 stock-picking
path). Downloads set-archive_EOD_1970-LAST.zip (~102MB, every SET
security + index, full history), keeps only the watch tickers, writes
one CSV per ticker to data/set50_stocks/<TICKER>.csv.

Stdlib only — same sources/conventions as live/fetch_funds.py.

Run on tony-dell: python3 live/fetch_set50_stocks.py [--force]
"""
import csv
import io
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "set50_stocks"
ZIP_URL = "https://siamchart.com/downloads/set-archive_EOD_1970-LAST.zip"
ZIP_PATH = Path("/tmp/set-archive-full.zip")
# full archive ends ~1y stale; current-year zip carries the live year
YEAR_URL = "https://siamchart.com/downloads/set-archive_EOD.zip"
YEAR_PATH = Path("/tmp/set-archive-year.zip")
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) chaba-lab-collector"}

# SET50 constituents (en.wikipedia SET50_Index, captured 2026-12-12)
TICKERS = """ADVANC AOT AWC BANPU BBL BCP BDMS BEM BH BJC BTS CBG CCET COM7
CPALL CPF CPN CRC DELTA EGCO GPSC GULF HMPRO IVL KBANK KCE KKP KTB KTC
LH MINT MTC OR OSP PTT PTTEP PTTGC RATCH SCB SCC SCGP TCAP TIDLOR TISCO
TLI TOP TRUE TTB TU VGI WHA""".split()

# index rows live in the same files — keep them too for joins
EXTRA = ["SET", "SET50", "SET100", "SETHD", "MAI"]

# portfolio-held names outside SET50 — price coverage for
# portfolio-pulse ladders + sync marks (OPS-2547). BLISS excluded:
# absent from siamchart feed since ~Oct-2026 (delisted/suspended?) —
# stays on statement marks, disclosed.
HELD = ["AEONTS", "RCL", "SIRI", "SPALI", "WIN"]
WATCH = set(TICKERS) | set(EXTRA) | set(HELD)


def download():
    for url, path in ((ZIP_URL, ZIP_PATH), (YEAR_URL, YEAR_PATH)):
        if path.exists() and path.stat().st_size > 1_000_000:
            print(f"reuse {path} ({path.stat().st_size/1e6:.0f}MB)")
            continue
        print(f"downloading {url} ...")
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=600) as r, \
                open(path, "wb") as f:
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
        print(f"saved {path} ({path.stat().st_size/1e6:.0f}MB)")


def harvest(zpath, rows):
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
                    if len(p) < 7 or p[0] not in WATCH:
                        continue
                    rows[p[0]].append(p[1:7])
        except Exception as e:
            bad += 1
            print(f"  !! skip {name}: {e}")
        if (i + 1) % 2000 == 0:
            print(f"  {zpath.name}: {i+1}/{len(names)} files ...")
    print(f"{zpath.name}: {len(names)} files, {bad} bad")


def main():
    force = "--force" in sys.argv
    if OUT.exists() and not force:
        n = len(list(OUT.glob("*.csv")))
        if n >= len(WATCH):
            print(f"{OUT} already populated ({n} files) — use --force")
            return
    download()
    OUT.mkdir(parents=True, exist_ok=True)
    rows = {t: [] for t in WATCH}
    harvest(ZIP_PATH, rows)
    harvest(YEAR_PATH, rows)
    for t, rs in rows.items():
        if not rs:
            print(f"  !! no rows for {t}")
            continue
        # dedupe by date (year zip overlaps nothing, but be safe)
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
        print(f"  {t}: {len(rs)} rows {rs[0][0]}..{rs[-1][0]}")


if __name__ == "__main__":
    main()
