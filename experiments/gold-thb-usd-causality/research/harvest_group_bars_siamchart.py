#!/usr/bin/env python3
"""Harvest daily bars for corporate-group tickers missing from Yahoo
(MINTF, INTUCH, THBEV, SCGC, SCGJWD->SJWD, BSRC, GULF full history)
from the siamchart EOD archive -> data/group-linkage/bars-siamchart/
<T>.json in the same shape as the Yahoo cache (adj=close, RAW prices —
siamchart has no adjustment; dividend drag disclosed in report).

Downloads the two zips to /tmp once (reuse fetch_set50_stocks.py
conventions), scans day-files, keeps WATCH rows.
"""
import io
import json
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "group-linkage" / "bars-siamchart"
ZIPS = [
    ("https://siamchart.com/downloads/set-archive_EOD_1970-LAST.zip",
     Path("/tmp/set-archive-full.zip")),
    ("https://siamchart.com/downloads/set-archive_EOD.zip",
     Path("/tmp/set-archive-year.zip")),
]
WATCH = {"SJWD"}  # SCGJWD Logistics trades as SJWD on SET/siamchart
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) chaba-lab-collector"}


def download():
    for url, path in ZIPS:
        if path.exists() and path.stat().st_size > 1_000_000:
            print(f"reuse {path} ({path.stat().st_size/1e6:.0f}MB)",
                  file=sys.stderr)
            continue
        print(f"downloading {url} ...", file=sys.stderr)
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=600) as r, \
                open(path, "wb") as f:
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
        print(f"saved {path} ({path.stat().st_size/1e6:.0f}MB)",
              file=sys.stderr)


def harvest(zpath, rows):
    z = zipfile.ZipFile(zpath)
    names = sorted(n for n in z.namelist() if n.endswith(".csv"))
    for i, name in enumerate(names):
        try:
            with z.open(name) as fh:
                text = io.TextIOWrapper(fh, encoding="utf-8",
                                        errors="replace")
                for line in text:
                    p = line.rstrip("\n").split(",")
                    if len(p) < 7 or p[0] not in WATCH:
                        continue
                    # TICKER,YYYYMMDD,O,H,L,C,V -> ts,o,h,l,c,v,adj=c
                    try:
                        ymd = p[1]
                        ts = int(time.mktime(time.strptime(ymd, "%Y%m%d")))
                        o, h, l, c = (float(x) for x in p[2:6])
                        v = float(p[6])
                    except (ValueError, OverflowError):
                        continue
                    rows[p[0]].append([ts, o, h, l, c, v, c])
        except Exception as e:  # noqa: BLE001
            print(f"  !! skip {name}: {e}", file=sys.stderr)
        if (i + 1) % 2000 == 0:
            print(f"  {zpath.name}: {i+1}/{len(names)}", file=sys.stderr)


def main():
    download()
    OUT.mkdir(parents=True, exist_ok=True)
    rows = {t: {} for t in WATCH}
    for url, zpath in ZIPS:
        z = zipfile.ZipFile(zpath)
        names = sorted(n for n in z.namelist() if n.endswith(".csv"))
        for i, name in enumerate(names):
            try:
                with z.open(name) as fh:
                    text = io.TextIOWrapper(fh, encoding="utf-8",
                                            errors="replace")
                    for line in text:
                        p = line.rstrip("\n").split(",")
                        if len(p) < 7 or p[0] not in WATCH:
                            continue
                        try:
                            ymd = p[1]
                            ts = int(time.mktime(
                                time.strptime(ymd, "%Y%m%d")))
                            o, h, l, c = (float(x) for x in p[2:6])
                            v = float(p[6])
                        except (ValueError, OverflowError):
                            continue
                        rows[p[0]][ts] = [ts, o, h, l, c, v, c]
            except Exception as e:  # noqa: BLE001
                print(f"  !! skip {name}: {e}", file=sys.stderr)
            if (i + 1) % 2000 == 0:
                print(f"  {zpath.name}: {i+1}/{len(names)}",
                      file=sys.stderr)
    for t, d in rows.items():
        if not d:
            print(f"  !! no rows for {t}", file=sys.stderr)
            continue
        bars = [d[k] for k in sorted(d)]
        safe = t
        (OUT / f"{safe}.json").write_text(json.dumps(
            {"symbol": t + ".BK", "source": "siamchart-raw",
             "bars": bars}))
        print(f"  {t}: {len(bars)} bars "
              f"{time.strftime('%Y-%m-%d', time.localtime(bars[0][0]))}.."
              f"{time.strftime('%Y-%m-%d', time.localtime(bars[-1][0]))}",
              file=sys.stderr)


if __name__ == "__main__":
    main()
