#!/usr/bin/env python3
"""Cross-asset chirp scan — day-of-week matched filter across all daily
series in the gold-thb-usd-causality data dir (commodities, FX, global
equity indices, crypto). Runs on tony-dell.

Statistic per series: max |t| across weekday cells (t = mean/(std/sqrt(n)),
plain — the circular-shift null calibrates for autocorrelation).
Null: B circular shifts of the return series; p = P(null max|t| >= obs).
Also reports per-cell means in bps for the two extreme cells.
"""
import pandas as pd, numpy as np, json, glob, os, sys

DATA = os.path.expanduser("~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data")
B = 500
rng = np.random.default_rng(20261220)

def load_series(path):
    df = pd.read_csv(path)
    dc = next((c for c in ["date", "datetime", "ts", "time"] if c in df.columns), None)
    if dc is None:
        df = df.reset_index(); df.columns = ["idx"] + list(df.columns)
        dc = "idx"
    df[dc] = pd.to_datetime(df[dc], unit="s" if df[dc].dtype.kind in "if" else None,
                            errors="coerce") if df[dc].dtype.kind in "if" else pd.to_datetime(df[dc], errors="coerce")
    df = df.dropna(subset=[dc]).sort_values(dc)
    # close column
    for c in ["close", "adj_close", "Close", "adj close"]:
        if c in df.columns:
            df["close"] = pd.to_numeric(df[c], errors="coerce"); break
    else:
        numcols = [c for c in df.columns if c != dc and pd.api.types.is_numeric_dtype(df[c])]
        if not numcols: return None
        df["close"] = pd.to_numeric(df[numcols[-1]], errors="coerce")
    df = df.dropna(subset=["close"])
    df = df[~df.close.duplicated(keep="last")].set_index(dc)
    px = df.close.astype(float)
    r = px.pct_change().dropna()
    if len(r) < 250: return None
    return r

def maxabs_t(rets, dow):
    """max |t| across weekday cells; also argmax cell and means."""
    best, bestc = 0.0, None
    means = {}
    for c in np.unique(dow):
        x = rets[dow == c]
        if len(x) < 30: continue
        t = x.mean() / (x.std() / np.sqrt(len(x))) if x.std() > 0 else 0.0
        means[int(c)] = round(float(x.mean() * 1e4), 2)
        if abs(t) > abs(best): best, bestc = float(t), int(c)
    return best, bestc, means

def scan(rets):
    idx = rets.index
    dow = idx.dayofweek.values  # Mon=0
    obs, cell, means = maxabs_t(rets.values, dow)
    r = rets.values
    n = len(r)
    nulls = np.empty(B)
    for b in range(B):
        s = int(rng.integers(1, n - 1))
        rs = np.roll(r, s)
        # dow labels stay aligned to dates; shifting returns vs fixed dow = placebo calendar
        t, _, _ = maxabs_t(rs, dow)
        nulls[b] = t
    p = float((nulls >= obs).mean())
    return {"max_t": round(obs, 2), "cell": cell, "p": p,
            "cell_means_bp": means, "n": n,
            "span": f"{idx[0].date()}..{idx[-1].date()}"}

def main():
    files = sorted(glob.glob(f"{DATA}/*.csv"))
    skip = ("usdt", "_1h", "intraday", "set_intraday", "jump_hazard", "predictions",
            "aligned", "benchmark", "dr80", "trended", "seam", "SEAM", "cot_",
            "fed", "dgs", "dfii", "breakeven", "gld_flows", "bot_", "fred_",
            "k-fixed", "k-treasury", "k-wpbalanced", "set-foreign", "set-investor",
            "set_market", "set_breadth", "set_constituents", "tdex-set50",
            "signal", "grid", "panel", "session", "hours")
    out = {}
    for f in files:
        base = os.path.basename(f)
        if any(s in base for s in skip):
            continue
        try:
            r = load_series(f)
        except Exception:
            continue
        if r is None: continue
        name = base[:-4]
        try:
            out[name] = scan(r)
        except Exception as e:
            out[name] = {"error": str(e)[:100]}
    dst = sys.argv[1] if len(sys.argv) > 1 else "/tmp/asset_chirp_scan.json"
    with open(dst, "w") as fh:
        json.dump(out, fh, indent=1)
    print("scanned", len(out), "series ->", dst)

if __name__ == "__main__":
    main()
