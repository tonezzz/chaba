#!/usr/bin/env python3
"""Regime-conditional + calendar screen — siblings of signal_screen.py.

Two questions on the same daily bars:

1. REGIME: does each (asset, signal, horizon) cell's edge concentrate
   in a trend regime? Regime = asset's own bull rule (close>SMA200 and
   SMA50>SMA200, the tech_snapshot convention). For every cell we score
   signal-true observations separately inside bull vs bear regimes:
   mean fwd ret, hit rate, edge vs same-regime unconditional mean.

2. CALENDAR: day-of-week and turn-of-month (first/last 3 trading days
   of month) as signal states at +1/+5d — the free-lunch check.

Run: python3 research/regime_calendar_screen.py --data DIR --out CSV
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

import signal_screen as base

HORIZONS = [1, 5, 20]
MIN_N = 60


def regime_mask(px):
    """bull = close>SMA200 & SMA50>SMA200 (NaN -> False)."""
    s200 = px.rolling(200).mean()
    s50 = px.rolling(50).mean()
    return ((px > s200) & (s50 > s200)).fillna(False)


def score_cell(fret, mask, regime, lo, hi):
    """signal-true stats within one regime slice."""
    sub = fret.loc[lo:hi]
    m = (mask & regime).reindex(sub.index).fillna(False)
    u = fret.loc[lo:hi].dropna()
    t = sub[m].dropna()
    if len(t) < MIN_N or len(u) < MIN_N:
        return None
    return {"n": len(t), "ret": t.mean(), "hit": (t > 0).mean(),
            "edge": t.mean() - u.mean()}


def regime_screen(key, px):
    px = px.dropna()
    if len(px) < 400:
        return []
    sig = base.signals(px)
    bull = regime_mask(px)
    bear = ~bull
    mid = px.index[len(px.index) // 2]
    halves = [(px.index[0], mid), (mid, px.index[-1])]
    rows = []
    for h in HORIZONS:
        fret = base.fwd_ret(px, h)
        for sname in sig.columns:
            mask = sig[sname]
            for rname, reg in (("bull", bull), ("bear", bear)):
                st = [score_cell(fret, mask, reg, lo, hi)
                      for lo, hi in halves]
                if any(s is None for s in st):
                    continue
                a, b = st
                sub_all = fret.dropna()
                m_all = (mask & reg).reindex(sub_all.index).fillna(False)
                t_all = sub_all[m_all]
                if not len(t_all):
                    continue
                rows.append({
                    "asset": key, "signal": sname, "horizon": h,
                    "regime": rname,
                    "ret": float(t_all.mean()),
                    "hit": float((t_all > 0).mean()),
                    "edge_vs_uncond": float(t_all.mean()
                                            - sub_all.mean()),
                    "n": int(len(t_all)),
                    "edge_h1": a["edge"], "edge_h2": b["edge"],
                    "hit_h1": a["hit"], "hit_h2": b["hit"],
                    "replicates": bool(a["edge"] > 0 and b["edge"] > 0
                                       and a["hit"] > 0.5
                                       and b["hit"] > 0.5),
                })
    return rows


def calendar_screen(key, px):
    """day-of-week + turn-of-month cells at h=1,5."""
    px = px.dropna()
    if len(px) < 400:
        return []
    idx = px.index
    s = pd.Series(range(len(idx)), index=idx)
    tom = s.groupby([idx.year, idx.month]).rank(method="first")
    # rank-from-end: values increase with time, so ascending=False
    # puts the last trading day of each month at rank 1. (The old
    # iloc[::-1] reversal produced eom==tom — silently duplicated
    # first3 stats into last3, found 2026-12-19.)
    eom = s.groupby([idx.year, idx.month]).rank(ascending=False)
    cal = {
        "dow1": idx.dayofweek == 0, "dow2": idx.dayofweek == 1,
        "dow3": idx.dayofweek == 2, "dow4": idx.dayofweek == 3,
        "dow5": idx.dayofweek == 4,
        "tom_first3": pd.Series(tom <= 3, index=idx),
        "tom_last3": pd.Series(eom <= 3, index=idx),
    }
    rows = []
    for h in (1, 5):
        fret = base.fwd_ret(px, h)
        uncond = fret.mean()
        for cname, mask in cal.items():
            mask = pd.Series(mask, index=idx) if not isinstance(
                mask, pd.Series) else mask
            t = fret[mask].dropna()
            if len(t) < MIN_N:
                continue
            mid_d = idx[len(idx) // 2]
            t1, t2 = t[t.index <= mid_d], t[t.index > mid_d]
            rows.append({
                "asset": key, "signal": f"cal:{cname}", "horizon": h,
                "regime": "-",
                "ret": float(t.mean()), "hit": float((t > 0).mean()),
                "edge_vs_uncond": float(t.mean() - uncond),
                "n": int(len(t)),
                "edge_h1": float(t1.mean() - fret.loc[:mid_d].mean()),
                "edge_h2": float(t2.mean() - fret.loc[mid_d:].mean()),
                "hit_h1": float((t1 > 0).mean()) if len(t1) else np.nan,
                "hit_h2": float((t2 > 0).mean()) if len(t2) else np.nan,
                "replicates": bool(len(t1) > 30 and len(t2) > 30
                                   and t1.mean() > fret.loc[:mid_d].mean()
                                   and t2.mean() > fret.loc[mid_d:].mean()),
            })
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    base.DATA = Path(a.data)
    series = {}
    for key, fname, col in base.ASSETS:
        p = Path(a.data) / fname
        if p.exists():
            try:
                series[key] = base.load(fname, col)
            except Exception as e:
                print(f"  !! {fname}: {e}")
    if "XAU" in series and "USDTHB" in series:
        both = pd.concat([series["XAU"], series["USDTHB"]], axis=1,
                         keys=["x", "t"], sort=True).dropna()
        series["XAUTHB"] = both["x"] * both["t"]

    rows = []
    for key, px in series.items():
        r1 = regime_screen(key, px)
        r2 = calendar_screen(key, px)
        rows.extend(r1 + r2)
        print(f"{key}: {len(px)} rows -> {len(r1)} regime + "
              f"{len(r2)} calendar cells")

    grid = pd.DataFrame(rows)
    grid.to_csv(a.out, index=False)
    rep = grid[grid["replicates"]].sort_values("edge_vs_uncond",
                                            ascending=False)
    print(f"\n{len(grid)} cells, {len(rep)} replicated-positive -> {a.out}")
    print(rep.head(30)[["asset", "signal", "horizon", "regime", "ret",
                        "hit", "edge_vs_uncond", "n"]]
          .to_string(index=False))


if __name__ == "__main__":
    main()
