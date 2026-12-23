import pandas as pd, numpy as np, json, os

DATA = os.path.expanduser("~/CascadeProjects/chaba/experiments/pm25-lab/data")
B = 500
rng = np.random.default_rng(20261220)
res = {}

for city in ["bkk", "cnx", "kk"]:
    df = pd.read_csv(f"{DATA}/pm25-{city}-history.csv", header=None,
                     names=["ts", "pm25", "pm10", "aqi"])
    df["ts"] = pd.to_datetime(df.ts)
    df = df.set_index("ts").sort_index()
    v = pd.to_numeric(df.pm25, errors="coerce").astype(float)
    v = v[~v.index.duplicated()].dropna()
    hour = v.index.hour.values
    dow = v.index.dayofweek.values
    month = v.index.month.values
    x = v.values
    dkeys = v.index.date
    out = {"n": len(v), "span": f"{v.index[0]}..{v.index[-1]}",
           "mean": round(float(v.mean()), 1), "p50": round(float(v.median()), 1),
           "p90": round(float(v.quantile(.9)), 1), "max": round(float(v.max()), 1)}

    # H1: hour-of-day signature; null = rotate each day's 24h block
    hm = np.array([x[hour == h].mean() for h in range(24)])
    se = x.std() / np.sqrt(len(x) / 24)
    obs = np.max(np.abs(hm - x.mean())) / se
    day_groups = [np.where(dkeys == d)[0] for d in pd.unique(dkeys)]
    nulls = []
    for _ in range(B):
        xr = x.copy()
        for idxs in day_groups:
            if len(idxs) == 24:
                s = int(rng.integers(1, 24))
                xr[idxs] = np.roll(x[idxs], s)
        hm2 = np.array([xr[hour == h].mean() for h in range(24)])
        nulls.append(np.max(np.abs(hm2 - xr.mean())) / (xr.std() / np.sqrt(len(xr) / 24)))
    nulls = np.array(nulls)
    out["hour_of_day"] = {"max_t": round(float(obs), 1),
                          "p": round(float((nulls >= obs).mean()), 4),
                          "profile_pct": [round(float((hm[h] - x.mean()) / x.mean() * 100), 1)
                                          for h in range(24)]}

    # H2: weekend vs weekday
    wknd = dow >= 5
    diff = x[wknd].mean() - x[~wknd].mean()
    nulls2 = []
    for _ in range(B):
        lab = rng.permutation(wknd.astype(int))
        nulls2.append(x[lab == 1].mean() - x[lab == 0].mean())
    nulls2 = np.array(nulls2)
    out["weekend"] = {"diff": round(float(diff), 2),
                      "p": round(float((np.abs(nulls2) >= abs(diff)).mean()), 4)}

    # H3: monthly seasonality
    mm = np.array([x[month == m].mean() for m in range(1, 13)])
    n_m = np.array([(month == m).sum() for m in range(1, 13)])
    t_m = np.array([mm[i] / (x[month == i + 1].std() / np.sqrt(n_m[i]))
                    for i in range(12)])
    obs3 = np.max(np.abs(t_m))
    nulls3 = []
    for _ in range(B):
        s = int(rng.integers(1, len(x) - 1))
        xs = np.roll(x, s)
        mm2 = np.array([xs[month == m].mean() for m in range(1, 13)])
        t2 = np.array([mm2[i] / (xs[month == i + 1].std() / np.sqrt(n_m[i]))
                       for i in range(12)])
        nulls3.append(np.max(np.abs(t2)))
    out["monthly"] = {"max_t": round(float(obs3), 1),
                      "p": round(float((np.array(nulls3) >= obs3).mean()), 4),
                      "means": [round(float(m), 1) for m in mm]}

    # H4: lag-1 autocorr
    obs4 = np.corrcoef(x[:-1], x[1:])[0, 1]
    nulls4 = []
    for _ in range(B):
        s = int(rng.integers(1, len(x) - 2))
        xs = np.roll(x, s)
        nulls4.append(np.corrcoef(xs[:-1], xs[1:])[0, 1])
    out["lag1_autocorr"] = {"r": round(float(obs4), 3),
                            "p": round(float((np.abs(nulls4) >= abs(obs4)).mean()), 4)}
    res[city] = out
    print(city, "done", flush=True)

# cross-city same-hour correlation
frames = {}
for city in ["bkk", "cnx", "kk"]:
    d = pd.read_csv(f"{DATA}/pm25-{city}-history.csv", header=None,
                    names=["ts", "pm25", "pm10", "aqi"])
    d["ts"] = pd.to_datetime(d.ts)
    frames[city] = pd.to_numeric(d.set_index("ts").pm25, errors="coerce")
m = pd.concat(frames, axis=1).dropna()
res["cross_city_corr"] = {
    "bkk_cnx": round(float(m.bkk.corr(m.cnx)), 3),
    "bkk_kk": round(float(m.bkk.corr(m.kk)), 3),
    "cnx_kk": round(float(m.cnx.corr(m.kk)), 3), "n": len(m)}

json.dump(res, open("/tmp/pm25_chirp.json", "w"), indent=1)
print("WROTE /tmp/pm25_chirp.json")
