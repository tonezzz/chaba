#!/usr/bin/env python3
"""Intraday (1h) signal x horizon screen for SET indexes — sibling of
research/signal_screen.py (daily). Runs on tony-dell where
data/set_intraday/ lives (gitignored, collector-maintained).

Universe: set/set50/set100/mai _bk_1h.csv (index bars, no survivorship
issue). Horizons in trading bars: 4 (~half session), 7 (~1 day),
35 (~1 week), 175 (~1 month). Same signals as the daily screen but
bar-scaled windows + split-half replication gate.

Run on tony-dell:
  .venv/bin/python research/signal_screen_intraday.py \
      --data experiments/gold-thb-usd-causality/data/set_intraday
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

SERIES = ["set_bk_1h", "set50_bk_1h", "set100_bk_1h", "mai_bk_1h"]
HORIZONS = [4, 7, 35, 175]          # bars ~ half-day, day, week, month
MIN_N_HALF = 200


def load(path):
    df = pd.read_csv(path)
    df["date"] = pd.to_datetime(df["ts"], unit="s", utc=True)
    return df.set_index("date")["close"].astype(float).sort_index()


def rsi(close, n=14):
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def signals(px):
    out = pd.DataFrame(index=px.index)
    sma = {w: px.rolling(w).mean() for w in (20, 50, 200)}
    for w, s in sma.items():
        out[f"px>sma{w}"] = px > s
    for w in (8, 40, 160):               # ~1d, ~1wk, ~1mo in 1h bars
        out[f"mom{w}>0"] = px.pct_change(w) > 0
    out["rsi14>50"] = rsi(px) > 50
    out["t50&m40"] = (px > sma[50]) & (px.pct_change(40) > 0)
    return out


def cell_stats(mask, fret, lo, hi):
    sub = fret.loc[lo:hi]
    m = mask.reindex(sub.index).fillna(False)
    t, f = sub[m].dropna(), sub[~m].dropna()
    if len(t) < MIN_N_HALF or len(f) < MIN_N_HALF:
        return None
    return {"edge": t.mean() - f.mean(), "hit_t": (t > 0).mean()}


def screen(key, px):
    px = px.dropna()
    if len(px) < 1000:
        return []
    sig = signals(px)
    mid = px.index[len(px.index) // 2]
    halves = [(px.index[0], mid), (mid, px.index[-1])]
    rows = []
    for h in HORIZONS:
        fret = px.shift(-h) / px - 1.0
        for sname in sig.columns:
            mask = sig[sname]
            st = [cell_stats(mask, fret, lo, hi) for lo, hi in halves]
            if any(s is None for s in st):
                continue
            a, b = st
            t, f = fret[mask].dropna(), fret[~mask].dropna()
            nt, nf = len(t), len(f)
            edge = t.mean() - f.mean()
            se = np.sqrt(t.var() / max(nt / h, 1)
                         + f.var() / max(nf / h, 1))
            tstat = edge / se if se > 0 else 0.0
            rows.append({
                "asset": key, "signal": sname, "horizon_bars": h,
                "horizon_approx": {4: "half-day", 7: "1d", 35: "1wk",
                                   175: "1mo"}[h],
                "edge_all": edge, "hit_t_all": (t > 0).mean(),
                "tstat_all": tstat,
                "ann_edge_pct": edge * (250.0 * 7.0 / h) * 100,
                "edge_h1": a["edge"], "edge_h2": b["edge"],
                "hit_h1": a["hit_t"], "hit_h2": b["hit_t"],
                "survive": bool(a["edge"] > 0 and b["edge"] > 0
                                and a["hit_t"] > 0.5 and b["hit_t"] > 0.5),
            })
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--series", default=None,
                    help="comma-separated override of SERIES "
                         "(e.g. gc_f_1h)")
    a = ap.parse_args()
    d = Path(a.data)
    series = (a.series.split(",") if a.series else SERIES)
    all_rows = []
    for name in series:
        p = d / f"{name}.csv"
        if not p.exists():
            print(f"  !! missing {p}")
            continue
        px = load(p)
        rows = screen(name.replace("_bk_1h", "").upper(), px)
        all_rows.extend(rows)
        print(f"{name}: {len(px)} bars {px.index[0].date()}.."
              f"{px.index[-1].date()} -> {len(rows)} cells")
    grid = pd.DataFrame(all_rows)
    out = Path(a.out) if a.out else d / "signal_screen_intraday_grid.csv"
    grid.to_csv(out, index=False)
    strong = grid[grid["survive"] & (grid["tstat_all"] >= 2)
                  & (grid["ann_edge_pct"] > 5)].sort_values(
        "ann_edge_pct", ascending=False)
    print(f"\n{len(grid)} cells, {int(grid['survive'].sum())} survivors, "
          f"{len(strong)} strong -> {out}")
    print(strong[["asset", "signal", "horizon_approx", "edge_all",
                  "hit_t_all", "tstat_all", "ann_edge_pct",
                  "edge_h1", "edge_h2"]].head(30).to_string(index=False))


if __name__ == "__main__":
    main()
