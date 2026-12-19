"""Controlled XAU->SET lead-lag study (OPS-2744).

Pilot found corr(r_xau[t], r_set[t+1]) = 0.068, p~0 vs circular-shift
null. This checks whether it survives controls:

  r_set[t+1] = a + b1*r_xau[t] + b2*r_thb[t] + b3*r_set[t]
             + dow dummies + e

Inference: Newey-West HAC (lag 5) t-stats + split-half stability +
volatility-regime split. numpy/pandas only (gold-thb venv).

Run:
    experiments/gold-thb-usd-causality/.venv/bin/python \
        experiments/chirp-market-pilot/xau_leadlag.py
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT.parent / "gold-thb-usd-causality" / "data"
OUT = ROOT / "out"


def load_daily(fname):
    df = pd.read_csv(DATA / fname, parse_dates=["date"])
    return df.set_index("date").sort_index()["close"].astype(float)


def log_returns(s):
    return np.log(s / s.shift(1)).dropna()


def ols_nw(y, X, lags=5):
    """OLS with Newey-West HAC covariance. Returns coef, t, p(approx)."""
    n, k = X.shape
    XtX_inv = np.linalg.pinv(X.T @ X)
    beta = XtX_inv @ X.T @ y
    e = y - X @ beta
    S = np.zeros((k, k))
    for lag in range(lags + 1):
        w = 1.0 if lag == 0 else 1.0 - lag / (lags + 1)
        G = np.zeros((k, k))
        for t in range(lag, n):
            G += np.outer(X[t] * e[t], X[t - lag] * e[t - lag])
        S += w * (G + G.T if lag > 0 else G)
    V = XtX_inv @ S @ XtX_inv
    se = np.sqrt(np.maximum(np.diag(V), 1e-30))
    t = beta / se
    # normal approx p
    from math import erf, sqrt
    p = [float(2 * (1 - 0.5 * (1 + erf(abs(ti) / sqrt(2))))) for ti in t]
    return beta, t, np.array(p), e


def build_frame():
    r_set = log_returns(load_daily("set.csv"))
    r_xau = log_returns(load_daily("xau_usd.csv"))
    r_thb = log_returns(load_daily("usd_thb.csv"))
    df = pd.concat([r_set.rename("set"), r_xau.rename("xau"),
                    r_thb.rename("thb")], axis=1).dropna()
    # target: next-day SET return; predictors: today's xau/thb/set
    df["set_fwd"] = df["set"].shift(-1)
    df = df.dropna()
    df["dow"] = df.index.day_of_week
    return df


def design(df):
    cols = [np.ones(len(df)), df["xau"], df["thb"], df["set"]]
    names = ["const", "xau_t", "thb_t", "set_t"]
    for d in range(1, 5):
        cols.append((df["dow"] == d).astype(float).values)
        names.append(f"dow{d}")
    return np.column_stack(cols), names


def regime_split(df, q=0.75):
    """Split by trailing 20d realized vol of SET."""
    vol = df["set"].rolling(20).std().shift(1)
    hi = vol > vol.quantile(q)
    return {"high_vol": df[hi.fillna(False)], "low_vol": df[(~hi).fillna(False)]}


def run_subset(df, label):
    y = df["set_fwd"].values
    X, names = design(df)
    beta, t, p, e = ols_nw(y, X)
    out = {"n": int(len(df)), "r2": round(1 - e.var() / y.var(), 4)}
    for i, nm in enumerate(names):
        if nm in ("xau_t", "thb_t", "set_t", "const"):
            out[nm] = {"coef_bps": round(beta[i] * 1e4, 3),
                       "t_nw": round(float(t[i]), 2),
                       "p": float(f"{p[i]:.2e}")}
    return out


def main():
    df = build_frame()
    report = {"full": run_subset(df, "full")}

    # split-half stability (time order)
    mid = len(df) // 2
    report["first_half"] = run_subset(df.iloc[:mid], "h1")
    report["second_half"] = run_subset(df.iloc[mid:], "h2")

    # vol regimes
    for name, sub in regime_split(df).items():
        report[name] = run_subset(sub, name)

    # benchmark: same regression but xau leads by 2 days (should vanish)
    df2 = df.copy()
    df2["xau"] = df2["xau"].shift(1)  # xau[t-1] predicting set[t+1] = 2d lead
    df2 = df2.dropna()
    report["xau_2day_lead_placebo"] = run_subset(df2, "p2")

    OUT.mkdir(exist_ok=True)
    (OUT / "xau_leadlag_results.json").write_text(
        json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
