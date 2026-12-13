#!/usr/bin/env python3
"""Phase C: market-structure signals on 1h GC=F bars (~2y, has volume).

Diagnostics, not strategies — sampled once per UTC day (21:00 UTC bar)
so observations don't overlap:

  vol_spike   — day volume > 1.5x median(prior 20d) -> next-day |ret|,
                signed ret, range (does volume predict vol/direction?)
  vwap_dev    — |close/24h-VWAP - 1| buckets -> P(revert to VWAP
                within 24h), mean reversion distance, adverse exc.
  va_break    — close vs prior-10d value area (POC expand) ->
                next-3d follow-through when breaking VAH/VAL

Run: .venv/bin/python eval_structure.py
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).parent.parent
DATA = ROOT / "data"
BIN = 10.0


def load():
    df = pd.read_csv(DATA / "gc_f_1h.csv")
    df["ts"] = pd.to_datetime(df["ts"], unit="s", utc=True)
    return df.dropna(subset=["volume"]).sort_values("ts").reset_index(drop=True)


def value_area(hist_bars, lookback_days=10):
    """POC-expand 70% value area over trailing bars (typical price)."""
    hist = {}
    for _, r in hist_bars.iterrows():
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
    return hi + BIN, lo   # vah, val


def main():
    df = load()
    tp = (df["high"] + df["low"] + df["close"]) / 3
    pv = (tp * df["volume"]).rolling(24, min_periods=12).sum()
    vv = df["volume"].rolling(24, min_periods=12).sum()
    df["vwap"] = pv / vv
    df["date"] = df["ts"].dt.date
    df["dvol"] = df.groupby("date")["volume"].transform("sum")

    # daily sample rows: last bar of each UTC day
    daily = df.groupby("date").tail(1).reset_index(drop=True)
    dates = sorted(daily["date"].unique())
    dvol_med = daily["dvol"].rolling(20, min_periods=10).median()
    daily["dvol_x"] = daily["dvol"] / dvol_med

    out = {"n_days": len(daily)}

    # ---------- vol_spike ----------
    spikes = daily[daily["dvol_x"] > 1.5]
    norm = daily[(daily["dvol_x"] <= 1.5) & daily["dvol_x"].notna()]
    def fwd_stats(sub, days=1):
        rets, rngs = [], []
        for _, r in sub.iterrows():
            i = df.index[df["ts"] == r["ts"]][0]
            fut = df.iloc[i + 1: i + 1 + days * 24]
            if len(fut) < days * 20:
                continue
            base = r["close"]
            rets.append(fut["close"].iloc[-1] / base - 1)
            rngs.append((fut["high"].max() - fut["low"].min()) / base)
        return {"n": len(rets),
                "avg_ret": round(np.mean(rets) * 100, 3) if rets else None,
                "avg_abs": round(np.mean(np.abs(rets)) * 100, 3) if rets else None,
                "avg_range": round(np.mean(rngs) * 100, 3) if rngs else None}
    out["vol_spike"] = {"spike": fwd_stats(spikes),
                        "normal": fwd_stats(norm)}

    # ---------- vwap_dev ----------
    dev = (daily["close"] / daily["vwap"] - 1).abs()
    buckets = {}
    for lo, hi, name in [(0, .003, "<0.3%"), (.003, .01, "0.3-1%"),
                         (.01, .02, "1-2%"), (.02, 9, ">2%")]:
        sub = daily[(dev >= lo) & (dev < hi)]
        if len(sub) < 10:
            continue
        reverts, fwds = [], []
        for _, r in sub.iterrows():
            i = df.index[df["ts"] == r["ts"]][0]
            fut = df.iloc[i + 1: i + 25]
            if len(fut) < 20:
                continue
            v = r["vwap"]
            hit = ((fut["low"] <= v) if r["close"] > v
                   else (fut["high"] >= v))
            reverts.append(bool(hit.any()))
            fwds.append(fut["close"].iloc[-1] / r["close"] - 1)
        buckets[name] = {
            "n": len(reverts),
            "revert_24h": round(np.mean(reverts) * 100, 1),
            "fwd24_avg": round(np.mean(fwds) * 100, 3),
            "fwd24_abs": round(np.mean(np.abs(fwds)) * 100, 3)}
    out["vwap_dev"] = buckets

    # ---------- va_break ----------
    breaks = []
    va_hist = {}
    for d in dates:
        day_bars = df[df["date"] == d]
        if d not in va_hist:
            # build profile from prior 10 days only
            prior_dates = [x for x in dates if x < d][-10:]
            pb = df[df["date"].isin(prior_dates)]
            va_hist[d] = value_area(pb) if len(pb) > 200 else None
        va = va_hist[d]
        if va is None or day_bars.empty:
            continue
        vah, val = va
        last = day_bars.iloc[-1]
        if last["close"] > vah or last["close"] < val:
            direction = 1 if last["close"] > vah else -1
            breaks.append({"date": str(d), "dir": direction,
                           "close": last["close"]})
    # forward 3d for breaks vs all-days baseline
    fwd_b, fwd_all = [], []
    for _, r in daily.iterrows():
        i = df.index[df["ts"] == r["ts"]][0]
        fut = df.iloc[i + 1: i + 73]
        if len(fut) < 60:
            continue
        fwd_all.append(fut["close"].iloc[-1] / r["close"] - 1)
    bmap = {b["date"]: b["dir"] for b in breaks}
    fwd_long, fwd_short = [], []
    for _, r in daily.iterrows():
        d = str(r["date"])
        if d not in bmap:
            continue
        i = df.index[df["ts"] == r["ts"]][0]
        fut = df.iloc[i + 1: i + 73]
        if len(fut) < 60:
            continue
        ret = fut["close"].iloc[-1] / r["close"] - 1
        fwd_b.append(bmap[d] * ret)
        (fwd_long if bmap[d] == 1 else fwd_short).append(
            bmap[d] * ret)
    def s_(x):
        return {"n": len(x),
                "avg": round(np.mean(x) * 100, 3) if x else None,
                "win": round(np.mean(np.array(x) > 0) * 100, 1) if x else None}
    out["va_break"] = {
        "n_breaks": len(breaks),
        "fwd3d_dir": s_(fwd_b),
        "long_VAH": s_(fwd_long),
        "short_VAL": s_(fwd_short),
        "fwd3d_abs_avg": round(np.mean(np.abs(fwd_b)) * 100, 3) if fwd_b else None,
        "baseline_abs_avg": round(np.mean(np.abs(fwd_all)) * 100, 3)}

    (DATA / "structure_eval.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
