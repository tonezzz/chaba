#!/usr/bin/env python3
"""Crypto hourly chirp scan — 24/7 markets, UTC-day folds.
Data: data/crypto_intraday/*_1h.csv (~2y hourly, 8 majors).
Tests: (1) hour-of-day return/vol signature, (2) same-hour day-lag
coherence, (3) BTC-led cross-asset lead-lag + vs TradFi legs
(gc_f/thb_x/dxy 1h), (4) weekend vs weekday structure.
Nulls: rotate-within-day / day-shift circular. Run on tony-dell.
"""
import pandas as pd, numpy as np, json, glob, os, sys

BASE = os.path.expanduser("~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data")
CDIR = os.path.join(BASE, "crypto_intraday")
B = 300
rng = np.random.default_rng(20261222)

def load(path):
    df = pd.read_csv(path)
    df["ts"] = pd.to_datetime(df.ts, unit="s", utc=True)
    df = df.sort_values("ts").reset_index(drop=True)
    df["r"] = df.close.pct_change()
    df["hr"] = df.ts.dt.hour
    df["date"] = df.ts.dt.date
    df["dow"] = df.ts.dt.dayofweek
    return df

def series_map():
    out = {}
    for p in sorted(glob.glob(f"{CDIR}/*_1h.csv")):
        sym = os.path.basename(p)[:-7]
        try: out[sym] = load(p)
        except Exception: pass
    return out

def hour_fold_stat(df, col="r"):
    """max |t| across 24 UTC hours of mean col; null = rotate each day's block."""
    x = df[col].values
    hr = df.hr.values
    days = df.date.values
    obs_h = np.array([x[hr == h].mean() for h in range(24)])
    # t per hour using that hour's std
    ts = []
    for h in range(24):
        v = x[hr == h]
        v = v[np.isfinite(v)]
        ts.append(v.mean() / (v.std() / np.sqrt(len(v))) if len(v) > 100 and v.std() > 0 else 0.0)
    obs = np.max(np.abs(ts)); best_h = int(np.argmax(np.abs(ts)))
    # null: rotate each UTC day by random offset
    uniq = np.unique(days)
    groups = [np.where(days == d)[0] for d in uniq]
    groups = [g for g in groups if len(g) >= 20]
    nulls = []
    for _ in range(B):
        xr = x.copy()
        for g in groups:
            s = int(rng.integers(1, len(g)))
            xr[g] = np.roll(x[g], s)
        tn = []
        for h in range(24):
            v = xr[hr == h]
            v = v[np.isfinite(v)]
            tn.append(v.mean() / (v.std() / np.sqrt(len(v))) if len(v) > 100 and v.std() > 0 else 0.0)
        nulls.append(np.max(np.abs(tn)))
    nulls = np.array(nulls)
    return {"max_t": round(float(obs), 2), "hour_utc": best_h,
            "hour_means_bp": [round(float(obs_h[h] * 1e4), 2) for h in range(24)],
            "p": round(float((nulls >= obs).mean()), 4)}

def same_hour_daylag(df):
    """corr(r[d,h], r[d+1,h]) max over hours; null = day-block shift."""
    piv = df.pivot_table(index="date", columns="hr", values="r", aggfunc="last").sort_index()
    arr = piv.values
    n, H = arr.shape
    best, bh = 0.0, None
    for j in range(H):
        s = arr[:, j]
        m = np.isfinite(s[:-1]) & np.isfinite(s[1:])
        if m.sum() < 200: continue
        c = np.corrcoef(s[:-1][m], s[1:][m])[0, 1]
        if abs(c) > abs(best): best, bh = c, j
    nulls = []
    for _ in range(B):
        s = int(rng.integers(2, max(3, n // 3)))
        rolled = np.roll(arr, s, axis=0)
        bb = 0.0
        for j in range(H):
            x = arr[:, j]; y = rolled[:, j]
            m = np.isfinite(x) & np.isfinite(y)
            if m.sum() < 200: continue
            c = np.corrcoef(x[m], y[m])[0, 1]
            if abs(c) > abs(bb): bb = c
        nulls.append(bb)
    nulls = np.array(nulls)
    return {"max_corr": round(float(best), 4), "hour_utc": bh,
            "p": round(float((np.abs(nulls) >= abs(best)).mean()), 4)}

def weekend_stat(df):
    wk = df.dow >= 5
    a = df.r[wk].values; b = df.r[~wk].values
    a = a[np.isfinite(a)]; b = b[np.isfinite(b)]
    obs = (a.mean() - b.mean()) * 1e4
    nulls = []
    lab = df.dow.values >= 5
    for _ in range(B):
        perm = rng.permutation(lab)
        nulls.append((df.r.values[perm].mean() - df.r.values[~perm].mean()) * 1e4)
    nulls = np.array(nulls)
    return {"diff_bp": round(float(obs), 2),
            "p": round(float((np.abs(nulls) >= abs(obs)).mean()), 4)}

def leadlag(a_df, b_df, lags=range(-6, 7)):
    """corr(r_a[t], r_b[t+lag]) on shared hour labels; lag>0 = b leads a? define:
    pair a hour h with b hour h+lag -> positive lag means b later."""
    a = a_df[["ts", "r"]].dropna().rename(columns={"r": "ra"})
    b = b_df[["ts", "r"]].dropna().rename(columns={"r": "rb"})
    a["h"] = a.ts; b["h"] = b.ts
    m = a.merge(b, on="h", suffixes=("", "_b"))
    res = {}
    for lag in lags:
        bb = b.copy(); bb["h"] = bb.h + pd.Timedelta(hours=lag)
        m2 = a.merge(bb[["h", "rb"]], on="h")
        if len(m2) < 1000: continue
        res[f"{lag:+d}h"] = round(float(np.corrcoef(m2.ra, m2.rb)[0, 1]), 4)
    return res

def load_leg(name):
    p = os.path.join(BASE, name)
    if not os.path.exists(p): return None
    df = pd.read_csv(p)
    tc = "ts" if "ts" in df.columns else df.columns[0]
    df = df.rename(columns={tc: "ts"})
    df["ts"] = pd.to_datetime(df.ts, unit="s", utc=True)
    df = df.sort_values("ts")
    cc = "close" if "close" in df.columns else df.columns[-1]
    df["r"] = pd.to_numeric(df[cc], errors="coerce").pct_change()
    return df[["ts", "r"]].dropna()

def main():
    S = series_map()
    res = {"generated": str(pd.Timestamp.now(tz="UTC")), "B": B, "symbols": {}}
    for sym, df in S.items():
        res["symbols"][sym] = {
            "n_hours": int(len(df)),
            "span": f"{df.ts.iloc[0]}..{df.ts.iloc[-1]}",
            "hour_of_day": hour_fold_stat(df),
            "vol_by_hour": [round(float(df[df.hr == h].r.std() * 1e4), 1) for h in range(24)],
            "same_hour_daylag": same_hour_daylag(df),
            "weekend": weekend_stat(df),
        }
        print(sym, "done", flush=True)

    # cross-asset: BTC vs each alt + tradfi legs
    res["leadlag"] = {}
    if "btc_usd" in S:
        for sym, df in S.items():
            if sym == "btc_usd": continue
            res["leadlag"][f"btc_vs_{sym}"] = leadlag(S["btc_usd"], df)
        for leg in ["gc_f_1h.csv", "thb_x_1h.csv", "dxy_1h.csv"]:
            ldf = load_leg(leg)
            if ldf is not None:
                res["leadlag"][f"btc_vs_{leg[:-7]}"] = leadlag(S["btc_usd"], ldf)

    dst = sys.argv[1] if len(sys.argv) > 1 else "/tmp/crypto_chirp_1h.json"
    json.dump(res, open(dst, "w"), indent=1)
    print("wrote", dst)

if __name__ == "__main__":
    main()
