#!/usr/bin/env python3
"""Parse siamchart full-history zip for MAI basket tickers + ETFs.

Writes one CSV per ticker into .dispatch-scratch/mai-proxy/basket/
as date,open,high,low,close,volume (siamchart convention).
"""
import io
import re
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent / "basket"
OUT.mkdir(exist_ok=True)
SIAM_FULL = "https://siamchart.com/downloads/set-archive_EOD_1970-LAST.zip"
SIAM_YEAR = "https://siamchart.com/downloads/set-archive_EOD.zip"
SINCE = "2010-01-01"

TICKERS = set(l.strip() for l in open("/tmp/mai_tickers.txt") if l.strip())
TICKERS |= {"BMSCG", "BSET100", "MAI", "SET", "SET50", "TDEX", "1DIV", "SETHD" if False else "SETHD"}
# fix: SETHD may not exist; harmless if absent
TICKERS.discard("SETHD")
TICKERS.add("BMSCG")


def http(url, timeout=600):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    return urllib.request.urlopen(req, timeout=timeout).read()


def cell(v):
    v = (v or "").strip()
    if v in ("", "-"):
        return None
    try:
        return float(v)
    except ValueError:
        return v


def parse_zip(blob, wanted, since, rows):
    date_re = re.compile(r"(\d{4}-\d{2}-\d{2})")
    n = 0
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        for name in z.namelist():
            if not name.endswith(".csv"):
                continue
            m = date_re.search(name)
            if m and m.group(1) < since:
                continue
            n += 1
            try:
                with z.open(name) as fh:
                    text = io.TextIOWrapper(fh, encoding="utf-8",
                                            errors="replace")
                    for line in text:
                        p = line.rstrip("\n").split(",")
                        if len(p) < 7 or p[0] not in wanted:
                            continue
                        d = "%s-%s-%s" % (p[1][0:4], p[1][4:6], p[1][6:8])
                        rows[p[0]][d] = [cell(p[2]), cell(p[3]), cell(p[4]),
                                         cell(p[5]), cell(p[6])]
            except Exception:
                continue
    print(f"members={n}", file=sys.stderr)
    return rows


def main():
    rows = {t: {} for t in TICKERS}
    print("downloading zip...", file=sys.stderr)
    blob = http(SIAM_FULL)
    print(f"{len(blob)/1e6:.0f}MB", file=sys.stderr)
    rows = parse_zip(blob, TICKERS, SINCE, rows)
    blob2 = http(SIAM_YEAR)
    rows = parse_zip(blob2, TICKERS, "1970-01-01", rows)
    import csv
    for t, rr in rows.items():
        if not rr:
            continue
        with open(OUT / f"{t}.csv", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["date", "open", "high", "low", "close", "volume"])
            for d in sorted(rr):
                w.writerow([d] + rr[d])
    print(f"wrote {sum(1 for r in rows.values() if r)} tickers to {OUT}",
          file=sys.stderr)


if __name__ == "__main__":
    main()
