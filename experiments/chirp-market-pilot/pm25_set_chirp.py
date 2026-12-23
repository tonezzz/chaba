#!/usr/bin/env python3
"""PM2.5 -> SET cross-domain chirp scan.
Daily mean PM2.5 (BKK/CNX/KK) vs SET index returns: same-day, next-day,
and session-hours-only variants. Circular-shift nulls + weekday/season
controls. Runs on tony-dell.
"""
import pandas as pd, numpy as np, json, os

GTD = os.path.expanduser("~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data")
PDATA = os.path.expanduser("~/CascadeProjects/chaba/experiments/pm25-lab/data")
B = 1000
rng = np.random.default_rng(20261222)

def load_pm25(city):
    df = pd.read_csv(f"{PDATA}/pm25-{city}-history.csv", header=None,
                     names=["ts", "pm25", "pm10", "aqi"])
    df["ts"] = pd.to_datetime(df.ts)
    df = df.set_index("ts").sort_index()
    df["pm25"] = pd.to_numeric(df.pm25, errors="coerce")
    df["pm10"] = pd.to_numeric(df.pm10, errors="coerce")
    df = df.dropna(subset=["pm25"])
    return df

def load_set():
    df = pd.read_csv(f"{GTD}/set.csv")
    df.columns = [c.strip().lower() for c in df.columns]
    dc = "date" if "date" in df.columns else df.columns[0]
    df[dc] = pd.to_datetime(df[dc])
    df = df.set_index(dc).sort_index()
    cc = "close" if "close" in df.columns else [c for c in df.columns if "close" in c][0]
    px = pd.to_numeric(df[cc], errors="coerce")
    return px.pct_change().dropna()

def nw_t(x):
    x = np.asarray(x); n = len(x)
    if n < 30 or x.std() == 0: return np.nan
    e = x - x.mean()
    g0 = (e * e).mean()
    # Newey-West lag 5
    s = g0
    for l in range(1, 6):
        s += 2 * (1 - l / 6) * (e[l:] * e[:-l]).mean()
    return x.mean() / np.sqrt(s / n)

def scan_pair(pm_daily, set_ret, label):
    """pm_daily: Series indexed by date (pm25 daily aggregates).
    set_ret: daily returns indexed by date."""
    out = {"label": label, "n": 0}
    common = pm_daily.index.intersection(set_ret.index)
    if len(common) < 200:
        out["note"] = "thin"; return out
    p = pm_daily.loc[common]
    r0 = set_ret.loc[common]               # same-day
    r1 = set_ret.shift(-1).loc[common]     # next-day (SET d+1)
    # dropna pairwise
    res = {}
    for name, rr in [("same_day", r0), ("next_day", r1)]:
        m = pd.concat([p.rename("p"), rr.rename("r")], axis=1).dropna()
        if len(m) < 200: continue
        res[name] = {
            "corr": round(float(m.p.corr(m.r)), 4),
            "n": int(len(m)),
        }
    # high-PM event study: top decile days vs rest, same & next day
    thr = p.quantile(0.9)
    hi = p >= thr
    for name, rr in [("same_day", r0), ("next_day", r1)]:
        m = pd.concat([hi.rename("hi"), rr.rename("r")], axis=1).dropna()
        a = m.r[m.hi]; b = m.r[~m.hi]
        res[f"hi_pm_{name}"] = {
            "hi_mean_bp": round(float(a.mean() * 1e4), 1),
            "lo_mean_bp": round(float(b.mean() * 1e4), 1),
            "diff_bp": round(float((a.mean() - b.mean()) * 1e4), 1),
            "t": round(float(nw_t((a - b).values)), 2) if len(a) > 30 else None,
            "n_hi": int(len(a)),
        }
    # linear regression r ~ pm25 with weekday FE, NW t on slope
    m = pd.concat([p.rename("p"), r0.rename("r"),
                   pd.get_dummies(set_ret.loc[common].index.dayofweek,
                                  prefix="d", drop_first=True).astype(float)], axis=1).dropna()
    if len(m) > 300:
        X = np.column_stack([np.ones(len(m)), m.p.values] +
                            [m[c].values for c in m.columns if c.startswith("d_")])
        y = m.r.values
        beta, *_ = np.linalg.lstsq(X, y, rcond=None)
        e = y - X @ beta
        # NW covariance
        XtX_inv = np.linalg.inv(X.T @ X)
        S = np.zeros((X.shape[1], X.shape[1]))
        for l in range(0, 6):
            w = 1 if l == 0 else 2 * (1 - l / 6)
            G = (X[l:].T * e[l:]) @ (X[:len(e) - l].T * e[:len(e) - l]) if l else (X.T * e) @ (X.T * e).T
            S += w * G
        V = XtX_inv @ S @ XtX_inv
        se = np.sqrt(V[1, 1])
        res["ols_same_day"] = {"beta_bp_per_10ug": round(float(beta[1] * 10 * 1e4), 2),
                               "t": round(float(beta[1] / se), 2), "n": len(m)}
    out.update(res)
    out["n"] = int(len(common))
    out["span"] = f"{common[0].date()}..{common[-1].date()}"
    # shift null on the hi-PM next-day diff
    diffs = []
    hi_v = hi.loc[common].values
    rr = r1.loc[common].values
    ok = np.isfinite(rr)
    for _ in range(B):
        s = int(rng.integers(1, len(rr) - 1))
        rs = np.roll(rr, s)
        a = rs[ok & hi_v]; b = rs[ok & ~hi_v]
        if len(a) > 30:
            diffs.append((a.mean() - b.mean()) * 1e4)
    if diffs and "hi_pm_next_day" in res:
        res["hi_pm_next_day"]["p_vs_null"] = round(
            float((np.array(diffs) >= abs(res["hi_pm_next_day"]["diff_bp"])).mean()
                  + (np.array(diffs) <= -abs(res["hi_pm_next_day"]["diff_bp"])).mean()), 4)
        # two-sided: fraction of |null| >= |obs|
        res["hi_pm_next_day"]["p_vs_null"] = round(
            float((np.abs(diffs) >= abs(res["hi_pm_next_day"]["diff_bp"])).mean()), 4)
    return out

def main():
    set_ret = load_set()
    res = {"generated": str(pd.Timestamp.now(tz="UTC"))}
    for city in ["bkk", "cnx", "kk"]:
        pm = load_pm25(city)
        # daily aggregates: mean over 00-23, mean over SET session 10-16 ICT,
        # and previous-evening (18-23) value
        pm["date"] = pm.index.date
        pm["hr"] = pm.index.hour
        daily = pm.groupby("date").pm25.mean()
        daily.index = pd.to_datetime(daily.index)
        sess = pm[(pm.hr >= 10) & (pm.hr <= 16)].groupby("date").pm25.mean()
        sess.index = pd.to_datetime(sess.index)
        eve = pm[(pm.hr >= 18) | (pm.hr <= 5)].groupby("date").pm25.mean()
        eve.index = pd.to_datetime(eve.index)
        res[f"{city}_daily"] = scan_pair(daily, set_ret, f"{city} daily-mean PM2.5")
        res[f"{city}_session"] = scan_pair(sess, set_ret, f"{city} SET-hours PM2.5")
        res[f"{city}_evening_prev"] = scan_pair(eve, set_ret, f"{city} night PM2.5")
    dst = "/tmp/pm25_set_chirp.json"
    json.dump(res, open(dst, "w"), indent=1)
    print("wrote", dst)

if __name__ == "__main__":
    main()
