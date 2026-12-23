#!/usr/bin/env python3
"""Fetch daily OHLC for US pilot instruments (sector ETFs + SPY) from
Yahoo chart API -> data/us_prices/<T>.csv. Same conventions as
experiments/tech-shock-events/fetch_prices.py. Resumable, 429 backoff.
Run: .venv/bin/python fetch_us_prices.py [--force]
"""
import json, os, sys, time, urllib.request, urllib.error
import pandas as pd

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "data", "us_prices")
os.makedirs(OUT, exist_ok=True)
P1, P2 = 1420070400, 1798761600  # 2015-01-01 .. 2027-01-01 UTC
TICKERS = ["SPY", "XLK", "XLE", "XLF", "XLI", "XLY", "XLP", "XLV",
           "XLB", "XLU", "XLRE", "XLC",
           # news-event-study extras (OPS-2596): gold ETF + AUD/USD fx
           "GLD", "AUDUSD=X"]

def fetch(t):
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{t}"
           f"?period1={P1}&period2={P2}&interval=1d&events=div%2Csplit")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        d = json.loads(r.read())
    res = d["chart"]["result"][0]
    ts = res["timestamp"]
    q = res["indicators"]["quote"][0]
    adj = res["indicators"].get("adjclose", [{}])[0].get("adjclose")
    df = pd.DataFrame({
        "date": pd.to_datetime(ts, unit="s", utc=True)
                .tz_convert("America/New_York").date,
        "open": q.get("open"), "high": q.get("high"), "low": q.get("low"),
        "close": q.get("close"), "volume": q.get("volume"),
        "adjclose": adj if adj else q.get("close"),
    })
    return df.dropna(subset=["close"])

def main():
    force = "--force" in sys.argv
    ok, fail = [], []
    for i, t in enumerate(TICKERS):
        path = os.path.join(OUT, t + ".csv")
        if os.path.exists(path) and not force:
            ok.append(t); continue
        for attempt in range(4):
            try:
                df = fetch(t)
                if len(df) < 50:
                    raise ValueError(f"only {len(df)} rows")
                df.to_csv(path, index=False)
                ok.append(t)
                print(f"[{i+1}/{len(TICKERS)}] {t}: {len(df)} rows "
                      f"{df.date.min()}..{df.date.max()}", flush=True)
                break
            except urllib.error.HTTPError as ex:
                if ex.code == 429 and attempt < 3:
                    time.sleep(10 * (attempt + 1)); continue
                print(f"[{i+1}/{len(TICKERS)}] {t}: HTTP {ex.code}", flush=True)
                fail.append(t); break
            except Exception as ex:
                print(f"[{i+1}/{len(TICKERS)}] {t}: {type(ex).__name__} {ex}",
                      flush=True)
                fail.append(t); break
        else:
            fail.append(t)
        time.sleep(0.35)
    print(f"DONE ok={len(ok)} fail={len(fail)} fails={fail}")

if __name__ == "__main__":
    main()
