#!/usr/bin/env python3
"""Daily market-data collector for the gold/THB/USD causality lab.

Appends the latest daily bars to data/*.csv (dedupe by date, sorted).
Stdlib only — no yfinance/pandas needed.

Sources: Yahoo Finance chart API (no key required).

Series map (existing files keep their schema):
  xau_usd.csv  <- GC=F   (COMEX gold futures; original history is
                 Alpha Vantage XAU spot — seam documented in data/SEAM.md)
  usd_thb.csv  <- THB=X  (USD->THB, OHLC preserved)
  usd_eur.csv  <- 1/EURUSD=X (USD->EUR, matches AV FX_DAILY from=USD to=EUR)
  xag_usd.csv  <- SI=F   (COMEX silver futures)
  wti.csv      <- CL=F   (NYMEX WTI)
  brent.csv    <- BZ=F   (ICE Brent)

FRED macro series (fredgraph.csv — no API key, daily frequency):
  real10y.csv      <- DFII10   (10Y TIPS real yield — gold's key driver)
  nominal10y.csv   <- DGS10    (10Y nominal Treasury)
  fedfunds.csv     <- DFF      (effective federal funds rate)
  breakeven10y.csv <- T10YIE   (10Y breakeven inflation)

First run for a missing file fetches full history (range=max).
Later runs fetch the last ~40 days and append.

Usage:
    python3 collect.py            # update all series
    python3 collect.py --dry-run  # print what would be appended
"""
import csv
import json
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).parent
DATA = ROOT / "data"
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) chaba-lab-collector"}

# file -> (yahoo symbol, columns, transform)
# transform: 'close' writes date,close ; 'ohlc' writes date,open,high,low,close
#            'inv_close' writes date,close of 1/price (USD->EUR convention)
SERIES = {
    "xau_usd.csv": ("GC=F", "close", None),
    "usd_thb.csv": ("THB=X", "ohlc", None),
    "usd_eur.csv": ("EURUSD=X", "inv_close", None),
    "xag_usd.csv": ("SI=F", "close", None),
    "wti.csv": ("CL=F", "close", None),
    "brent.csv": ("BZ=F", "close", None),
    "gld.csv": ("GLD", "close", None),       # SPDR gold ETF — flow proxy
    "dxy.csv": ("DX-Y.NYB", "close", None),  # ICE dollar index
    "vix.csv": ("^VIX", "close", None),      # equity risk sentiment
    "zq.csv": ("ZQ=F", "close", None),       # fed funds futures -> policy path
    "gdx.csv": ("GDX", "close", None),       # gold miners ETF -> leverage gauge
    "spx.csv": ("^GSPC", "close", None),     # S&P 500 -> risk benchmark
    "hg.csv": ("HG=F", "close", None),       # copper -> growth proxy
}

BOOTSTRAP_DAYS = 365 * 12  # ~12y for new files (covers 2014+ aligned range)

# file -> FRED series id (fredgraph.csv, no key required)
FRED_SERIES = {
    "real10y.csv": "DFII10",
    "nominal10y.csv": "DGS10",
    "fedfunds.csv": "DFF",
    "breakeven10y.csv": "T10YIE",
    "fed_balance.csv": "WALCL",             # Fed balance sheet (weekly)
    "dgs2.csv": "DGS2",                      # 2y nominal -> 2s10s curve
    "dfii5.csv": "DFII5",                    # 5y TIPS real yield
    "t5yie.csv": "T5YIE",                    # 5y breakeven inflation
}


def _fetch_chunk(symbol, p1, p2):
    url = ("https://query1.finance.yahoo.com/v8/finance/chart/"
           + urllib.parse.quote(symbol) + "?interval=1d"
           + f"&period1={p1}&period2={p2}")
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        payload = json.load(r)
    result = payload["chart"]["result"][0]
    ts = result["timestamp"]
    q = result["indicators"]["quote"][0]
    out = {}
    for i, t in enumerate(ts):
        c = q["close"][i]
        if c is None:
            continue
        dt = datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d")
        out[dt] = {
            "o": q["open"][i], "h": q["high"][i],
            "l": q["low"][i], "c": c,
        }
    return out


def fetch_bars(symbol, days=None, since=None):
    """Return {date: {o,h,l,c}} for daily bars, or raise.

    days: lookback window in days (recent catch-up).
    since: 'YYYY-MM-DD' for deep bootstrap history — fetched in
    ~1-year chunks because Yahoo downsamples long ranges to monthly.
    """
    if since:
        p1 = int(datetime.fromisoformat(since).replace(
            tzinfo=timezone.utc).timestamp())
        p2 = int(datetime.now(timezone.utc).timestamp()) + 86400
        out = _fetch_chunk(symbol, p1, p2)
        # Yahoo downsamples very long ranges to monthly — detect and
        # retry in yearly chunks if every date is month-start.
        if out and all(d.endswith("-01") for d in out):
            out = {}
            cursor = datetime.fromisoformat(since).replace(
                tzinfo=timezone.utc)
            end = datetime.now(timezone.utc)
            while cursor < end:
                nxt = min(cursor.replace(year=cursor.year + 1), end)
                out.update(_fetch_chunk(
                    symbol, int(cursor.timestamp()),
                    int(nxt.timestamp()) + 86400))
                cursor = nxt
                time.sleep(0.3)
        return out
    p1 = int((datetime.now(timezone.utc).timestamp()) - days * 86400)
    return _fetch_chunk(symbol, p1, int(time.time()) + 86400)


def fetch_fred(series_id):
    """Return {date: value} for a FRED series via fredgraph.csv.

    Uses requests when available — FRED's CDN tarpit-drops stdlib
    urllib TLS fingerprints (connects, then stalls forever).
    """
    url = ("https://fred.stlouisfed.org/graph/fredgraph.csv?id="
           + urllib.parse.quote(series_id))
    try:
        import requests
        text = requests.get(url, headers=UA, timeout=30).text
    except ImportError:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=30) as r:
            text = r.read().decode("utf-8", "replace")
    out = {}
    for line in text.splitlines()[1:]:
        parts = line.split(",")
        if len(parts) < 2 or parts[1] in ("", "."):
            continue
        try:
            out[parts[0]] = float(parts[1])
        except ValueError:
            continue
    return out


def merge_fred(fname, dry=False):
    sid = FRED_SERIES[fname]
    path = DATA / fname
    header, existing = load_csv(path)
    last = max(existing) if existing else None
    bars = fetch_fred(sid)
    if last is not None:
        bars = {d: v for d, v in bars.items() if d > last}
    added = 0
    rows = dict(existing)
    for d in sorted(bars):
        rows[d] = [f"{bars[d]:.4f}".rstrip("0").rstrip(".")]
        added += 1
    status = "DRY " if dry else ""
    print(f"{status}{fname}: FRED {sid} last={last} fetched={len(bars)} "
          f"added={added} total={len(rows)}")
    if not dry and added:
        write_csv(path, header or ["date", "close"], rows)
    return added


def load_csv(path):
    if not path.exists():
        return {}, []
    with open(path) as f:
        rows = list(csv.reader(f))
    header, data = rows[0], rows[1:]
    return header, {r[0]: r[1:] for r in data if r}


def write_csv(path, header, rows):
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        for d in sorted(rows):
            w.writerow([d] + rows[d])


def merge_series(fname, dry=False):
    symbol, kind, _ = SERIES[fname]
    path = DATA / fname
    header, existing = load_csv(path)
    last = max(existing) if existing else None

    if last is None:
        bars = fetch_bars(symbol, since="2014-01-01")  # match aligned range
    else:
        bars = fetch_bars(symbol, days=40)  # catch-up window
    added = 0
    if kind == "close":
        want_header = ["date", "close"]
        convert = lambda b: [f"{b['c']:.6f}".rstrip("0").rstrip(".")]
    elif kind == "inv_close":
        want_header = ["date", "close"]
        convert = lambda b: [f"{1.0/b['c']:.8f}".rstrip("0").rstrip(".")]
    else:  # ohlc
        want_header = ["date", "open", "high", "low", "close"]
        convert = lambda b: [
            f"{b[k]:.6f}".rstrip("0").rstrip(".") for k in "ohlc"]

    header = header or want_header
    rows = dict(existing)
    for d, b in bars.items():
        if last and d <= last:
            continue
        rows[d] = convert(b)
        added += 1

    status = "DRY " if dry else ""
    print(f"{status}{fname}: {symbol} last={last} fetched={len(bars)} "
          f"added={added} total={len(rows)}")
    if not dry and added:
        write_csv(path, header, rows)
    return added


def main():
    dry = "--dry-run" in sys.argv
    DATA.mkdir(exist_ok=True)
    total = 0
    for fname in SERIES:
        try:
            total += merge_series(fname, dry=dry)
        except Exception as e:
            print(f"ERROR {fname}: {e}", file=sys.stderr)
    for fname in FRED_SERIES:
        try:
            total += merge_fred(fname, dry=dry)
        except Exception as e:
            print(f"ERROR {fname}: {e}", file=sys.stderr)
    print(f"{'[dry-run] ' if dry else ''}done: {total} rows added")
    return 0 if total >= 0 else 1


if __name__ == "__main__":
    sys.exit(main())
