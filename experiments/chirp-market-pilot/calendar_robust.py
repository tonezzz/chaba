"""Phase-1 robustness pass on SET calendar anomalies (OPS-2735 follow-up).

Tests day-of-week + turn-of-month cells on 4 SET index series with:
  - OLS cell-dummy regression, Newey-West(5) HAC t-stats
  - circular-shift null (1000x) on max|t| across cells -> handles
    multiple testing AND autocorrelation honestly
  - subperiod stability (2000-10 / 2011-18 / 2019-26)

Indices are ~0.9 correlated -> treated as one effective experiment;
we report all four but judge on SET + SET50 agreement.

Run:
    experiments/gold-thb-usd-causality/.venv/bin/python \
        experiments/chirp-market-pilot/calendar_robust.py
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT.parent / "gold-thb-usd-causality" / "data"
OUT = ROOT / "out"
OUT.mkdir(exist_ok=True)
rng = np.random.default_rng(20261219)
N_NULL = 1000
NW_LAGS = 5

INDICES = ["set.csv", "set50.csv", "set100.csv", "sethd.csv"]
ERAS = [("2000-01-01", "2010-12-31"), ("2011-01-01", "2018-12-31"),
        ("2019-01-01", "2026-12-31")]


def load_returns(fname):
    df = pd.read_csv(DATA / fname, parse_dates=["date"])
    s = df.set_index("date")["close"].astype(float).sort_index()
    return np.log(s / s.shift(1)).dropna()


def cell_dummies(idx):
    """Columns: dow1..dow4 (Mon=ref? use all 5 minus const -> dow0..3),
    tom_first, tom_last. Returns (X, names)."""
    dow = idx.day_of_week.values          # 0=Mon..4=Fri (SET has no weekend)
    df_tmp = pd.DataFrame({"ym": idx.to_period("M")})
    dom = df_tmp.groupby("ym").cumcount().values
    nd = df_tmp.groupby("ym")["ym"].transform("size").values
    cols = [np.ones(len(idx))]
    names = ["const"]
    for d in range(1, 5):                     # Tue..Fri; Monday=ref
        cols.append((dow == d).astype(float))
        names.append(f"dow{d}")
    cols.append((dom == 0).astype(float));  names.append("tom_first")
    cols.append((dom == nd - 1).astype(float)); names.append("tom_last")
    return np.column_stack(cols), names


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


def cell_stats(y, X, names):
    beta, t = ols_nw(y, X)
    # const column = Monday cell mean; dow dummies = each weekday vs Monday
    out = {"monday_mean_bps": round(float(beta[0]) * 1e4, 2),
           "monday_t_nw": round(float(t[0]), 2)}
    for i, nm in enumerate(names):
        if nm == "const":
            continue
        out[nm] = {"vs_monday_bps": round(float(beta[i]) * 1e4, 2),
                   "t_nw": round(float(t[i]), 2)}
    return out, float(np.max(np.abs(t[1:])))  # anomaly score excludes const


def maxabs_t_null(y, X, names, n=N_NULL):
    """Circularly shift y (preserves autocorr), recompute max|t|."""
    null = np.empty(n)
    N = len(y)
    for i in range(n):
        k = rng.integers(1, N)
        _, t = ols_nw(np.roll(y, k), X)
        null[i] = np.max(np.abs(t[1:]))
    return null


def analyze_series(fname):
    r = load_returns(fname)
    idx = r.index
    X, names = cell_dummies(idx)
    stats, maxt = cell_stats(r.values, X, names)

    # eras
    eras = {}
    for lo, hi in ERAS:
        m = (idx >= lo) & (idx <= hi)
        if m.sum() < 200:
            continue
        e_stats, _ = cell_stats(r.values[m], X[m], names)
        eras[f"{lo[:4]}_{hi[:4]}"] = e_stats

    # null for multiplicity
    null = maxabs_t_null(r.values, X, names)
    p_max = float((null >= maxt).mean())

    return {"cells": stats, "max_abs_t": round(maxt, 2),
            "null_p95_maxabs_t": round(float(np.quantile(null, 0.95)), 2),
            "p_value_max": round(p_max, 4),
            "n": int(len(r)), "eras": eras}


def main():
    report = {"method": "OLS cell dummies, Newey-West(5); null = 1000 "
                        "circular shifts of returns vs fixed calendar",
              "nw_lags": NW_LAGS, "n_null": N_NULL}
    for f in INDICES:
        report[f] = analyze_series(f)
        print(f, "done", flush=True)
    (OUT / "calendar_robust_results.json").write_text(
        json.dumps(report, indent=2))
    # compact print
    for f in INDICES:
        d = report[f]
        print(f"\n== {f}  n={d['n']}  max|t|={d['max_abs_t']}  "
              f"null_p95={d['null_p95_maxabs_t']}  p={d['p_value_max']}")
        c = d["cells"]
        print(f"  monday_mean: {c['monday_mean_bps']} bps  t={c['monday_t_nw']}")
        for k, v in c.items():
            if isinstance(v, dict):
                print(f"  {k}: vs_mon={v['vs_monday_bps']} bps  t={v['t_nw']}")


if __name__ == "__main__":
    main()
