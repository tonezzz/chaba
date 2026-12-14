#!/usr/bin/env python3
"""Screen robustness pass — three tests on top of signal_screen.py:

1. COSTS: each signal becomes a daily position strategy
   (pos_t = signal_{t-1}, earn close-to-close ret). Net returns
   subtract per-side cost x |turnover|. Per-asset-class cost table.
2. STABILITY: split-half survivors get a 5-chunk chronological
   edge-consistency test (fraction of chunks with edge>0, min edge).
3. ENSEMBLE: for SET-family assets, composite signals = count of
   surviving member signals >= k, scored like normal cells.

Run: python3 research/screen_robust.py --data DIR --out PREFIX
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

import signal_screen as base

# per-side cost in bps by asset class
COST_BPS = {
    "index": 15,     # SET ETF/futures-like
    "fx": 8,         # spot FX
    "gold": 8,       # GC=F / gold ETF proxy
    "fund": 50,      # mutual-fund NAV round trip is punitive
}
ASSET_CLASS = {
    "XAU": "gold", "XAUTHB": "gold", "USDTHB": "fx", "EURUSD": "fx",
    "SET": "index", "S50": "index", "SET100": "index", "SETHD": "index",
    "MAI": "index", "TDX": "index",
    "K-FA": "fund", "K-WP": "fund", "K-TR": "fund", "K-FX": "fund",
}
CHUNKS = 5


def asset_class(key):
    return ASSET_CLASS.get(key, "index")


def daily_strategy(px, mask, cost_bps):
    """pos_t = mask_{t-1}; daily ret; turnover cost. -> (gross, net) Series."""
    r = px.pct_change()
    pos = mask.astype(float).shift(1).fillna(0.0)
    gross = pos * r
    turnover = pos.diff().abs().fillna(0.0)
    # entering/exiting pays one side each way
    net = gross - (turnover * cost_bps / 1e4)
    return gross.dropna(), net.dropna()


def perf(s, periods_per_year=250):
    if len(s) < 50 or s.std() == 0:
        return {}
    eq = (1 + s).cumprod()
    yrs = len(s) / periods_per_year
    cagr = eq.iloc[-1] ** (1 / yrs) - 1 if eq.iloc[-1] > 0 else -1
    dd = (eq / eq.cummax() - 1).min()
    return {"mean_bp": s.mean() * 1e4, "sharpe": s.mean() / s.std()
            * np.sqrt(periods_per_year), "cagr": cagr, "maxdd": dd}


def chunk_edges(mask, fret, n=CHUNKS):
    """edge (ret_t - ret_f) per chronological chunk."""
    idx = fret.dropna().index
    edges = []
    bounds = np.array_split(idx, n)
    for chunk in bounds:
        if len(chunk) < 50:
            edges.append(np.nan)
            continue
        lo, hi = chunk[0], chunk[-1]
        sub = fret.loc[lo:hi]
        m = mask.reindex(sub.index).fillna(False)
        t, f = sub[m].dropna(), sub[~m].dropna()
        if len(t) < 30 or len(f) < 30:
            edges.append(np.nan)
            continue
        edges.append(t.mean() - f.mean())
    return edges


def stability_row(key, sname, h, mask, fret):
    edges = chunk_edges(mask, fret)
    e = np.array(edges, dtype=float)
    valid = e[~np.isnan(e)]
    return {
        "asset": key, "signal": sname, "horizon": h,
        "chunk_edges": "|".join(f"{x*1e4:+.0f}" for x in e),
        "frac_pos": float((valid > 0).mean()) if len(valid) else np.nan,
        "min_edge_bp": float(np.nanmin(e) * 1e4) if len(valid) else np.nan,
        "med_edge_bp": float(np.nanmedian(e) * 1e4)
        if len(valid) else np.nan,
    }


def ensemble_signals(sig_df, member_names, ks=(2, 3)):
    """count>=k composites over the given member signals."""
    mem = sig_df[member_names]
    cnt = mem.sum(axis=1)
    out = {}
    for k in ks:
        if k <= len(member_names):
            out[f"ens>={k}"] = cnt >= k
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--screen-grid", required=True,
                    help="daily grid CSV from signal_screen.py")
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

    # survivors from the first-pass grid (split-half AND |t|>=2 AND material)
    grid = pd.read_csv(a.screen_grid)
    surv = grid[grid["survive"] & (grid["tstat_all"] >= 2.0)
               & grid["material"]]
    print(f"{len(surv)} strong survivor cells from first pass")

    cost_rows, stab_rows, ens_rows = [], [], []
    for key, px in series.items():
        px = px.dropna()
        if len(px) < 300:
            continue
        sig = base.signals(px)
        cls = asset_class(key)
        cb = COST_BPS[cls]
        cells = surv[surv["asset"] == key]

        # --- 1+2: cost + stability for each surviving cell ---
        for _, row in cells.iterrows():
            sname, h = row["signal"], int(row["horizon"])
            if sname not in sig.columns:
                continue
            mask = sig[sname]
            fret = base.fwd_ret(px, h)
            g, n = daily_strategy(px, mask, cb)
            pg, pn = perf(g), perf(n)
            cost_rows.append({
                "asset": key, "signal": sname, "horizon": h,
                "cost_bps_side": cb, "cls": cls,
                "gross_mean_bp": pg.get("mean_bp", np.nan),
                "net_mean_bp": pn.get("mean_bp", np.nan),
                "gross_sharpe": pg.get("sharpe", np.nan),
                "net_sharpe": pn.get("sharpe", np.nan),
                "net_cagr": pn.get("cagr", np.nan),
                "net_maxdd": pn.get("maxdd", np.nan),
                "gross_cagr": pg.get("cagr", np.nan),
            })
            stab_rows.append(stability_row(key, sname, h, mask, fret))

        # --- 3: ensemble on SET-family assets ---
        if key in ("SET", "S50", "SET100", "MAI", "SETHD", "TDX"):
            # members = signals that survived on THIS asset at any h
            members = sorted(cells["signal"].unique())
            members = [m for m in members if m in sig.columns]
            if len(members) >= 2:
                ens = ensemble_signals(sig, members)
                for ename, emask in ens.items():
                    for h in (1, 5, 20):
                        fret = base.fwd_ret(px, h)
                        full = fret[emask].dropna()
                        un = fret.dropna()
                        if len(full) < 100:
                            continue
                        edge = full.mean() - un.mean()
                        ann = edge * (250.0 / h)
                        nt = len(full)
                        se = np.sqrt(full.var() / max(nt / h, 1)
                                     + un.var() / max(len(un) / h, 1))
                        tstat = edge / se if se > 0 else 0.0
                        # net via daily strategy
                        g, n = daily_strategy(px, emask, cb)
                        pn = perf(n)
                        ens_rows.append({
                            "asset": key, "signal": ename,
                            "members": "|".join(members),
                            "horizon": h, "n": nt,
                            "edge": edge, "hit": (full > 0).mean(),
                            "tstat": tstat, "ann_edge_pct": ann * 100,
                            "net_sharpe": pn.get("sharpe", np.nan),
                            "net_cagr": pn.get("cagr", np.nan),
                            "net_maxdd": pn.get("maxdd", np.nan),
                        })
        print(f"{key}: {len(cells)} survivor cells processed")

    cdf = pd.DataFrame(cost_rows)
    sdf = pd.DataFrame(stab_rows)
    edf = pd.DataFrame(ens_rows)
    stem = Path(a.out)
    cdf.to_csv(f"{stem}-costs.csv", index=False)
    sdf.to_csv(f"{stem}-stability.csv", index=False)
    edf.to_csv(f"{stem}-ensemble.csv", index=False)

    print(f"\n=== COSTS: net sharpe > 0.5 cells ===")
    good = cdf[cdf["net_sharpe"] > 0.5].sort_values(
        "net_sharpe", ascending=False)
    print(good[["asset", "signal", "horizon", "gross_sharpe",
                "net_sharpe", "net_cagr", "net_maxdd"]]
          .head(25).to_string(index=False))
    print(f"({len(good)}/{len(cdf)} cells net-sharpe>0.5)")

    print(f"\n=== STABILITY: frac_pos >= 0.8 among survivors ===")
    st = sdf[(sdf["frac_pos"] >= 0.8) & (sdf["min_edge_bp"] > 0)]
    print(st[["asset", "signal", "horizon", "frac_pos",
              "min_edge_bp", "med_edge_bp"]]
          .sort_values("min_edge_bp", ascending=False)
          .head(25).to_string(index=False))
    print(f"({len(st)}/{len(sdf)} cells stable-positive in >=80% chunks)")

    print(f"\n=== ENSEMBLE: |t|>=2 & ann_edge>2% ===")
    en = edf[(edf["tstat"].abs() >= 2) & (edf["ann_edge_pct"] > 2)]
    print(en[["asset", "signal", "horizon", "n", "edge", "hit",
              "tstat", "ann_edge_pct", "net_sharpe", "net_cagr"]]
          .sort_values("ann_edge_pct", ascending=False)
          .head(25).to_string(index=False))
    print(f"({len(en)}/{len(edf)} ensemble cells strong)")


if __name__ == "__main__":
    main()
