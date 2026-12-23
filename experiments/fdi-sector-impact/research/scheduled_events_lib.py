#!/usr/bin/env python3
"""Shared machinery for the scheduled-events alpha program
(card ops-scheduled-events-alpha, OPS-2609).

Loads point-in-time SET prices from the gold-lab set_pit_stocks tree
(gitignored; populated by copying from tony-dell) and implements the
same market-model CAR engine as ../event_study.py (est window
[-60,-11] trading days, min 30 obs) plus the placebo/t-stat helpers
used by research/event_calendar.py.

Price source: experiments/gold-thb-usd-causality/data/
  set_pit_stocks/<T>.csv    date,open,high,low,close,volume
  set_pit_stocks_tr/<T>.csv same + tr_close (total-return adjusted)
Benchmarks present: SET, SET50, SET100, SETHD, MAI.
"""
import math
import os

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(ROOT)                       # experiments/fdi-sector-impact
GOLD = os.path.join(EXP, "..", "gold-thb-usd-causality")
DATA = os.path.join(GOLD, "data")
PIT = os.path.join(DATA, "set_pit_stocks")
PIT_TR = os.path.join(DATA, "set_pit_stocks_tr")

EST_LO, EST_HI, MIN_EST = -60, -11, 30

# window name -> (lo, hi) in trading-day offsets from t0 (inclusive)
WINDOWS = {
    "m10_0": (-10, 0), "m5_0": (-5, 0), "m1_0": (-1, 0),
    "d0": (0, 0), "p1": (0, 1), "p5": (0, 5), "p10": (0, 10),
    "p20": (0, 20), "p63": (0, 63),
    "m5p5": (-5, 5), "m5p20": (-5, 20), "m5p63": (-5, 63),
}


def load_px(sym, col="close", tr=False):
    """Daily series for one symbol. tr=True reads set_pit_stocks_tr and
    uses tr_close when col='close'."""
    base = PIT_TR if tr else PIT
    p = os.path.join(base, sym + ".csv")
    if not os.path.exists(p):
        return None
    df = pd.read_csv(p, parse_dates=["date"]).sort_values("date")
    use = "tr_close" if (tr and col == "close" and "tr_close" in df) else col
    s = df.set_index("date")[use].astype(float)
    s = s[~s.index.duplicated()]
    return s


def bench_frame(bench="SET", tr=False):
    """Benchmark OHLC frame indexed like event_study.load_bench_th."""
    df = pd.read_csv(os.path.join(PIT, bench + ".csv"),
                     parse_dates=["date"]).sort_values("date") \
        .reset_index(drop=True)
    df["px"] = df["close"].astype(float)
    df["ret"] = np.log(df["px"] / df["px"].shift(1))
    return df


def bench_ret(bench="SET", tr=False):
    """Benchmark log-return Series indexed by date."""
    s = load_px(bench, tr=tr)
    return np.log(s / s.shift(1)).dropna()


def basket_returns(tickers, bench="SET", tr=False, min_frac=0.5):
    """EW mean daily log-return basket aligned to the bench calendar.

    Mirrors event_study.build_panels: a day counts only if >= half the
    tickers with any data have a finite return. Returns
    (returns_series_on_bench_dates, bench_frame).
    """
    bf = bench_frame(bench)
    cal = bf["date"]
    pxs = {}
    for t in tickers:
        s = load_px(t, tr=tr)
        if s is None or len(s.dropna()) <= 100:
            continue
        sub = s.reindex(cal).ffill()
        if sub.notna().sum() > 100:
            pxs[t] = sub
    if not pxs:
        return None, bf
    P = pd.DataFrame(pxs)
    R = np.log(P / P.shift(1))
    min_mem = max(1, int(math.ceil(len(pxs) * min_frac)))
    n_ok = R.notna().sum(axis=1)
    ret = R.mean(axis=1, skipna=True).where(n_ok >= min_mem)
    ret.index = cal.values
    ret.name = "basket"
    return ret, bf


def car(basket_ret, bench_ret_aligned, t0_idx, windows=None):
    """Market-model CAR. basket_ret/bench_ret_aligned are positionally
    aligned Series on the bench calendar (same length/order). Returns
    dict window->CAR or None when estimation fails."""
    windows = windows or WINDOWS
    est_b = basket_ret.iloc[t0_idx + EST_LO:t0_idx + EST_HI + 1]
    est_m = bench_ret_aligned.iloc[t0_idx + EST_LO:t0_idx + EST_HI + 1]
    j = pd.concat([est_b.rename("s"), est_m.rename("m")], axis=1).dropna()
    if len(j) < MIN_EST:
        return None
    b, a = np.polyfit(j["m"].values, j["s"].values, 1)
    out = {}
    n = len(basket_ret)
    for w, (lo, hi) in windows.items():
        i0, i1 = t0_idx + lo, t0_idx + hi
        if i0 < 1 or i1 >= n:
            out[w] = np.nan
            continue
        seg = pd.concat([basket_ret.iloc[i0:i1 + 1].rename("s"),
                         bench_ret_aligned.iloc[i0:i1 + 1].rename("m")],
                        axis=1).dropna()
        if len(seg) == 0:
            out[w] = np.nan
            continue
        ar = seg["s"].values - (a + b * seg["m"].values)
        out[w] = float(np.sum(ar))
    return out


def t0_index(dates, event_date):
    """First bench-calendar position whose date >= event_date."""
    i = int(np.searchsorted(np.asarray(dates), np.datetime64(event_date),
                            side="left"))
    if i >= len(dates):
        return None
    return i


def cluster_t(values, clusters):
    """t-stat of mean with cluster-robust SE (cluster = e.g. ex-date).
    values, clusters: equal-length arraylikes of floats/strings."""
    v = np.asarray(values, dtype=float)
    c = np.asarray(clusters)
    mask = np.isfinite(v)
    v, c = v[mask], c[mask]
    if len(v) < 3:
        return np.nan, np.nan, len(v)
    df = pd.DataFrame({"v": v, "c": c}).groupby("c")["v"].agg(["mean", "count"])
    # cluster means weighted equally per cluster-observation pair:
    # use CR1-style: sum within cluster of demeaned v, variance of cluster sums
    cl = pd.DataFrame({"v": v, "c": c})
    g = cl.groupby("c")["v"]
    sums = g.sum()
    cnts = g.count()
    grand = v.mean()
    # cluster-robust variance of the mean: (G/(G-1)) * sum_c (S_c - n_c*mu)^2 / N^2
    G = len(sums)
    N = len(v)
    adj = (G / (G - 1)) * ((N - 1) / (N - len(cl["c"].unique()) * 0 + 1))
    meat = ((sums - cnts * grand) ** 2).sum()
    var = (G / (G - 1)) * meat / (N ** 2) if G > 1 else np.nan
    se = math.sqrt(var) if var and var > 0 else np.nan
    t = grand / se if se and se > 0 else np.nan
    return float(grand), (float(t) if np.isfinite(t) else np.nan), N


def ols_t(x):
    """One-sample mean t-test (iid) — returns (mean, t, n)."""
    x = np.asarray(x, dtype=float)
    x = x[np.isfinite(x)]
    n = len(x)
    if n < 3:
        return np.nan, np.nan, n
    m = x.mean()
    sd = x.std(ddof=1)
    t = m / (sd / math.sqrt(n)) if sd > 0 else np.nan
    return float(m), (float(t) if np.isfinite(t) else np.nan), n


def placebo_pbeat(real_vals, placebo_vals):
    """One-sided p_beat: fraction of placebo draws >= real mean.
    real_vals: per-event values; placebo_vals: flat pool of per-window
    placebo values (each draw's window value). We compare mean(real)
    against the distribution of placebo *means* approximated by
    resampling len(real_vals) placebo values."""
    real = np.asarray(real_vals, dtype=float)
    real = real[np.isfinite(real)]
    plac = np.asarray(placebo_vals, dtype=float)
    plac = plac[np.isfinite(plac)]
    if len(real) < 3 or len(plac) < len(real):
        return np.nan
    rng = np.random.default_rng(7)
    n = len(real)
    boots = np.array([plac[rng.integers(0, len(plac), n)].mean()
                      for _ in range(4000)])
    return float((boots >= real.mean()).mean())


def split_half(vals, dates):
    """Split values into early/late halves by median date; returns
    (mean_early, t_early, n_early, mean_late, t_late, n_late)."""
    df = pd.DataFrame({"v": vals, "d": pd.to_datetime(dates)})
    df = df[np.isfinite(df["v"])]
    if len(df) < 6:
        return (np.nan,) * 6
    med = df["d"].median()
    e = df[df["d"] <= med]["v"].values
    l = df[df["d"] > med]["v"].values
    me, te, ne = ols_t(e)
    ml, tl, nl = ols_t(l)
    return me, te, ne, ml, tl, nl
