#!/usr/bin/env python3
"""Signal-from-MAI / execute-on-proxy variant of dual-mom.

Signals (mom6m, SMA200) computed on the MAI index itself — which IS
published daily and observable — while P&L accrues on the proxy series.
This is the realistic executable version: you can watch MAI but must
hold something tradeable.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from proxy_dualmom import load_px

COST = 0.0015
HERE = Path(__file__).resolve().parent
DATA = HERE.parents[1] / "experiments/gold-thb-usd-causality/data"


def run_mixed(sig_px, exec_px, thb, start="2015-06-01"):
    idx = sig_px.index.union(exec_px.index).sort_values()
    df = pd.DataFrame(index=idx)
    df["sig"] = sig_px.reindex(idx, method="ffill")
    df["px"] = exec_px.reindex(idx, method="ffill")
    df["sma200"] = df["sig"].rolling(200).mean()
    df["mom6m"] = df["sig"].pct_change(126)
    t = thb.reindex(idx, method="ffill")
    df["thb_mom6m"] = t.pct_change(126)
    df = df.dropna(subset=["mom6m", "thb_mom6m", "sma200", "px"])
    start_ts = pd.Timestamp(start)
    rows = []
    pos, epx, ed = "FLAT", None, None
    eq, prev = 1.0, None
    b0 = None
    for d, row in df.iterrows():
        p = float(row["px"])
        if b0 is None and d >= start_ts:
            b0 = p
        if prev is not None and pos == "LONG":
            eq *= p / prev
        if d < start_ts:
            prev = p
            continue
        if pos == "FLAT":
            if row["mom6m"] > 0 and row["thb_mom6m"] < 0:
                pos, epx, ed = "LONG", p, d
                eq *= 1 - COST
        elif float(row["sig"]) < row["sma200"]:
            eq *= 1 - COST
            pos, epx, ed = "FLAT", None, None
        if d >= start_ts:
            rows.append({"date": str(d.date()), "eq": eq,
                         "bench_eq": p / b0, "pos": pos})
        prev = p
    led = pd.DataFrame(rows)
    eqs = led["eq"].astype(float)
    daily = eqs.pct_change().dropna()
    yrs = len(led) / 252
    return {
        "window": f"{led['date'].iloc[0]}..{led['date'].iloc[-1]}",
        "total_ret_pct": round((eqs.iloc[-1] - 1) * 100, 2),
        "bench_ret_pct": round((led["bench_eq"].iloc[-1] - 1) * 100, 2),
        "cagr_pct": round((eqs.iloc[-1] ** (1 / yrs) - 1) * 100, 2),
        "sharpe": round(daily.mean() / daily.std() * np.sqrt(252), 3)
        if daily.std() else None,
        "maxdd_pct": round((eqs / eqs.cummax() - 1).min() * 100, 2),
        "pct_days_long": round((led["pos"] == "LONG").mean() * 100, 1),
    }


def main():
    thb = load_px(DATA / "usd_thb.csv")
    mai = load_px(DATA / "mai.csv")
    cands = [
        ("ew_all_199", HERE / "ew_all_index.csv"),
        ("ew_top5M_17", HERE / "ew_turnovergt5.0M_index.csv"),
        ("tw_all", HERE / "tw_all_index.csv"),
        ("tdex", DATA / "tdex-set50.csv"),
        ("bmscg", HERE / "basket" / "BMSCG.csv"),
        ("bset100", HERE / "basket" / "BSET100.csv"),
    ]
    res = {}
    for name, p in cands:
        if not p.exists():
            continue
        res[name] = run_mixed(mai, load_px(p), thb)
        print(name, res[name])
    (HERE / "mixed_signal_scorecard.json").write_text(
        __import__("json").dumps(res, indent=1))


if __name__ == "__main__":
    main()
