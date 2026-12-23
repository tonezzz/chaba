#!/usr/bin/env python3
"""Chirp intraday scan — hourly matched-filter tests on set_intraday 1h archive.
Runs on tony-dell. Tests: (1) within-day bar-lag autocorr, (2) same-hour
 day-lag coherence, (3) cross-asset hourly lead-lag vs gold legs,
 (4) open-auction / lunch-reopen conditioning.
Nulls: circular shifts that preserve day structure. Output JSON to stdout path arg.
"""
import pandas as pd, numpy as np, json, glob, os, sys

DATA = os.path.expanduser("~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data")
IDIR = os.path.join(DATA, "set_intraday")
ICT = "Asia/Bangkok"
B = 300
rng = np.random.default_rng(20261219)

def load(path):
    df = pd.read_csv(path)
    df["ts"] = pd.to_datetime(df.ts, unit="s", utc=True)
    df["ict"] = df.ts.dt.tz_convert(ICT)
    df["date"] = df.ict.dt.date
    df["hour"] = df.ict.dt.hour + df.ict.dt.minute / 60.0
    df = df.sort_values("ts").reset_index(drop=True)
    df["r"] = df.close.pct_change()
    df["bar"] = df.groupby("date").cumcount()
    return df

def idx_series():
    out = {}
    for sym in ["set_bk", "set50_bk", "set100_bk", "mai_bk", "tdex_bk"]:
        p = f"{IDIR}/{sym}_1h.csv"
        if os.path.exists(p):
            out[sym] = load(p)
    return out

def all_series():
    out = {}
    for p in sorted(glob.glob(f"{IDIR}/*_1h.csv")):
        sym = os.path.basename(p)[:-7]
        try:
            out[sym] = load(p)
        except Exception:
            pass
    return out

# ---------- Test 1: within-day bar-lag autocorrelation ----------
def t1_bar_lag(df, k):
    """pooled corr of r_t vs r_{t-k} over pairs within same date."""
    a, b = [], []
    for _, g in df.groupby("date"):
        r = g.r.values
        if len(r) > k + 2:
            a.append(r[k:]); b.append(r[:-k])
    if not a: return np.nan
    a = np.concatenate(a); b = np.concatenate(b)
    m = np.isfinite(a) & np.isfinite(b)
    if m.sum() < 50: return np.nan
    return np.corrcoef(a[m], b[m])[0, 1]

def t1_null(df, k, B=B):
    """circular shift within each day."""
    stats = []
    days = [g.r.values.copy() for _, g in df.groupby("date") if len(g) > k + 2]
    days = [d for d in days if len(d) > k + 2]
    if not days: return np.array([np.nan]), np.nan
    obs_parts_a, obs_parts_b = [], []
    for d in days:
        obs_parts_a.append(d[k:]); obs_parts_b.append(d[:-k])
    a = np.concatenate(obs_parts_a); b = np.concatenate(obs_parts_b)
    m = np.isfinite(a) & np.isfinite(b)
    obs = np.corrcoef(a[m], b[m])[0, 1] if m.sum() > 50 else np.nan
    for _ in range(B):
        aa, bb = [], []
        for d in days:
            s = rng.integers(1, len(d))
            ds = np.roll(d, s)
            aa.append(ds[k:]); bb.append(d[:-k])
        aa = np.concatenate(aa); bb = np.concatenate(bb)
        mm = np.isfinite(aa) & np.isfinite(bb)
        stats.append(np.corrcoef(aa[mm], bb[mm])[0, 1] if mm.sum() > 50 else np.nan)
    return np.array(stats), obs

# ---------- Test 2: same-hour day-lag coherence ----------
def hour_day_matrix(df):
    """returns matrix days x hours of bar returns."""
    piv = df.pivot_table(index="date", columns="hour", values="r", aggfunc="last")
    return piv.sort_index()

def t2_stat(piv):
    """max |corr| across hours of r[d,h] vs r[d+1,h]|."""
    best, besth = 0.0, None
    hours = [c for c in piv.columns if piv[c].notna().sum() > 100]
    for h in hours:
        s = piv[h].dropna()
        if len(s) < 200: continue
        x = s.values[:-1]; y = s.values[1:]
        c = np.corrcoef(x, y)[0, 1]
        if abs(c) > abs(best): best, besth = c, h
    return best, besth

def t2_null(piv, B=B):
    """shift day alignment by random offset."""
    stats = []
    cols = piv.columns
    arr = piv.values  # days x hours
    n = arr.shape[0]
    for _ in range(B):
        s = rng.integers(2, max(3, n // 4))
        rolled = np.roll(arr, s, axis=0)
        best = 0.0
        for j in range(arr.shape[1]):
            x = arr[:, j]; y = rolled[:, j]
            m = np.isfinite(x) & np.isfinite(y)
            if m.sum() < 200: continue
            c = np.corrcoef(x[m], y[m])[0, 1]
            if abs(c) > abs(best): best = c
        stats.append(best)
    return np.array(stats)

# ---------- Test 3: cross-asset hourly lead-lag ----------
def load_leg(name):
    p = f"{DATA}/{name}"
    if not os.path.exists(p): return None
    df = pd.read_csv(p)
    tc = "ts" if "ts" in df.columns else df.columns[0]
    df = df.rename(columns={tc: "ts"})
    df["ts"] = pd.to_datetime(df.ts, unit="s", utc=True)
    df["ict"] = df.ts.dt.tz_convert(ICT)
    df["hour"] = df.ict.dt.floor("h")
    df["r"] = df.close.pct_change() if "close" in df.columns else df.iloc[:, -1].pct_change()
    return df[["hour", "r"]].dropna()

def t3_scan(set_df, leg_df, lags=range(-3, 4)):
    """corr(r_set[t], r_leg[t+lag]) on shared ICT hour labels within SET session."""
    a = set_df.copy()
    a["hour"] = a.ict.dt.floor("h")
    a = a[["hour", "r"]].dropna()
    m = a.merge(leg_df, on="hour", suffixes=("_s", "_l"))
    if len(m) < 500: return {"n": len(m), "note": "thin"}
    res = {}
    for lag in lags:
        x = m.r_s.values
        y = m.r_l.shift(-lag).values  # leg leads by lag hours when lag>0? define: corr set[t] vs leg[t-lag]
        # simpler: pair set hour h with leg hour h+lag
        mm = m.copy()
        mm["leg_lag"] = mm.hour + pd.Timedelta(hours=lag)
        m2 = mm.merge(leg_df.rename(columns={"hour": "leg_lag", "r": "r_l2"}), on="leg_lag")
        if len(m2) < 300: continue
        c = np.corrcoef(m2.r_s, m2.r_l2)[0, 1]
        res[f"lag_{lag:+d}h"] = round(float(c), 4)
    return {"n": len(m), "corrs": res}

def t3_null(set_df, leg_df, lag=1, B=200):
    """null for lead-lag at given lag: circular shift leg by whole days."""
    a = set_df.copy(); a["hour"] = a.ict.dt.floor("h")
    a = a[["hour", "r"]].dropna()
    leg = leg_df.copy()
    leg["date"] = leg.hour.dt.date
    # shift leg hours by k days
    stats = []
    leg_days = sorted(leg.date.unique())
    for _ in range(B):
        k = int(rng.integers(1, len(leg_days) - 2))
        shifted = leg.date.map(lambda d: leg_days[(leg_days.index(d) + k) % len(leg_days)])
        leg2 = leg.copy(); leg2["hour"] = leg2.hour + pd.to_timedelta(
            [ (leg_days.index(d2)-leg_days.index(d1)) for d1,d2 in zip(leg.date, shifted)], unit="D")
        mm = a.merge(leg2.rename(columns={"r": "r_l"}), left_on="hour", right_on="hour")
        mm["leg_lag"] = mm.hour + pd.Timedelta(hours=lag)
        m2 = mm.merge(leg2.rename(columns={"hour": "leg_lag", "r": "r_l2"}), on="leg_lag")
        if len(m2) < 300: continue
        stats.append(np.corrcoef(m2.r_s if "r_s" in m2 else m2.r_x if "r_x" in m2 else m2.iloc[:,1], m2.r_l2)[0,1])
    return np.array(stats)

# ---------- Test 4: open-auction / lunch-reopen ----------
def t4_session_effects(df):
    """mean return by ICT hour bucket vs rest-of-day, per index."""
    df = df.copy()
    df["hr"] = df.ict.dt.hour
    out = {}
    # first bar of day (10:00 ICT typically), lunch reopen (13:00 ICT), last bar
    for name, mask_fn in [
        ("first_bar", lambda d: d.bar == 0),
        ("lunch_reopen", lambda d: (d.hr == 13) & (d.bar > 0)),
        ("last_bar", lambda d: d.bar == d.groupby("date")["bar"].transform("max")),
    ]:
        sel = df[mask_fn(df)]
        rest = df[~mask_fn(df)]
        out[name] = {
            "mean_bp": round(float(sel.r.mean() * 1e4), 2),
            "n": int(sel.r.notna().sum()),
            "rest_mean_bp": round(float(rest.r.mean() * 1e4), 2),
        }
    return out

def main():
    idx = idx_series()
    stocks = all_series()
    res = {"generated": str(pd.Timestamp.now(tz="UTC")), "B": B, "n_days": {}}

    # T1 on indexes
    res["t1_within_day_lag"] = {}
    for sym, df in idx.items():
        res["n_days"][sym] = int(df.date.nunique())
        cells = {}
        for k in range(1, 7):
            null, obs = t1_null(df, k, B=100)
            null = null[np.isfinite(null)]
            p = float((np.abs(null) >= abs(obs)).mean()) if len(null) else None
            cells[f"lag{k}"] = {"corr": round(float(obs), 4), "p": p}
        res["t1_within_day_lag"][sym] = cells

    # T1 pooled across ALL stock series at lag1 only (cheap screen)
    pooled_obs, pooled_null = [], []
    for sym, df in stocks.items():
        if sym.endswith(("_bk",)) and sym not in idx:
            null, obs = t1_null(df, 1, B=40)
            null = null[np.isfinite(null)]
            if len(null) and np.isfinite(obs):
                pooled_obs.append(obs)
                pooled_null.append(null.mean())
    if pooled_obs:
        res["t1_pooled_stocks_lag1"] = {
            "mean_corr": round(float(np.mean(pooled_obs)), 4),
            "mean_null": round(float(np.mean(pooled_null)), 4),
            "n_series": len(pooled_obs)}

    # T2 same-hour day-lag on indexes
    res["t2_same_hour_daylag"] = {}
    for sym, df in idx.items():
        piv = hour_day_matrix(df)
        obs, h = t2_stat(piv)
        null = t2_null(piv, B=B)
        null = null[np.isfinite(null)]
        p = float((np.abs(null) >= abs(obs)).mean()) if len(null) else None
        res["t2_same_hour_daylag"][sym] = {"max_corr": round(float(obs), 4),
                                           "hour": h, "p": p}

    # T3 cross-asset lead-lag: SET vs gold legs
    legs = {}
    for name in ["gc_f_1h.csv", "thb_x_1h.csv", "dxy_1h.csv"]:
        df = load_leg(name)
        if df is not None: legs[name[:-7]] = df
    res["t3_cross_asset"] = {}
    if "set_bk" in idx:
        for lname, ldf in legs.items():
            res["t3_cross_asset"][f"set_vs_{lname}"] = t3_scan(idx["set_bk"], ldf)

    # T4 session effects on indexes
    res["t4_session_effects"] = {sym: t4_session_effects(df) for sym, df in idx.items()}

    out = sys.argv[1] if len(sys.argv) > 1 else "/tmp/intraday_chirp_1h.json"
    with open(out, "w") as f:
        json.dump(res, f, indent=2)
    print("wrote", out)

if __name__ == "__main__":
    main()
