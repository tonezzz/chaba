#!/usr/bin/env python3
"""Focused fetch for god-mai-executable-proxy dispatch.

Downloads the siamchart full-history EOD zip ONCE and extracts only the
tickers we need (MAI index, SET index for context, TDEX ETF, USD/THB via
Yahoo). Writes gold-lab-format CSVs into the worktree data dir.

Reuses parsing logic equivalent to live/fetch_funds.py but scoped:
- since=2010-01-01 keeps ~16y of daily files (enough for 2015-06 start +
  126d momentum warmup + SMA200 warmup).
"""
import io
import json
import sys
import time
import urllib.request
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "experiments/gold-thb-usd-causality/data"
SIAM_FULL = "https://siamchart.com/downloads/set-archive_EOD_1970-LAST.zip"
SIAM_YEAR = "https://siamchart.com/downloads/set-archive_EOD.zip"
SINCE = "2010-01-01"

# tickers to keep from the zip
WANTED = {"MAI", "SET", "SET50", "TDEX"}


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


def parse_zip(blob, wanted, since):
    out = {t: {} for t in wanted}
    import re
    date_re = re.compile(r"(\d{4}-\d{2}-\d{2})")
    n_members = 0
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        for name in z.namelist():
            if not name.endswith(".csv"):
                continue
            m = date_re.search(name)
            if m and m.group(1) < since:
                continue
            n_members += 1
            try:
                with z.open(name) as fh:
                    text = io.TextIOWrapper(fh, encoding="utf-8",
                                            errors="replace")
                    for line in text:
                        p = line.rstrip("\n").split(",")
                        if len(p) < 7 or p[0] not in wanted:
                            continue
                        d = "%s-%s-%s" % (p[1][0:4], p[1][4:6], p[1][6:8])
                        out[p[0]][d] = [cell(p[2]), cell(p[3]), cell(p[4]),
                                        cell(p[5]), cell(p[6])]
            except Exception as e:
                print(f"skip {name}: {e}", file=sys.stderr)
    print(f"parsed {n_members} members since {since}", file=sys.stderr)
    return out


def yahoo_bars(symbol, since):
    p1 = int(datetime.fromisoformat(since).replace(
        tzinfo=timezone.utc).timestamp())
    now = int(time.time())
    out = {}
    t = p1
    while t < now:
        t2 = min(t + 2 * 365 * 86400, now)
        url = ("https://query1.finance.yahoo.com/v8/finance/chart/"
               + symbol + "?interval=1d"
               + f"&period1={p1 if t == p1 else t}&period2={t2}"
               + "&events=div%2Csplit")
        # simpler: single chunk per 2y window
        url = ("https://query1.finance.yahoo.com/v8/finance/chart/"
               + symbol + f"?interval=1d&period1={t}&period2={t2}")
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": "Mozilla/5.0"})
            d = json.loads(urllib.request.urlopen(req, timeout=60).read())
            res = (d.get("chart") or {}).get("result") or []
            if res:
                r = res[0]
                for tt, c in zip(r.get("timestamp") or [],
                                 r["indicators"]["quote"][0]["close"]):
                    if c is None:
                        continue
                    day = datetime.fromtimestamp(tt, timezone.utc) \
                        .date().isoformat()
                    out[day] = c
        except Exception as e:
            print(f"yahoo {symbol} err {e}", file=sys.stderr)
        t = t2
        time.sleep(0.4)
    return out


def write_csv(path, rows, with_vol=True):
    # rows: {date: [o,h,l,c,(vol)]}
    with open(path, "w", newline="") as f:
        import csv
        w = csv.writer(f)
        if with_vol:
            w.writerow(["date", "open", "high", "low", "close", "volume"])
        else:
            w.writerow(["date", "close"])
        for d in sorted(rows):
            r = rows[d]
            w.writerow([d] + r)
    print(f"wrote {path} ({len(rows)} rows, "
          f"{min(rows)}..{max(rows) if rows else '-'})", file=sys.stderr)


def main():
    DATA.mkdir(parents=True, exist_ok=True)
    print("downloading full siamchart zip (~102MB)...", file=sys.stderr)
    blob = http(SIAM_FULL, timeout=600)
    print(f"zip: {len(blob)/1e6:.1f}MB", file=sys.stderr)
    # top up current-year YTD (full archive ends at last year-end)
    blob2 = http(SIAM_YEAR, timeout=300)
    rows = parse_zip(blob, WANTED, SINCE)
    rows2 = parse_zip(blob2, WANTED, "1970-01-01")
    for t in WANTED:
        rows[t].update(rows2.get(t, {}))

    for t, fn in (("MAI", "mai.csv"), ("SET", "set.csv"),
                  ("SET50", "set50.csv"), ("TDEX", "tdex-set50.csv")):
        if rows.get(t):
            write_csv(DATA / fn, rows[t])
        else:
            print(f"WARNING: no rows for {t}", file=sys.stderr)

    thb = yahoo_bars("THB=X", "2014-01-01")
    if thb:
        write_csv(DATA / "usd_thb.csv",
                  {d: [None, None, None, c] for d, c in thb.items()},
                  with_vol=False)
        # rewrite with OHLC? keep date,close like usd_eur.csv
        with open(DATA / "usd_thb.csv", "w", newline="") as f:
            import csv
            w = csv.writer(f)
            w.writerow(["date", "close"])
            for d in sorted(thb):
                w.writerow([d, thb[d]])
        print(f"usd_thb: {len(thb)} rows", file=sys.stderr)


if __name__ == "__main__":
    main()
