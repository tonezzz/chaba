#!/usr/bin/env python3
"""Daily-bar VAH-break validation — 12y+ GC=F daily OHLCV from Yahoo.

Same rule as eval_vah.py but daily: prior-10d volume profile ->
long next open on VAH break, exit 3d later or on close < VAL.
TC=0.1% RT. Era splits pre-2021/2021+ — the critical test of
whether the edge is regime beta or durable.

Run: .venv/bin/python eval_vah_daily.py
"""
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).parent
DATA = ROOT / "data"
BIN = 10.0
TC = 0.001
HOLD = 3          # trading days
VA_DAYS = 10
MIN_BARS = 5      # min profile bars


def fetch_daily():
    """GC=F daily OHLCV, max range, chunked yearly like collect.py."""
    sym = urllib.parse.quote("GC=F")
    p2 = int(time.time()) + 86400
    rows = {}
    cursor = pd.Timestamp("2000-01-01", tz="UTC")
    end = pd.Timestamp.now(tz="UTC")
    while cursor < end:
        nxt = min(cursor + pd.DateOffset(years=1), end)
        url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}"
               f"?period1={int(cursor.timestamp())}"
               f"&period2={int(nxt.timestamp()) + 86400}&interval=1d")
        req = urllib.request.Request(
            url, headers={"User-Agent": "Mozilla/5.0 chaba-lab"})
        with urllib.request.urlopen(req, timeout=30) as r:
            d = json.loads(r.read())
        res = d["chart"]["result"][0]
        ts = res.get("timestamp") or []
        q = res["indicators"]["quote"][0]
        for i, t in enumerate(ts):
            c = q["close"][i]
            if c is None:
                continue
            rows[t] = {
                "open": q["open"][i] or c, "high": q["high"][i] or c,
                "low": q["low"][i] or c, "close": c,
                "volume": q["volume"][i] or 0}
        cursor = nxt
        time.sleep(0.3)
    df = pd.DataFrame.from_dict(rows, orient="index")
    df.index = pd.to_datetime(df.index, unit="s", utc=True)
    df.index.name = "date"
    return df.sort_index()


def value_area(bars):
    hist = {}
    for _, r in bars.iterrows():
        tp = (r["high"] + r["low"] + r["close"]) / 3
        b = int(tp // BIN) * BIN
        hist[b] = hist.get(b, 0.0) + r["volume"]
    if not hist:
        return None
    total = sum(hist.values())
    poc = max(hist, key=hist.get)
    need, lo, hi, acc = total * 0.70, poc, poc, hist[poc]
    keys = sorted(hist)
    while acc < need and (lo > keys[0] or hi < keys[-1]):
        lv = hist.get(lo - BIN, 0) if lo - BIN >= keys[0] else -1
        hv = hist.get(hi + BIN, 0) if hi + BIN <= keys[-1] else -1
        if hv >= lv:
            hi += BIN; acc += max(hv, 0)
        else:
            lo -= BIN; acc += max(lv, 0)
    return hi + BIN, lo


def perf(trades, bh=None):
    if not trades:
        return {"n": 0}
    pnls = np.array([t["pnl"] for t in trades])
    eq = np.cumprod(1 + pnls)
    dd = float((eq / np.maximum.accumulate(eq) - 1).min())
    out = {"n": len(trades),
           "win": round(float((pnls > 0).mean() * 100), 1),
           "avg_pct": round(float(pnls.mean() * 100), 3),
           "total_pct": round(float((eq[-1] - 1) * 100), 1),
           "maxdd_pct": round(dd * 100, 1)}
    if bh is not None:
        out["bh_pct"] = round(bh * 100, 1)
    return out


def run(df):
    # position-aware pass
    closes = df['close'].values
    opens = df['open'].values
    n = len(df)
    trades2, in_pos, last_exit = [], False, -1
    for i in range(VA_DAYS, n - HOLD - 1):
        if in_pos and i <= last_exit:
            continue
        in_pos = False
        va = value_area(df.iloc[i - VA_DAYS:i])
        if va is None or closes[i] <= va[0]:
            continue
        vah, val = va
        entry = opens[i + 1]
        exit_i = min(i + 1 + HOLD, n - 1)
        for j in range(i + 1, exit_i + 1):
            if closes[j] < val:
                exit_i = j
                break
        pnl = closes[exit_i] / entry - 1 - TC
        trades2.append({"date": str(df.index[i].date()),
                        "pnl": float(pnl), "exit_i": exit_i})
        in_pos, last_exit = True, exit_i
    return trades2


def main():
    cache = DATA / "gc_f_daily_ohlcv.csv"
    if cache.exists():
        df = pd.read_csv(cache, parse_dates=["date"], index_col="date")
    else:
        df = fetch_daily()
        df.to_csv(cache)
    df.index = pd.DatetimeIndex(df.index).tz_localize(None)
    print(f"daily bars: {len(df)}  {df.index[0].date()}..{df.index[-1].date()}")

    trades = run(df)
    out = {"rule": "long VAH break (10d profile), 3d hold or VAL exit, TC=0.1%",
           "span": [str(df.index[0].date()), str(df.index[-1].date())]}

    n = len(df)
    mid_i = n // 2
    split_date = df.index[mid_i]
    eras = {"pre-2021": df.index < "2021-01-01",
            "2021+": df.index >= "2021-01-01"}

    # full + era subsets via trade date
    def subset(mask_fn):
        return [t for t in trades
                if mask_fn(pd.Timestamp(t["date"]))]

    out["full"] = perf(trades, df["close"].iloc[-1] / df["close"].iloc[0] - 1)
    for name, fn in (("pre-2021", lambda d: d < pd.Timestamp("2021-01-01")),
                     ("2021+", lambda d: d >= pd.Timestamp("2021-01-01"))):
        sub = subset(fn)
        # buy-hold over same era
        era_df = df[fn(df.index)]
        bh = (era_df["close"].iloc[-1] / era_df["close"].iloc[0] - 1
              if len(era_df) > 1 else None)
        out[name] = perf(sub, bh)

    # yearly breakdown
    yr = {}
    for t in trades:
        y = t["date"][:4]
        yr.setdefault(y, []).append(t["pnl"])
    out["yearly"] = {y: {"n": len(v), "avg": round(np.mean(v) * 100, 2),
                         "win": round(np.mean(np.array(v) > 0) * 100)}
                     for y, v in sorted(yr.items())}

    (DATA / "vah_daily_eval.json").write_text(json.dumps(out, indent=2))
    print(json.dumps({k: v for k, v in out.items() if k != "yearly"},
                     indent=2))
    print("\nyearly:")
    for y, v in out["yearly"].items():
        print(f"  {y}: n={v['n']} avg={v['avg']}% win={v['win']}%")


if __name__ == "__main__":
    main()
