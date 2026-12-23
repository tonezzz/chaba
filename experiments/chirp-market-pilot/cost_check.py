"""Cost/reality check for the overnight-weekday anomaly (OPS-2748 input).

Two parts:
  A) Tue-overnight backtest on daily set.csv: long at Monday close,
     exit Tuesday open (the +19-21bps window). Stats net of round-trip
     cost grid; hit rate; per-year stability; vs buy&hold.
  B) Effective-spread estimate via Corwin-Schultz on 5m OHLC bars
     (data/intraday/, pulled from tony-dell set_intraday) — liquid SET
     stocks as tradable proxies; split first-hour vs rest-of-day.

Run:
    experiments/gold-thb-usd-causality/.venv/bin/python \
        experiments/chirp-market-pilot/cost_check.py
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT.parent / "gold-thb-usd-causality" / "data"
INTRA = ROOT / "data" / "intraday"
OUT = ROOT / "out"


def tstat(x):
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    return x.mean() / (x.std(ddof=1) / np.sqrt(len(x))) if len(x) > 2 else np.nan


# ---------------------------------------------------------------- A. backtest
def tue_overnight():
    df = pd.read_csv(DATA / "set.csv", parse_dates=["date"])
    df = df.set_index("date").sort_index()
    # overnight return landing on day t: open_t / close_{t-1}
    df["on_ret"] = np.log(df["open"] / df["close"].shift(1))
    df["dow"] = df.index.day_of_week  # 1=Tuesday target
    tue = df[df.dow == 1].dropna(subset=["on_ret"])

    results = {}
    for label, sub in [("full", tue), ("2020plus", tue[tue.index >= "2020-01-01"])]:
        r = sub["on_ret"].values * 1e4  # bps
        row = {"n": int(len(r)), "mean_bps": round(float(r.mean()), 1),
               "median_bps": round(float(np.median(r)), 1),
               "hit_rate": round(float((r > 0).mean()), 3),
               "t": round(float(tstat(r)), 2),
               "worst_bps": round(float(r.min()), 0),
               "best_bps": round(float(r.max()), 0)}
        # net of round-trip cost (bps) — one trade per week
        for c in (0, 10, 20, 30, 50):
            row[f"net_{c}bps_mean"] = round(float((r - c).mean()), 1)
            row[f"net_{c}bps_t"] = round(float(tstat(r - c)), 2)
        # per-year means (2020+)
        if label == "2020plus":
            yr = sub.groupby(sub.index.year)["on_ret"].mean() * 1e4
            row["per_year_mean_bps"] = {int(k): round(float(v), 1)
                                        for k, v in yr.items()}
        results[label] = row

    # benchmark: all-days overnight mean for context
    allon = df.dropna(subset=["on_ret"])
    results["context_all_overnight"] = {
        "mean_bps": round(float(allon.on_ret.mean() * 1e4), 1),
        "t": round(float(tstat(allon.on_ret.values * 1e4)), 2),
        "n": int(len(allon))}
    # and: Tuesday overnight vs other weekdays' overnight (is Tue special?)
    by = df.dropna(subset=["on_ret"]).groupby("dow")["on_ret"].agg(
        ["mean", "count"])
    results["overnight_by_dow_bps"] = {
        int(d): round(float(v["mean"]) * 1e4, 1) for d, v in by.iterrows()}
    return results


# ---------------------------------------------------------------- B. spreads
def corwin_schultz(df):
    """df: ts,open,high,low,close. Returns median effective spread (bps)."""
    h, l = df["high"].values, df["low"].values
    k = len(df)
    if k < 3:
        return np.nan, np.nan
    ln_hl1 = np.log(h[:-1] / l[:-1]) ** 2
    ln_hl2 = np.log(h[1:] / l[1:]) ** 2
    beta = ln_hl1 + ln_hl2
    hi = np.maximum(h[:-1], h[1:])
    lo = np.minimum(l[:-1], l[1:])
    gamma = np.log(hi / lo) ** 2
    alpha = (np.sqrt(2 * beta) - np.sqrt(beta)) / 3.0 - np.sqrt(gamma / 2.0)
    alpha = np.clip(alpha, -50, 50)
    spread = 2 * (np.exp(alpha) - 1) / (1 + np.exp(alpha))
    spread_bps = spread * 1e4
    # open-window proxy: first bar of each pair in 09:30-10:30 ICT
    ts = pd.to_datetime(df["ts"], unit="s", utc=True)
    minutes = ((ts.dt.hour * 60 + ts.dt.minute).values - 7 * 60) % (24 * 60)
    open_mask = (minutes[:-1] >= 9 * 60 + 30) & (minutes[:-1] < 10 * 60 + 30)
    ok = np.isfinite(spread_bps) & (spread_bps >= 0)
    allv = spread_bps[ok]
    openv = spread_bps[ok & open_mask]
    if len(allv) == 0:
        return np.nan, np.nan
    return (float(np.median(allv)),
            float(np.median(openv)) if len(openv) else np.nan)


def spreads():
    out = {}
    for f in sorted(INTRA.glob("*_5m.csv")):
        name = f.stem.replace("_5m", "")
        df = pd.read_csv(f)
        all_med, open_med = corwin_schultz(df)
        out[name] = {"median_spread_bps": round(all_med, 1) if all_med == all_med else None,
                     "open_window_spread_bps": round(open_med, 1) if open_med == open_med else None,
                     "bars": int(len(df))}
    return out


def main():
    report = {"A_tue_overnight": tue_overnight(), "B_spreads": spreads()}
    (OUT / "cost_check_results.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
