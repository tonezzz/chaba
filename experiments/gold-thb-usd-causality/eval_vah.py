#!/usr/bin/env python3
"""Walk-forward validation: long VAH-break strategy on 1h GC=F bars.

Rule (point-in-time): at each UTC day close, build 10d volume profile
(POC-expand 70% VA) from PRIOR days only. If close > VAH -> enter long
next bar open, exit 72h later (or on close < VAL, whichever first).
One position at a time; signals while in position are ignored.
Cost: 0.1% round trip.

Validation: split sample into halves by date + per-quarter breakdown.
No fitting — the rule is the one eval_structure.py measured.

Run: .venv/bin/python eval_vah.py
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).parent
DATA = ROOT / "data"
BIN = 10.0
TC = 0.001
HOLD_BARS = 72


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


def run_period(df, dates):
    """Simulate the strategy over given day list. Returns trades+equity."""
    trades = []
    pos_until = -1
    va_cache = {}
    day_idx = {d: i for i, d in enumerate(dates)}
    daily_last = {d: df.index[df["date"] == d][-1] for d in dates}

    for di, d in enumerate(dates):
        if di < 11:  # need 10 prior days for profile
            continue
        if di <= pos_until:
            continue
        va = va_cache.get(d)
        if va is None:
            prior = dates[max(0, di - 10):di]
            pb = df[df["date"].isin(prior)]
            va = value_area(pb) if len(pb) > 200 else None
            va_cache[d] = va
        if va is None:
            continue
        vah, val = va
        li = daily_last[d]
        row = df.loc[li]
        if row["close"] <= vah:
            continue
        # enter next bar open
        ei = li + 1
        if ei >= len(df):
            break
        entry = df.loc[ei, "open"]
        exit_i = min(ei + HOLD_BARS, len(df) - 1)
        # exit early if close < VAL during hold
        seg = df.iloc[ei:exit_i + 1]
        below = seg.index[seg["close"] < val]
        if len(below):
            exit_i = below[0]
        exit_p = df.loc[exit_i, "close"]
        pnl = exit_p / entry - 1 - TC
        trades.append({"date": str(d), "entry": float(entry),
                       "exit": float(exit_p), "pnl": float(pnl),
                       "held_bars": int(exit_i - ei)})
        pos_until = day_idx[d] + (exit_i - li) // 24 + 1
    return trades


def perf(trades, label, span_ret=None):
    if not trades:
        return {"label": label, "n": 0}
    pnls = np.array([t["pnl"] for t in trades])
    eq = np.cumprod(1 + pnls)
    dd = float((eq / np.maximum.accumulate(eq) - 1).min())
    out = {"label": label, "n": len(trades),
           "win": round(float((pnls > 0).mean() * 100), 1),
           "avg_pct": round(float(pnls.mean() * 100), 3),
           "total_pct": round(float((eq[-1] - 1) * 100), 1),
           "maxdd_pct": round(dd * 100, 1)}
    if span_ret is not None:
        out["bh_pct"] = round(span_ret * 100, 1)
    return out


def main():
    df = pd.read_csv(DATA / "gc_f_1h.csv")
    df["ts"] = pd.to_datetime(df["ts"], unit="s", utc=True)
    df = df.dropna(subset=["volume"]).sort_values("ts").reset_index(drop=True)
    df["date"] = df["ts"].dt.date
    dates = sorted(df["date"].unique())
    mid = len(dates) // 2

    out = {"rule": "long VAH break, 72h hold or VAL exit, TC=0.1%",
           "span": [str(dates[0]), str(dates[-1])]}

    for name, sub in (("first_half", dates[:mid]),
                      ("second_half", dates[mid:]),
                      ("full", dates)):
        # restrict df view is implicit via dates list
        trades = run_period(df, sub)
        d0 = df.index[df["date"] == sub[0]][0]
        d1 = df.index[df["date"] == sub[-1]][-1]
        bh = df.loc[d1, "close"] / df.loc[d0, "close"] - 1
        out[name] = perf(trades, name, bh)
        # quarterly consistency on full run
        if name == "full":
            q = {}
            for t in trades:
                qtr = str(t["date"])[:7]
                q.setdefault(qtr, []).append(t["pnl"])
            out["monthly"] = {m: {"n": len(v),
                                  "avg": round(np.mean(v) * 100, 2),
                                  "win": round(np.mean(np.array(v) > 0) * 100)}
                              for m, v in sorted(q.items())}

    (DATA / "vah_eval.json").write_text(json.dumps(out, indent=2))
    print(json.dumps({k: v for k, v in out.items() if k != "monthly"},
                     indent=2))
    print("\nmonthly:")
    for m, v in out.get("monthly", {}).items():
        print(f"  {m}: n={v['n']} avg={v['avg']}% win={v['win']}%")


if __name__ == "__main__":
    main()
