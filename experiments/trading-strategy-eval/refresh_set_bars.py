#!/usr/bin/env python3
"""Incremental refresh of the 10y SET bar panel (set_bars10y/*.csv).

For every existing CSV in the panel, fetches the last 6 months from
Yahoo chart API and merges on date (new/updated rows win). Existing
symbols only — new listings are NOT added (the tier2 universe file is
a snapshot; refresh it separately if needed).

Used by the monthly set-cheap-basket-refresh job; safe to run any time
(idempotent — re-running the same day is a no-op rewrite).

Run: python3 experiments/trading-strategy-eval/refresh_set_bars.py
"""
import concurrent.futures as cf
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timezone

import pandas as pd

BARS = os.path.expanduser("~/tmp-stock-analysis/set_bars10y")
RANGE = "6mo"
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) chaba-set-bars"}
WORKERS = 8


def fetch(sym):
    fp = os.path.join(BARS, sym + ".csv")
    url = (f"https://query2.finance.yahoo.com/v8/finance/chart/"
           f"{sym}.BK?range={RANGE}&interval=1d&events=div,split")
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers=UA)
            d = json.load(urllib.request.urlopen(req, timeout=30))
            r = d["chart"]["result"]
            if not r:
                return sym, "no-data"
            r = r[0]
            q = r["indicators"]["quote"][0]
            ts = r.get("timestamp", [])
            adj = r["indicators"].get("adjclose", [{}])[0] \
                .get("adjclose")
            new = pd.DataFrame({
                "date": [datetime.fromtimestamp(t, tz=timezone.utc)
                         .date().isoformat() for t in ts],
                "open": q["open"], "high": q["high"], "low": q["low"],
                "close": q["close"], "volume": q["volume"],
                "adj": adj if adj else q["close"]})
            new = new.dropna(subset=["close"])
            if new.empty:
                return sym, "empty"
            if os.path.exists(fp):
                old = pd.read_csv(fp)
                df = (pd.concat([old, new])
                      .drop_duplicates("date", keep="last")
                      .sort_values("date"))
            else:
                df = new
            df.to_csv(fp, index=False)
            return sym, f"ok+{len(new)}"
        except Exception as e:
            time.sleep(1.5 * (attempt + 1))
            err = str(e)[:80]
    return sym, "fail:" + err


def main():
    syms = sorted(fn[:-4] for fn in os.listdir(BARS)
                  if fn.endswith(".csv"))
    print(f"refreshing {len(syms)} symbols", file=sys.stderr)
    ok = fail = 0
    t0 = time.time()
    with cf.ThreadPoolExecutor(max_workers=WORKERS) as ex:
        for i, (sym, st) in enumerate(ex.map(fetch, syms)):
            if st.startswith("ok"):
                ok += 1
            elif st in ("no-data", "empty"):
                pass
            else:
                fail += 1
                print(f"  {sym}: {st}", file=sys.stderr)
            if (i + 1) % 200 == 0:
                print(f"{i+1}/{len(syms)} ({time.time()-t0:.0f}s)",
                      file=sys.stderr)
    print(f"done: {ok} refreshed, {fail} failed, "
          f"{time.time()-t0:.0f}s", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
