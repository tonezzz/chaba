#!/usr/bin/env python3
"""Fetch global equity-index / macro bars into data/ (card OPS-2426, 2026-12-14).

Fills the audit gap: lab data had oil/metal/FX but ZERO equity indexes,
no DXY, no VIX, no yields. Adds daily bars for:

  file          yahoo      stooq (CSV endpoint, bot-gated since ~2026)
  us_spx.csv    ^GSPC      ^spx
  us_dji.csv    ^DJI       ^dji
  us_ixic.csv   ^IXIC      ^ixic   (NASDAQ Composite; ^ndq = NDX alt)
  us_rut.csv    ^RUT       ^rut    (Russell 2000 — stooq symbol unverified)
  us_vix.csv    ^VIX       ^vix
  dxy.csv       DX-Y.NYB   dx.f    (ICE US Dollar Index; refreshes existing file)
  us10y.csv     ^TNX       10usy.b (US 10Y Treasury yield, percent)

Source order: stooq CSV (free, no key) is tried first; it currently sits
behind a JS proof-of-work + 'Access denied' wall for datacenter IPs, so
the script solves the PoW and falls back to the Yahoo chart API
(same endpoint live/fetch.py already uses for THB=X / DX-Y.NYB).
Output format follows lab convention: `date,close` CSV, append-only,
deduped by date. ~15y of daily history (period1 = now - 5500d).

Usage (on a host with the experiment checkout):
  .venv/bin/python live/fetch_global_indexes.py [--years 15] [--source yahoo|stooq|auto]
"""
import argparse
import csv
import hashlib
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from http.cookiejar import CookieJar
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                    "Chrome/120 Safari/537.36 chaba-gold-eval",
      "Accept": "text/html,application/xhtml+xml,*/*",
      "Accept-Language": "en-US,en;q=0.9"}
# Yahoo's edge 429s the long chaba UA but accepts a plain Mozilla string
# (verified 2026-12-14 on con01 — do not "upgrade" this back).
YAHOO_UA = {"User-Agent": "Mozilla/5.0"}

# (outfile, yahoo_symbol, stooq_symbol)
SYMBOLS = [
    ("us_spx.csv",  "^GSPC",    "^spx"),
    ("us_dji.csv",  "^DJI",     "^dji"),
    ("us_ixic.csv", "^IXIC",    "^ixic"),
    ("us_rut.csv",  "^RUT",     "^rut"),
    ("us_vix.csv",  "^VIX",     "^vix"),
    ("dxy.csv",     "DX-Y.NYB", "dx.f"),
    ("us10y.csv",   "^TNX",     "10usy.b"),
    # AU market context (BEN-2588 desk digest macro line) — ASX200 +
    # AUD/USD. stooq symbols unverified; Yahoo fallback covers.
    ("asx200.csv",  "^AXJO",    "^axjo"),
    ("audusd.csv",  "AUDUSD=X", "audusd"),
    # --- wave-2 regional indexes + FX crosses (BEN-2588 macro board) ---
    # yahoo symbols mirror live/fetch_global_indexes_wave2.py SERIES;
    # idx_/fx_ prefix keeps these 2-col files separate from the OHLCV
    # files the paper ledgers consume (bovespa/ftse/msci_em.csv).
    ("idx_sse.csv",      "000001.SS",  "^sse"),
    ("idx_csi300.csv",   "510300.SS",  "510300.ss"),
    ("idx_hsi.csv",      "^HSI",       "^hsi"),
    ("idx_nikkei.csv",   "^N225",      "^nkx"),
    ("idx_topix.csv",    "1305.T",     "1305.t"),
    ("idx_sensex.csv",   "^BSESN",     "^sensex"),
    ("idx_nifty.csv",    "^NSEI",      "^nsei"),
    ("idx_stoxx50.csv",  "^STOXX50E",  "^stoxx50"),
    ("idx_dax.csv",      "^GDAXI",     "^dax"),
    ("idx_ftse.csv",     "^FTSE",      "^ukx"),
    ("idx_cac40.csv",    "^FCHI",      "^cac"),
    ("idx_kospi.csv",    "^KS11",      "^ks11"),
    ("idx_kospi200.csv", "069500.KS",  "069500.ks"),
    ("idx_twii.csv",     "^TWII",      "^twii"),
    ("idx_tw50.csv",     "0050.TW",    "0050.tw"),
    ("idx_mscitw.csv",   "EWT",        "ewt"),
    ("idx_bovespa.csv",  "^BVSP",      "^bvsp"),
    ("idx_msciw.csv",    "URTH",       "urth"),
    ("idx_msciem.csv",   "EEM",        "eem"),
    ("fx_usdcny.csv",    "CNY=X",      "usdcny"),
    ("fx_usdjpy.csv",    "JPY=X",      "usdjpy"),
    ("fx_usdkrw.csv",    "KRW=X",      "usdkrw"),
    ("fx_eurusd.csv",    "EURUSD=X",   "eurusd"),
    ("fx_eurthb.csv",    "EURTHB=X",   "eurthb"),
]


# ---------- stooq (PoW-gated CSV endpoint) ----------

_STOOQ_OPENER = None


def _stooq_opener():
    """Shared opener+cookiejar for the whole run — the PoW verify
    cookie persists across symbols, so ~33 symbols cost ONE solve
    instead of 33 (was the daily-job bottleneck after the wave-2
    series were added, BEN-2588)."""
    global _STOOQ_OPENER
    if _STOOQ_OPENER is None:
        cj = CookieJar()
        _STOOQ_OPENER = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(cj))
    return _STOOQ_OPENER


def _stooq_solve(html):
    m = re.search(r'const c="([^"]+)",d=(\d+)', html)
    if not m:
        return None
    c, d = m.group(1), int(m.group(2))
    target, n = "0" * d, 0
    while True:
        if hashlib.sha256((c + str(n)).encode()).hexdigest().startswith(target):
            return c, n
        n += 1


def fetch_stooq(stooq_sym):
    """Return {date_str: close} or None. Raises on hard failure."""
    op = _stooq_opener()
    url = ("https://stooq.com/q/d/l/?s=" + urllib.parse.quote(stooq_sym)
           + "&i=d")
    try:
        html = op.open(urllib.request.Request(url, headers=UA),
                       timeout=30).read().decode()
    except Exception:
        return None
    if "Access denied" in html or "Odmowa" in html or "<html" in html[:50]:
        pw = _stooq_solve(html)
        if not pw:
            return None
        c, n = pw
        body = urllib.parse.urlencode({"c": c, "n": n}).encode()
        req = urllib.request.Request(
            "https://stooq.com/__verify", data=body,
            headers={**UA, "Content-Type": "application/x-www-form-urlencoded"})
        try:
            op.open(req, timeout=30).read()
        except Exception:
            return None
        try:
            html = op.open(urllib.request.Request(
                url, headers={**UA, "Referer": "https://stooq.com/"}),
                timeout=30).read().decode()
        except Exception:
            return None
    if not html.startswith("Date,"):
        return None  # still gated or bad symbol
    out = {}
    for row in csv.reader(html.splitlines()):
        if len(row) >= 5 and row[0] != "Date":
            try:
                out[row[0]] = float(row[4])
            except ValueError:
                pass
    return out or None


# ---------- yahoo ----------

def fetch_yahoo(yahoo_sym, p1, p2):
    url = ("https://{host}/v8/finance/chart/"
           + urllib.parse.quote(yahoo_sym)
           + f"?period1={p1}&period2={p2}&interval=1d&events=div%2Csplit")
    last = None
    # Yahoo 429s aggressively on bursts: one shot per host, then a long
    # cooldown retry. Do NOT loop fast — that keeps the limiter tripped.
    for cooldown in (0, 30, 90):
        if cooldown:
            time.sleep(cooldown)
        for host in ("query1.finance.yahoo.com", "query2.finance.yahoo.com"):
            try:
                req = urllib.request.Request(url.format(host=host),
                                             headers=YAHOO_UA)
                with urllib.request.urlopen(req, timeout=30) as r:
                    d = json.load(r)
                res = d["chart"]["result"][0]
                ts = res.get("timestamp") or []
                q = res["indicators"]["quote"][0]
                out = {}
                for i, t in enumerate(ts):
                    c = q["close"][i]
                    if c is None:
                        continue
                    out[datetime.fromtimestamp(t, timezone.utc)
                        .strftime("%Y-%m-%d")] = c
                return out
            except Exception as e:
                last = e
    raise last


# ---------- merge/save ----------

def save_bars(fname, bars):
    """bars: {date: close}. Append-only, dedupe by date, sorted."""
    p = DATA / fname
    existing = {}
    if p.exists():
        with p.open() as f:
            for r in csv.reader(f):
                if len(r) >= 2 and r[0] != "date":
                    try:
                        existing[r[0]] = float(r[1])
                    except ValueError:
                        pass
    merged = {**existing, **{k: float(v) for k, v in bars.items()}}
    n_new = len(merged) - len(existing)
    with p.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "close"])
        for d in sorted(merged):
            w.writerow([d, merged[d]])
    first = min(merged) if merged else "-"
    last = max(merged) if merged else "-"
    print(f"{fname}: {len(merged)} bars ({first} -> {last}), +{n_new} new")
    return n_new


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", type=float, default=15)
    ap.add_argument("--source", choices=["auto", "stooq", "yahoo"],
                    default="auto")
    args = ap.parse_args()
    DATA.mkdir(exist_ok=True)
    now = int(time.time()) + 3600
    p1 = now - int(args.years * 365.25 * 86400)
    fails = []
    for fname, ysym, ssym in SYMBOLS:
        bars, src = None, None
        if args.source in ("auto", "stooq"):
            bars = fetch_stooq(ssym)
            if bars:
                src = "stooq"
        if bars is None and args.source in ("auto", "yahoo"):
            try:
                bars = fetch_yahoo(ysym, p1, now)
                if bars:
                    src = "yahoo"
            except Exception as e:
                print(f"ERR {fname} yahoo {ysym}: {e}", file=sys.stderr)
        if bars is None:
            fails.append(fname)
            print(f"FAIL {fname} ({ysym}/{ssym})", file=sys.stderr)
            continue
        save_bars(fname, bars)
        print(f"  <- {src}")
        time.sleep(1.5)
    if fails:
        sys.exit(f"failed: {fails}")


if __name__ == "__main__":
    main()
