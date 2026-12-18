#!/usr/bin/env python3
"""Fetch daily OHLC (adjclose) for incident-matcher US tickers from Yahoo.

Universe = tech-shock catalog tickers + SPY + Select Sector SPDRs used by
experiments/fdi-sector-impact/sector_map.yml `us:` block. Caches to
data/us_prices/<T>.csv (gitignored). Resumable; polite pacing.

Run: python3 fetch_us_prices.py [--force]
"""
import json, os, sys, time, urllib.request, urllib.error
import pandas as pd

ROOT = os.path.dirname(os.path.abspath(__file__))
TS_CAT = os.path.join(ROOT, "..", "tech-shock-events", "catalog", "events.jsonl")
OUT = os.path.join(ROOT, "data", "us_prices")
os.makedirs(OUT, exist_ok=True)

P1, P2 = 1420070400, 1798761600  # 2015-01-01 .. 2027-01-01 UTC
SECTOR_ETFS = ["SPY", "XLK", "XLE", "XLF", "XLI", "XLY", "XLP", "XLV",
               "XLB", "XLU", "XLRE", "XLC"]
TICKER_ALIAS = {"HSI": "0660.HK"}  # tech-shock fetch_prices.py convention


def tickers():
    ts = set(SECTOR_ETFS)
    for line in open(TS_CAT):
        line = line.strip()
        if not line:
            continue
        e = json.loads(line)
        if e.get("announcer_ticker"):
            ts.add(e["announcer_ticker"])
        for c in e.get("affected_companies", []):
            if c.get("ticker"):
                ts.add(c["ticker"])
    return sorted(ts)


def canon(t):
    return TICKER_ALIAS.get(t, t)


def fetch(t):
    t = canon(t)
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{t}"
           f"?period1={P1}&period2={P2}&interval=1d&events=div%2Csplit")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        d = json.load(r)
    res = d["chart"]["result"][0]
    ts = res["timestamp"]
    q = res["indicators"]["quote"][0]
    adj = res["indicators"].get("adjclose", [{}])[0].get("adjclose", q["close"])
    df = pd.DataFrame({
        "date": pd.to_datetime(ts, unit="s", utc=True).tz_convert(None).normalize(),
        "open": q["open"], "high": q["high"], "low": q["low"],
        "close": q["close"], "adjclose": adj,
        "volume": q["volume"],
    }).dropna(subset=["adjclose"]).reset_index(drop=True)
    return df


def main():
    force = "--force" in sys.argv
    ts = tickers()
    print(f"{len(ts)} tickers")
    ok = fail = skip = 0
    for i, t in enumerate(ts):
        path = os.path.join(OUT, canon(t).replace("^", "_") + ".csv")
        if os.path.exists(path) and not force:
            skip += 1
            continue
        for attempt in range(4):
            try:
                df = fetch(t)
                if len(df) < 100:
                    raise ValueError(f"only {len(df)} rows")
                df.to_csv(path, index=False)
                ok += 1
                break
            except urllib.error.HTTPError as ex:
                if ex.code == 429:
                    time.sleep(30 * (attempt + 1))
                else:
                    print(f"{t}: HTTP {ex.code}")
                    fail += 1
                    break
            except Exception as ex:
                if attempt == 3:
                    print(f"{t}: {ex}")
                    fail += 1
                else:
                    time.sleep(5 * (attempt + 1))
        if (i + 1) % 20 == 0:
            print(f"{i+1}/{len(ts)} ok={ok} fail={fail} skip={skip}", flush=True)
        time.sleep(0.4)
    print(f"DONE ok={ok} fail={fail} skip={skip}")


if __name__ == "__main__":
    main()
