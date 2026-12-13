#!/usr/bin/env python3
"""Extract SET100 constituent daily OHLCV from the siamchart full archive.

Sibling of fetch_set50_stocks.py — same sources/conventions, wider
universe for the survivorship-bias bound (card
set-momentum-survivorship-bound, OPS-2277). Downloads/reuses
set-archive_EOD_1970-LAST.zip + current-year zip, keeps only the watch
tickers, writes one CSV per ticker to data/set100_stocks/<TICKER>.csv.

SET100 member list source: official SET semi-annual review PDF
"SET50/SET100 Index Constituents — H2 2026 (July 1 - December 31, 2026,
update June 17, 2026)", media.set.or.th:
  https://media.set.or.th/set/Documents/2026/Jun/SET50-SET100-H2-2026.pdf
100 numbered constituents (AAV..WHAUP); Inclusion/Exclusion sections of
the PDF are review deltas, not members. Same survivorship caveat as
SET50 — current constituents only, delisted names unobservable.

Env overrides (scratch runs outside the checkout):
  SET100_OUT   output dir (default data/set100_stocks)
  SET100_ZIP   reuse a different full-archive zip path
  SET100_YEAR  reuse a different current-year zip path

Run on tony-dell: python3 live/fetch_set100_stocks.py [--force]
"""
import csv
import io
import os
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(os.environ.get(
    "SET100_OUT", ROOT / "data" / "set100_stocks"))
ZIP_URL = "https://siamchart.com/downloads/set-archive_EOD_1970-LAST.zip"
ZIP_PATH = Path(os.environ.get("SET100_ZIP", "/tmp/set-archive-full.zip"))
# full archive ends ~1y stale; current-year zip carries the live year
YEAR_URL = "https://siamchart.com/downloads/set-archive_EOD.zip"
YEAR_PATH = Path(os.environ.get("SET100_YEAR", "/tmp/set-archive-year.zip"))
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) chaba-lab-collector"}

# SET100 constituents — SET H2-2026 review PDF (see docstring)
TICKERS = """AAV ADVANC AEONTS AMATA AOT AP AURA AWC BA BAM BANPU BBL BCH BCP
BCPG BDMS BEM BGRIM BH BJC BLA BTG BTS CBG CCET CENTEL CHG CK COM7
CPALL CPF CPN CRC DELTA DOHOME EA EGCO ERW GFPT GLOBAL GPSC GULF
GUNKUL HANA HMPRO ICHI IRPC IVL JMT JTS KBANK KCE KKP KTB KTC LH M
MEGA MINT MOSHI MRDIYT MTC OR OSP PLANB PR9 PRM PTG PTT PTTEP PTTGC QH
RATCH RCL SAWAD SCB SCC SCGP SIRI SPALI SPRC STA STECON STGT TASCO TCAP
TFG THAI THCOM TIDLOR TISCO TLI TOA TOP TRUE TTB TU VGI WHA WHAUP""".split()

# index rows live in the same files — keep them too for joins
EXTRA = ["SET", "SET50", "SET100", "SETHD", "MAI"]
WATCH = set(TICKERS) | set(EXTRA)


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
