#!/usr/bin/env python3
"""Signal x horizon screen — which (asset, signal, horizon) cells carry
skill on daily bars. Card: market-calls-benchmark (OPS follow-on to
portfolio-morning-advice-brief).

For every asset series and every candidate signal state, measure
forward close-to-close returns at +1/+5/+20/+60 trading days. A cell
only SURVIVES if the long-side edge (mean fwd ret when signal true
minus when false) is positive in BOTH split halves AND the true-state
hit-rate exceeds 50% in both halves — the anti-curve-fit gate. All
cells are still written to the grid CSV so the full multiple-testing
surface stays on record.

Signals are all "long-when-true" states: above-SMA trend, positive
trailing momentum, RSI>50, and two composites. Horizons are trading
days. Assets include the synthetic XAU-THB cross (the actually-traded
gold expression) built from xau_usd x usd_thb on common dates.

Run: python3 research/signal_screen.py [--data DIR] [--out PREFIX]
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

ASSETS = [
    ("XAU",     "xau_usd.csv",       "close"),
    ("USDTHB",  "usd_thb.csv",       "close"),
    ("EURUSD",  "usd_eur.csv",       "close"),
    ("SET",     "set.csv",           "close"),
    ("S50",     "set50.csv",         "close"),
    ("SET100",  "set100.csv",        "close"),
    ("SETHD",   "sethd.csv",         "close"),
    ("MAI",     "mai.csv",           "close"),
    ("TDX",     "tdex-set50.csv",    "close"),
    ("K-FA",    "k-fixed-a.csv",     "nav"),
    ("K-WP",    "k-wpbalanced.csv",  "nav"),
    ("K-TR",    "k-treasury.csv",    "nav"),
    ("K-FX",    "k-fixedpro.csv",    "nav"),
]
HORIZONS = [1, 5, 20, 60]
MIN_N_HALF = 100          # min obs per half for a cell to be scored


def load(fname, col):
    df = pd.read_csv(DATA / fname, parse_dates=["date"])
    df = df.set_index("date").sort_index()
    s = pd.to_numeric(df[col], errors="coerce").dropna()
    return s[~s.index.duplicated(keep="last")]


def rsi(close, n=14):
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    rs = up / dn.replace(0, np.nan)
    return 100 - 100 / (1 + rs)


def signals(px):
    """-> DataFrame of boolean signal states indexed like px."""
    out = pd.DataFrame(index=px.index)
    sma = {w: px.rolling(w).mean() for w in (20, 50, 200)}
    for w, s in sma.items():
        out[f"px>sma{w}"] = px > s
    r = px.pct_change()
    for w in (5, 20, 63):
        out[f"mom{w}>0"] = px.pct_change(w) > 0
    out["rsi14>50"] = rsi(px) > 50
    out["t50&m20"] = (px > sma[50]) & (px.pct_change(20) > 0)
    out["t200&m63"] = (px > sma[200]) & (px.pct_change(63) > 0)
    return out


def fwd_ret(px, h):
    return px.shift(-h) / px - 1.0


def cell_stats(mask, fret, lo, hi):
    """Stats for one (signal,horizon) cell over [lo,hi) date slice."""
    sub = fret.loc[lo:hi]
    m = mask.reindex(sub.index).fillna(False)
    t, f = sub[m], sub[~m]
    t, f = t.dropna(), f.dropna()
    if len(t) < MIN_N_HALF or len(f) < MIN_N_HALF:
        return None
    return {
        "n_t": len(t), "n_f": len(f),
        "ret_t": t.mean(), "hit_t": (t > 0).mean(),
        "ret_f": f.mean(), "hit_f": (f > 0).mean(),
        "var_t": t.var(), "var_f": f.var(),
        "edge": t.mean() - f.mean(),
    }


def screen_asset(key, px):
    px = px.dropna()
    if len(px) < 300:
        return []
    sig = signals(px)
    mid = px.index[len(px.index) // 2]
    halves = [(px.index[0], mid), (mid, px.index[-1])]
    rows = []
    for h in HORIZONS:
        fret = fwd_ret(px, h)
        for sname in sig.columns:
            mask = sig[sname]
            st = [cell_stats(mask, fret, lo, hi) for lo, hi in halves]
            if any(s is None for s in st):
                continue
            a, b = st
            survive = (a["edge"] > 0 and b["edge"] > 0
                       and a["hit_t"] > 0.5 and b["hit_t"] > 0.5)
            # full-sample edge + rough t-stat. fwd returns overlap h-fold,
            # so effective n ~ n/h — deflates naive significance.
            full_t = fret[mask].dropna()
            full_f = fret[~mask].dropna()
            nt, nf = len(full_t), len(full_f)
            edge_all = full_t.mean() - full_f.mean()
            se = np.sqrt(full_t.var() / max(nt / h, 1)
                         + full_f.var() / max(nf / h, 1))
            tstat = edge_all / se if se > 0 else 0.0
            ann_edge = edge_all * (250.0 / h)   # per-period -> per-year
            rows.append({
                "asset": key, "signal": sname, "horizon": h,
                "edge_all": edge_all,
                "ret_t_all": full_t.mean(),
                "hit_t_all": (full_t > 0).mean(),
                "n_t_all": nt,
                "tstat_all": tstat,
                "ann_edge_pct": ann_edge * 100,
                "material": bool(ann_edge > 0.02),
                "edge_h1": a["edge"], "edge_h2": b["edge"],
                "hit_h1": a["hit_t"], "hit_h2": b["hit_t"],
                "survive": survive,
            })
    return rows


def main():
    global DATA
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(DATA))
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    DATA = Path(a.data)

    series = {}
    for key, fname, col in ASSETS:
        p = DATA / fname
        if not p.exists():
            print(f"  !! missing {fname}")
            continue
        try:
            series[key] = load(fname, col)
        except Exception as e:
            print(f"  !! {fname}: {e}")
    # synthetic XAU-THB cross (the traded gold expression)
    if "XAU" in series and "USDTHB" in series:
        both = pd.concat([series["XAU"], series["USDTHB"]], axis=1,
                         keys=["xau", "thb"]).dropna()
        series["XAUTHB"] = both["xau"] * both["thb"]

    all_rows = []
    for key, px in series.items():
        rows = screen_asset(key, px)
        all_rows.extend(rows)
        print(f"{key}: {len(px)} rows -> {len(rows)} cells")

    grid = pd.DataFrame(all_rows)
    out = Path(a.out) if a.out else DATA / "signal_screen_grid.csv"
    grid.to_csv(out, index=False)
    surv = grid[grid["survive"]].sort_values(
        ["asset", "horizon", "edge_all"], ascending=[True, True, False])
    strong = grid[grid["survive"] & (grid["tstat_all"] >= 2.0)
                  & grid["material"]].sort_values(
        "ann_edge_pct", ascending=False)
    print(f"\n{len(grid)} cells, {len(surv)} split-half survivors, "
          f"{len(strong)} also |t|>=2 & material -> {out}")
    print(strong[["asset", "signal", "horizon", "edge_all", "hit_t_all",
                  "tstat_all", "ann_edge_pct",
                  "edge_h1", "edge_h2"]].to_string(index=False))


if __name__ == "__main__":
    main()
