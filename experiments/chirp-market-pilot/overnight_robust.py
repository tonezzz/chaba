"""Overnight-drift weekday structure — robustness check.

Expand_scan found 2020+ overnight returns are weekday-graded
(Tue +21bps vs Fri +1.2). Is that real after honest inference?
Same machinery as calendar_robust: cell-dummy OLS, NW(5), 1000x
circular-shift null on max|t|, era splits.

Tests BOTH components separately: overnight (prev_close->open) and
intraday (open->close), on set.csv.

Run:
    experiments/gold-thb-usd-causality/.venv/bin/python \
        experiments/chirp-market-pilot/overnight_robust.py
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT.parent / "gold-thb-usd-causality" / "data"
OUT = ROOT / "out"
rng = np.random.default_rng(20261219)
N_NULL = 1000
NW_LAGS = 5


def ols_nw(y, X, lags=NW_LAGS):
    n, k = X.shape
    XtX_inv = np.linalg.pinv(X.T @ X)
    beta = XtX_inv @ X.T @ y
    e = y - X @ beta
    xe = X * e[:, None]
    S = xe.T @ xe
    for lag in range(1, lags + 1):
        w = 1.0 - lag / (lags + 1)
        G = xe[lag:].T @ xe[:-lag]
        S += w * (G + G.T)
    V = XtX_inv @ S @ XtX_inv
    se = np.sqrt(np.maximum(np.diag(V), 1e-30))
    return beta, beta / se


def design(idx):
    dow = idx.day_of_week.values
    cols = [np.ones(len(idx))]
    names = ["mon"]
    for d in range(1, 5):
        cols.append((dow == d).astype(float))
        names.append(["tue", "wed", "thu", "fri"][d - 1])
    return np.column_stack(cols), names


def analyze(y, idx, label):
    X, names = design(idx)
    beta, t = ols_nw(y, X)
    # cell-means levels: Mon=const, Tue=const+b1, ... Fri=const+b4
    levels = [float(beta[0])]
    for i in range(1, len(names)):
        levels.append(float(beta[0] + beta[i]))
    cells = {names[i]: {"mean_bps": round(levels[i] * 1e4, 1),
                        "t_nw_vs_mon": round(float(t[i]), 2)}
             for i in range(len(names))}
    maxt = float(np.max(np.abs(t[1:])))  # Tue-Fri vs Mon contrasts
    # null on max|t|
    null = np.empty(N_NULL)
    N = len(y)
    for i in range(N_NULL):
        k = rng.integers(1, N)
        _, tn = ols_nw(np.roll(y, k), X)
        null[i] = np.max(np.abs(tn[1:]))
    eras = {}
    for lo, hi in [("2000", "2010"), ("2011", "2018"), ("2019", "2026")]:
        m = (idx.year >= int(lo)) & (idx.year <= int(hi))
        if m.sum() < 200:
            continue
        b2, t2 = ols_nw(y[m], X[m])
        lv = [float(b2[0])] + [float(b2[0] + b2[i])
                              for i in range(1, len(names))]
        eras[f"{lo}_{hi}"] = {names[i]: round(lv[i] * 1e4, 1)
                              for i in range(len(names))}
    return {"cells_mean_bps_vs_mon": cells,
            "note": "cell means: mon=const level; others=const+dummy "
                    "level; t_nw_vs_mon tests each weekday vs Monday",
            "max_abs_t": round(maxt, 2),
            "null_p95": round(float(np.quantile(null, 0.95)), 2),
            "p_max": round(float((null >= maxt).mean()), 4),
            "eras_mean_bps": eras}


def main():
    df = pd.read_csv(DATA / "set.csv", parse_dates=["date"])
    df = df.set_index("date").sort_index()
    df["on"] = np.log(df["open"] / df["close"].shift(1))
    df["id"] = np.log(df["close"] / df["open"])
    df = df.dropna(subset=["on", "id"])
    idx = df.index

    report = {}
    for col, label in [("on", "overnight"), ("id", "intraday")]:
        for era_name, sub in [("full", df),
                              ("2020plus", df[df.index >= "2020-01-01"])]:
            key = f"{label}_{era_name}"
            report[key] = analyze(sub[col].values, sub.index, key)
            print(key, "done", flush=True)

    (OUT / "overnight_robust_results.json").write_text(
        json.dumps(report, indent=2))
    for k, v in report.items():
        print(f"\n== {k}  max|t|={v['max_abs_t']} null_p95={v['null_p95']} "
              f"p={v['p_max']}")
        for era, cells in v["eras_mean_bps"].items():
            print("  era", era, cells)


if __name__ == "__main__":
    main()
