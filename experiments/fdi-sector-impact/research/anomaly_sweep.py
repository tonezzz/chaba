#!/usr/bin/env python3
"""Anomaly sweep — 12 pre-registered hypotheses (card lab-anomaly-sweep).

Pre-registration: research/anomaly_sweep.yml (committed BEFORE this
scoring run; specs may not change after results are seen).

Placebo machinery follows OPS-0077 / backtest.py / the
microstructure_factor_study P1 convention: the real statistic is
compared against the SAME statistic recomputed on placebo anchors /
permuted signals drawn from the same era span. p_placebo =
(1 + #{placebo >= real}) / (B + 1), one-sided in the hypothesized
direction (two-sided also reported where direction is ambiguous).

Survivor rule (pre-registered): p_placebo < 0.05 AND same-sign effect
in both era halves (median-date split of each test's own sample).

Data (all gitignored lab data, rsynced into this worktree):
  gold-thb-usd-causality/data/set_pit_stocks{,_tr}/  daily bars,
      tr_close total-return adjusted, delisted names included
  gold-thb-usd-causality/data/{spx,xau_usd,usd_thb,set_constituents_pit}.csv
  set_index_reviews/rosters.jsonl
  docs/reports/set-flat-regime-defensive-2026-12-18/inputs/bot_policy_rate.csv

Run:  ../../.venv/bin/python research/anomaly_sweep.py [--quick]
Out:  data/anomaly_sweep_summary.json + anomaly_sweep_*.csv
"""
import argparse
import json
import math
import os
import sys

import numpy as np
import pandas as pd
import yaml
from scipy import stats as sstats

ROOT = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(ROOT)
sys.path.insert(0, ROOT)
import scheduled_events_lib as L  # noqa: E402

GOLD = L.DATA
PIT = L.PIT
PIT_TR = L.PIT_TR
REPO = os.path.dirname(os.path.dirname(EXP))
REGYML = os.path.join(REPO, "research", "anomaly_sweep.yml")
OUT = os.path.join(L.EXP, "data")
IDX_FILES = {"SET", "SET50", "SET100", "SETHD", "MAI", "THAI"}
SCRUB = 0.35          # |daily tr log ret| > this = non-trading gap (microstructure convention)
COST_SIDE = 0.0035    # microstructure study convention (~0.70% RT)


def log(*a):
    print(*a, flush=True)


# ------------------------------------------------------------------ data
def load_index(name="SET"):
    """Index OHLC frame from set_pit_stocks (raw close)."""
    df = pd.read_csv(os.path.join(PIT, name + ".csv"),
                     parse_dates=["date"]).sort_values("date")
    df = df.set_index("date")
    df["ret"] = np.log(df["close"].astype(float) /
                       df["close"].astype(float).shift(1))
    return df


def load_panel(tr=True):
    """date x symbol panel of tr_close (or close) + volume panel.

    Returns (P, R, V, last_obs): P/R calendar-aligned to the SET index
    calendar; R computed on each stock's OWN trading days first (so a
    post-suspension resume does not create a fake multi-day 1d return),
    then reindexed. |R|>SCRUB zeroed. V = raw volume aligned likewise.
    """
    bench = load_index("SET")
    cal = bench.index
    base = PIT_TR if tr else PIT
    px_cols = {}
    vols = {}
    for f in sorted(os.listdir(base)):
        if not f.endswith(".csv"):
            continue
        sym = f[:-4]
        if sym in IDX_FILES:
            continue
        df = pd.read_csv(os.path.join(base, f), parse_dates=["date"])
        df = df.sort_values("date").drop_duplicates("date")
        use = "tr_close" if (tr and "tr_close" in df.columns) else "close"
        px = df.set_index("date")[use].astype(float)
        px = px[~px.index.duplicated()]
        px_cols[sym] = px.reindex(cal)
        if "volume" in df.columns:
            vols[sym] = df.set_index("date")["volume"].astype(float) \
                .reindex(cal)
    P = pd.DataFrame(px_cols).sort_index()
    # returns computed on each stock's OWN trading days first, so a
    # post-suspension resume does not fabricate a multi-day 1d return
    R = pd.DataFrame({s: (lambda x: np.log(x / x.shift(1)).reindex(cal))(
        P[s].dropna()) for s in P.columns})
    R = R.where(R.abs() <= SCRUB)
    V = pd.DataFrame(vols).sort_index() if vols else None
    return P, R, V, cal, bench


def fwd_sum(R, F):
    """Sum of R over the NEXT F rows: out[t] = sum R[t+1..t+F]."""
    Rr = R.iloc[::-1]
    c = Rr.rolling(F, min_periods=1).sum().iloc[::-1]
    return c.shift(-1)


def fwd_count(Rnotna, F):
    Rr = Rnotna.iloc[::-1].astype(float)
    c = Rr.rolling(F, min_periods=1).sum().iloc[::-1]
    return c.shift(-1)


def roll_sum(R, L):
    return R.rolling(L, min_periods=1).sum()


def roll_max(R, L):
    return R.rolling(L, min_periods=1).max()


# ------------------------------------------------------------------ stats
def pval(real, plac, alternative="greater"):
    plac = np.asarray(plac, dtype=float)
    plac = plac[np.isfinite(plac)]
    if len(plac) == 0:
        return np.nan
    if alternative == "greater":
        return float((1 + np.sum(plac >= real)) / (len(plac) + 1))
    if alternative == "less":
        return float((1 + np.sum(plac <= real)) / (len(plac) + 1))
    return float((1 + np.sum(np.abs(plac) >= abs(real))) / (len(plac) + 1))


def era_halves(dates, values):
    """Split (dates, values) at median date; return (v1, v2, split)."""
    d = pd.Series(pd.to_datetime(dates))
    med = d.median()
    v = np.asarray(values, dtype=float)
    m1 = (d <= med).values
    m2 = ~m1
    return v[m1], v[m2], med


def tstat(x):
    x = np.asarray(x, dtype=float)
    x = x[np.isfinite(x)]
    if len(x) < 3 or x.std() == 0:
        return np.nan, np.nan
    t, p = sstats.ttest_1samp(x, 0.0)
    return float(t), float(p)


# ------------------------------------------------- cross-sectional engine
def month_end_dates(cal, start=None, end=None):
    """Last calendar date of each month present in cal."""
    s = pd.Series(cal, index=cal)
    me = s.groupby([s.index.year, s.index.month]).max()
    return [d for d in me.values
            if (start is None or d >= pd.Timestamp(start))
            and (end is None or d <= pd.Timestamp(end))]


def build_sort_frame(P, R, cal, bench_ret, sig_kind, fwd_F, min_hist=126):
    """Return per-rebalance arrays for one (signal, horizon) cell.

    sig_kind: 'ret5' | 'ret21' | 'near52w' | 'max21'
    Returns list of dicts {date, sig, fwd_exc, n_elig}.
    """
    if sig_kind == "ret5":
        sig = roll_sum(R, 5)
        need_cov = 4
    elif sig_kind == "ret21":
        sig = roll_sum(R, 21)
        need_cov = 17
    elif sig_kind == "near52w":
        sig = P / P.rolling(252, min_periods=200).max() - 1.0
        need_cov = None
    elif sig_kind == "max21":
        sig = roll_max(R, 21)
        need_cov = None
    else:
        raise ValueError(sig_kind)

    fwd = fwd_sum(R, fwd_F)
    covn = fwd_count(R.notna(), fwd_F)
    min_cov = int(math.ceil(0.8 * fwd_F))
    # history: expanding count of non-na prices
    hist = P.notna().cumsum()

    bench_fwd = fwd_sum(bench_ret.to_frame("b"), fwd_F)["b"]

    rebs = month_end_dates(cal)
    out = []
    for d in rebs:
        if d not in R.index:
            continue
        i = R.index.get_loc(d)
        if i + fwd_F >= len(R):
            continue
        s = sig.loc[d]
        f = fwd.loc[d] - bench_fwd.get(d, np.nan)
        c = covn.loc[d]
        h = hist.loc[d]
        ok = s.notna() & f.notna() & (c >= min_cov) & (h >= min_hist)
        if sig_kind in ("ret5", "ret21"):
            # signal-window coverage too
            Lsig = 5 if sig_kind == "ret5" else 21
            sc = roll_sum(R.notna().astype(float), Lsig).loc[d]
            ok &= sc >= need_cov
        if ok.sum() < 30:
            continue
        out.append({"date": d, "sig": s[ok].values.astype(float),
                    "fwd_exc": f[ok].values.astype(float),
                    "syms": np.array(s.index)[ok.values],
                    "n": int(ok.sum())})
    return out


def decile_labels(sig):
    """0..9 decile labels by rank (0=lowest signal)."""
    n = len(sig)
    order = np.argsort(sig, kind="mergesort")
    lab = np.empty(n, dtype=int)
    lab[order] = np.minimum((np.arange(n) * 10) // n, 9)
    return lab


def sort_cell_stats(frames, B=400, seed=7, rng=None):
    """Real + placebo stats for one sort cell.

    Reports per-rebalance: mean fwd_exc of each decile; aggregates:
    d1_exc, d10_exc, d1_minus_d10, d10_minus_d1 (means over rebs,
    per era half). Placebo: per rep, permuted decile assignment =
    random subsets; aggregate stat recomputed over all rebalances.
    """
    rng = rng or np.random.default_rng(seed)
    dates = np.array([f["date"] for f in frames])
    med = pd.Series(dates).median()
    era1 = dates <= np.datetime64(med)

    d1, d10, spread_lo_hi, spread_hi_lo = [], [], [], []
    for f in frames:
        lab = decile_labels(f["sig"])
        fe = f["fwd_exc"]
        d1.append(fe[lab == 0].mean())
        d10.append(fe[lab == 9].mean())
        spread_lo_hi.append(fe[lab == 0].mean() - fe[lab == 9].mean())
        spread_hi_lo.append(fe[lab == 9].mean() - fe[lab == 0].mean())
    real = {
        "d1_exc": float(np.mean(d1)), "d10_exc": float(np.mean(d10)),
        "d1_minus_d10": float(np.mean(spread_lo_hi)),
        "d10_minus_d1": float(np.mean(spread_hi_lo)),
        "n_reb": len(frames),
        "d1_exc_e1": float(np.mean(np.array(d1)[era1])),
        "d1_exc_e2": float(np.mean(np.array(d1)[~era1])),
        "d10_exc_e1": float(np.mean(np.array(d10)[era1])),
        "d10_exc_e2": float(np.mean(np.array(d10)[~era1])),
        "spr_e1": float(np.mean(np.array(spread_lo_hi)[era1])),
        "spr_e2": float(np.mean(np.array(spread_lo_hi)[~era1])),
        "t_d1": tstat(d1), "t_spr": tstat(spread_lo_hi),
    }

    # placebo: per rep, each rebalance gets a random partition into
    # deciles (permutation of signal) -> same aggregate stats.
    plac = {k: np.full(B, np.nan) for k in
            ("d1_exc", "d10_exc", "d1_minus_d10", "d10_minus_d1")}
    plac_era = {k: {"e1": np.full(B, np.nan), "e2": np.full(B, np.nan)}
                for k in plac}
    for b in range(B):
        a1, a10, asl, asr = [], [], [], []
        for f in frames:
            n = f["n"]
            k = max(1, n // 10)
            idx = rng.choice(n, size=min(n, 2 * k), replace=False)
            lo, hi = idx[:k], idx[k:2 * k]
            fe = f["fwd_exc"]
            mlo, mhi = fe[lo].mean(), fe[hi].mean()
            a1.append(mlo - 0.0)   # "d1_exc" placebo = random-leg exc
            a10.append(mhi)
            asl.append(mlo - mhi)
            asr.append(mhi - mlo)
        # note: placebo legs are random subsets; their mean fwd_exc is
        # already excess-vs-SET (bench subtracted per rebalance)
        vals = {"d1_exc": np.mean(a1), "d10_exc": np.mean(a10),
                "d1_minus_d10": np.mean(asl), "d10_minus_d1": np.mean(asr)}
        for k, v in vals.items():
            plac[k][b] = v
        for k, arr in (("d1_exc", a1), ("d10_exc", a10),
                       ("d1_minus_d10", asl)):
            arr = np.asarray(arr)
            plac_era[k]["e1"][b] = arr[era1].mean()
            plac_era[k]["e2"][b] = arr[~era1].mean()

    out = {"real": real, "placebo": {}, "placebo_era": {}}
    for k, v in plac.items():
        out["placebo"][k] = {
            "p_greater": pval(real[k], v, "greater"),
            "p_less": pval(real[k], v, "less"),
            "mean": float(np.nanmean(v)), "std": float(np.nanstd(v))}
    for k in ("d1_exc", "d10_exc", "d1_minus_d10"):
        out["placebo_era"][k] = {
            e: {"p_greater": pval(real.get(k + "_e1" if e == "e1" else
                                  k + "_e2", np.nan),
                                  plac_era[k][e], "greater")}
            for e in ("e1", "e2")}
    return out


# ------------------------------------------------------------- H3 TOM
def h3_tom(setdf, B=2000, seed=7):
    cal = setdf.index
    ret = setdf["ret"]
    # month boundaries: window = last td of prev month + first 3 td
    months = pd.Series(cal, index=cal).groupby(
        [cal.year, cal.month])
    groups = [g.index for _, g in months]
    in_mask = np.zeros(len(cal), dtype=bool)
    windows = []
    for i, g in enumerate(groups):
        if i == 0:
            continue
        prev_last = groups[i - 1][-1]
        first3 = g[:3]
        days = [prev_last] + list(first3)
        pos = [cal.get_loc(d) for d in days if d in cal]
        if len(pos) == 4:
            in_mask[pos] = True
            windows.append(pos)
    r = ret.values
    real_in = r[in_mask & np.isfinite(r)].mean()
    real_out = r[~in_mask & np.isfinite(r)].mean()
    real_diff = real_in - real_out
    # per-month window sums
    wsum = np.array([np.nansum(r[p]) for p in windows])
    t_w, p_w = tstat(wsum)
    # era halves by window mid-date
    wdates = np.array([cal[p[1]] for p in windows])
    e1, e2, _ = era_halves(wdates, wsum)
    # placebo: B draws of len(windows) random 4-consecutive-day windows
    rng = np.random.default_rng(seed)
    n = len(cal)
    valid_starts = np.arange(2, n - 6)
    plac = np.empty(B)
    for b in range(B):
        starts = rng.choice(valid_starts, size=len(windows),
                            replace=True)
        vals = []
        for st in starts:
            vals.extend(r[st:st + 4])
        vals = np.asarray(vals)
        vals = vals[np.isfinite(vals)]
        mask = np.zeros(n, dtype=bool)
        # approximate: placebo in-days = sampled positions
        posmask = np.zeros(n, dtype=bool)
        for st in starts:
            posmask[st:st + 4] = True
        pm = r[posmask & np.isfinite(r)]
        om = r[~posmask & np.isfinite(r)]
        plac[b] = pm.mean() - om.mean() if len(pm) and len(om) else np.nan
    return {"real_diff": float(real_diff), "real_in": float(real_in),
            "real_out": float(real_out), "n_windows": len(windows),
            "n_days_in": int(in_mask.sum()),
            "wsum_mean": float(np.nanmean(wsum)),
            "t_wsum": t_w, "p_wsum": p_w,
            "wsum_e1": float(np.nanmean(e1)), "wsum_e2": float(np.nanmean(e2)),
            "p_placebo": pval(real_diff, plac, "greater"),
            "p2": pval(real_diff, plac, "two"),
            "plac_mean": float(np.nanmean(plac))}


# ------------------------------------------------------------- H4 DOW
def h4_dow(setdf, B=2000, seed=7):
    df = setdf.dropna(subset=["ret"]).copy()
    df["dow"] = df.index.day_of_week  # 0=Mon
    groups = [g["ret"].values for _, g in df.groupby("dow")]
    F_real, p_anova = sstats.f_oneway(*groups)
    means = df.groupby("dow")["ret"].agg(["mean", "count"])
    # vs-rest per weekday
    vsrest = {}
    for d in range(5):
        a = df.loc[df.dow == d, "ret"].values
        b = df.loc[df.dow != d, "ret"].values
        t, p = sstats.ttest_ind(a, b, equal_var=False)
        vsrest[int(d)] = {"mean": float(a.mean()), "n": int(len(a)),
                          "t": float(t), "p": float(p)}
    # era halves
    med = df.index[len(df) // 2]
    era = {}
    for half, sub in (("e1", df[df.index <= med]),
                      ("e2", df[df.index > med])):
        gg = [g["ret"].values for _, g in sub.groupby("dow")]
        gg = [g for g in gg if len(g)]
        era[half] = {"F": float(sstats.f_oneway(*gg).statistic)
                     if len(gg) >= 2 else np.nan,
                     "means": {int(d): float(sub.loc[sub.dow == d,
                                                 "ret"].mean())
                               for d in range(5)}}
    # placebo: permute dow labels
    rng = np.random.default_rng(seed)
    vals = df["ret"].values
    dow = df["dow"].values
    Fp = np.empty(B)
    for b in range(B):
        perm = rng.permutation(dow)
        gs = [vals[perm == d] for d in range(5)]
        gs = [g for g in gs if len(g)]
        Fp[b] = sstats.f_oneway(*gs).statistic
    return {"F": float(F_real), "p_anova": float(p_anova),
            "p_placebo_F": pval(F_real, Fp, "greater"),
            "means": {int(d): {"mean": float(means.loc[d, "mean"]),
                               "count": int(means.loc[d, "count"]),
                               "mean_bp": float(means.loc[d, "mean"] * 1e4)}
                      for d in range(5)},
            "vs_rest": vsrest, "era": era,
            "n": int(len(df))}


# ------------------------------------------------------------- H8 seasonal
def h8_seasonality(setdf, B=2000, seed=7):
    m = setdf["close"].resample("ME").last().dropna()
    lr = np.log(m / m.shift(1)).dropna()
    months = lr.index.month.values
    r = lr.values
    def contrast(mask):
        a = r[mask]
        b = r[~mask]
        t, p = sstats.ttest_ind(a, b, equal_var=False)
        return {"mean_in": float(a.mean()), "mean_out": float(b.mean()),
                "diff": float(a.mean() - b.mean()), "n_in": int(len(a)),
                "t": float(t), "p_t": float(p)}
    aprmay = np.isin(months, [4, 5])
    octm = months == 10
    apr = months == 4
    may = months == 5
    res = {"apr_may": contrast(aprmay), "oct": contrast(octm),
           "apr": contrast(apr), "may": contrast(may),
           "monthly_means": {int(mo): float(r[months == mo].mean())
                             for mo in range(1, 13)},
           "n_months": int(len(r)),
           "span": [str(lr.index[0].date()), str(lr.index[-1].date())]}
    # era halves
    med = lr.index[len(lr) // 2]
    for name, mask in (("apr_may", aprmay), ("oct", octm)):
        e1 = mask & (lr.index <= med)
        e2 = mask & (lr.index > med)
        res[name]["e1_diff"] = float(r[e1].mean() - r[~e1].mean()) \
            if e1.sum() else np.nan
        res[name]["e2_diff"] = float(r[e2].mean() - r[~e2].mean()) \
            if e2.sum() else np.nan
        res[name]["e1_n"], res[name]["e2_n"] = int(e1.sum()), int(e2.sum())
    # placebo: permute month labels
    rng = np.random.default_rng(seed)
    plac_am, plac_oc = np.empty(B), np.empty(B)
    for b in range(B):
        pm = rng.permutation(months)
        m1 = np.isin(pm, [4, 5])
        m2 = pm == 10
        plac_am[b] = r[m1].mean() - r[~m1].mean()
        plac_oc[b] = r[m2].mean() - r[~m2].mean()
    res["apr_may"]["p_placebo"] = pval(res["apr_may"]["diff"], plac_am,
                                      "greater")
    res["apr_may"]["p2"] = pval(res["apr_may"]["diff"], plac_am, "two")
    res["oct"]["p_placebo"] = pval(res["oct"]["diff"], plac_oc,
                                   "greater")
    res["oct"]["p2"] = pval(res["oct"]["diff"], plac_oc, "two")
    return res


# ------------------------------------------------------------- H6 crash
def h6_post_crash(setdf, B=2000, seed=7):
    px = setdf["close"].astype(float)
    hi = px.rolling(126, min_periods=63).max()
    dd = px / hi - 1.0
    trig = dd < -0.15
    # episodes: first trigger, re-arm when dd > -0.10
    events = []
    armed = True
    for i, (d, t) in enumerate(zip(dd.index, trig.values)):
        if t and armed:
            events.append(d)
            armed = False
        elif (not t) and dd.iloc[i] > -0.10:
            armed = True
    logp = np.log(px)
    out = {"n_events": len(events), "events": []}
    F_list = [20, 60]
    allfwd = {F: (logp.shift(-F) - logp) for F in F_list}
    res = {}
    for F in F_list:
        fw = allfwd[F]
        valid = fw.notna()
        uncond = fw[valid].mean()
        ev = [e for e in events if e in fw.index and np.isfinite(fw.get(e, np.nan))]
        exc = np.array([fw.loc[e] - uncond for e in ev])
        res[F] = {"uncond_mean": float(uncond), "n": len(ev),
                  "mean_exc": float(np.mean(exc)) if len(exc) else np.nan,
                  "median_exc": float(np.median(exc)) if len(exc) else np.nan,
                  "per_event": [{"date": str(e.date()),
                                 "fwd": float(fw.loc[e]),
                                 "exc": float(fw.loc[e] - uncond)}
                                for e in ev]}
        t, p = tstat(exc)
        res[F]["t"] = t
        res[F]["p_t"] = p
        e1, e2, _ = era_halves(pd.to_datetime([x["date"] for x in
                                               res[F]["per_event"]]),
                               [x["exc"] for x in res[F]["per_event"]]) \
            if res[F]["per_event"] else (np.array([]), np.array([]), None)
        res[F]["e1_mean"] = float(np.mean(e1)) if len(e1) else np.nan
        res[F]["e2_mean"] = float(np.mean(e2)) if len(e2) else np.nan
        # placebo anchors era-matched: within event span +-60td excl
        cal = px.index
        pos = {d: i for i, d in enumerate(cal)}
        lo = cal.searchsorted(events[0]) - 60 if events else 0
        hi_i = cal.searchsorted(events[-1]) + 60 if events else len(cal)
        lo = max(0, lo)
        hi_i = min(len(cal) - F - 1, hi_i)
        excl = np.zeros(len(cal), dtype=bool)
        for e in events:
            i0 = pos.get(e)
            if i0 is None:
                continue
            excl[max(0, i0 - 60):min(len(cal), i0 + 61)] = True
        cand = np.array([i for i in range(lo, hi_i)
                         if not excl[i] and np.isfinite(fw.iloc[i])])
        rng = np.random.default_rng(seed)
        plac = np.empty(B)
        for b in range(B):
            idx = rng.choice(cand, size=min(len(ev), len(cand)),
                             replace=False)
            plac[b] = np.mean(fw.iloc[idx].values - uncond)
        res[F]["p_placebo_pos"] = pval(res[F]["mean_exc"], plac, "greater")
        res[F]["p_placebo_two"] = pval(res[F]["mean_exc"], plac, "two")
        res[F]["plac_mean"] = float(np.mean(plac))
        res[F]["n_placebo_cand"] = int(len(cand))
    out["results"] = res
    out["event_dates"] = [str(d.date()) for d in events]
    return out


# ------------------------------------------------------------- H7 index inc
def h7_index_inclusion(B=20, seed=7):
    """Light re-run of the pre-registered spec; canonical result lives
    in docs/reports/set-index-reconstitution-2026-12-16.md (WEAK,
    short-side only). Uses rosters.jsonl period diffs + simple
    market-adjusted excess (stock - SET) around period_start."""
    ros = [json.loads(l) for l in
           open(os.path.join(GOLD, "set_index_reviews", "rosters.jsonl"))]
    bench = load_index("SET")
    bret = bench["ret"]
    cal = bench.index
    rng = np.random.default_rng(seed)
    cells = {}
    for idx_name in ("SET50", "SET100"):
        recs = sorted([r for r in ros if r["index"] == idx_name],
                      key=lambda r: r["period_start"])
        events = []
        for i in range(1, len(recs)):
            prev = set(recs[i - 1]["symbols"])
            cur = set(recs[i]["symbols"])
            pstart = pd.Timestamp(recs[i]["period_start"])
            for s in cur - prev:
                events.append({"sym": s, "date": pstart, "kind": "add"})
            for s in prev - cur:
                events.append({"sym": s, "date": pstart, "kind": "drop"})
        # era alias from prior study
        alias = {"1": "TRUE", "CP7-11": "CPALL"}
        rows = []
        for e in events:
            sym = alias.get(e["sym"], e["sym"])
            p = os.path.join(PIT_TR, sym + ".csv")
            if not os.path.exists(p):
                continue
            df = pd.read_csv(p, parse_dates=["date"]) \
                .sort_values("date").drop_duplicates("date") \
                .set_index("date")
            px = df["tr_close"].astype(float)
            r = np.log(px / px.shift(1))
            t0 = cal.searchsorted(np.datetime64(e["date"]), side="left")
            if t0 + 20 >= len(cal) or t0 < 5:
                continue
            w = cal[t0 - 5:t0 + 21]
            sr = r.reindex(w).fillna(0.0)
            br = bret.reindex(w).fillna(0.0)
            exc = float((sr - br).iloc[5:].sum())   # [0,+20] excl t0-5..t0-1
            pre = float((sr - br).iloc[:5].sum())
            rows.append({"sym": sym, "date": str(e["date"].date()),
                         "kind": e["kind"], "car_m5p20": exc,
                         "pre_m5_0": pre})
        df_ev = pd.DataFrame(rows)
        cells[idx_name] = {"n_events": len(df_ev),
                           "by_kind": {}}
        for kind in ("add", "drop"):
            sub = df_ev[df_ev.kind == kind] if len(df_ev) else df_ev
            if len(sub) == 0:
                cells[idx_name]["by_kind"][kind] = {"n": 0}
                continue
            # placebo: same sym, K random dates +-120td excl +-30td
            # around any period_start
            pst = pd.DatetimeIndex(sorted({pd.Timestamp(r["period_start"])
                                           for r in recs}))
            plac = []
            for _, row in sub.iterrows():
                sym = row["sym"]
                p = os.path.join(PIT_TR, sym + ".csv")
                if not os.path.exists(p):
                    continue
                df = pd.read_csv(p, parse_dates=["date"]) \
                    .sort_values("date").drop_duplicates("date") \
                    .set_index("date")
                px = df["tr_close"].astype(float)
                rr = np.log(px / px.shift(1))
                ev_i = cal.get_loc(pd.Timestamp(row["date"])) \
                    if pd.Timestamp(row["date"]) in cal else None
                if ev_i is None:
                    continue
                lo, hi = max(6, ev_i - 120), min(len(cal) - 21, ev_i + 120)
                cand = []
                for i in range(lo, hi):
                    d = cal[i]
                    if np.min(np.abs((pst - pd.Timestamp(d)).days)) <= 30:
                        continue
                    w = cal[i - 5:i + 21]
                    if len(w) < 26:
                        continue
                    sr = rr.reindex(w).fillna(0.0)
                    br = bret.reindex(w).fillna(0.0)
                    cand.append(float((sr - br).iloc[5:].sum()))
                if len(cand) >= 5:
                    plac.extend(rng.choice(cand, size=min(B, len(cand)),
                                            replace=False).tolist())
            real_mean = float(sub["car_m5p20"].mean())
            cells[idx_name]["by_kind"][kind] = {
                "n": int(len(sub)), "mean_excess_p0_20": real_mean,
                "mean_pre_m5_0": float(sub["pre_m5_0"].mean()),
                "t": float(sstats.ttest_1samp(sub["car_m5p20"], 0)[0]),
                "p_placebo": pval(real_mean, plac, "greater"),
                "p_placebo_drop": pval(real_mean, plac, "less"),
                "plac_mean": float(np.mean(plac)) if plac else np.nan,
                "plac_n": len(plac)}
    return cells


# ------------------------------------------------------------- H9 leadlag
def h9_leadlag(setdf, spx_csv, B=2000, seed=7):
    """SPX bar date D closes ~04:00-05:00 ICT on D+1, before SET D+1
    open — verified convention from global_index_studies.py H-A:
    for SET date t the predictor is SPX ret at latest US date < t."""
    spx = pd.read_csv(spx_csv, parse_dates=["date"]) \
        .sort_values("date").set_index("date")["close"].astype(float)
    spx_ret = np.log(spx / spx.shift(1)).dropna()
    sdf = setdf.copy()
    sdf = sdf[sdf.index >= spx_ret.index.min() + pd.Timedelta(days=10)]
    # for each SET date: latest spx date strictly < t
    spx_dates = spx_ret.index.values
    sret = sdf["ret"]
    x = np.full(len(sdf), np.nan)
    dates = sdf.index.values
    j = np.searchsorted(spx_dates, dates, side="left") - 1
    ok = j >= 0
    x[ok] = spx_ret.values[j[ok]]
    y = sret.values
    gap = np.log(sdf["open"].astype(float) /
                 sdf["close"].astype(float).shift(1)).values
    m = np.isfinite(x) & np.isfinite(y)
    mg = m & np.isfinite(gap)
    res = {"n": int(m.sum()),
           "span": [str(sdf.index[m][0].date()),
                    str(sdf.index[m][-1].date())],
           "corr_same": float(np.corrcoef(x[m], y[m])[0, 1]),
           "slope": float(np.polyfit(x[m], y[m], 1)[0]),
           "corr_gap": float(np.corrcoef(x[mg], gap[mg])[0, 1])
           if mg.sum() > 100 else np.nan,
           "hit": float(np.mean(np.sign(x[m]) == np.sign(y[m])))}
    # lag controls: shift SET ret by +-1..3 td on the same x
    for lag in (-3, -2, -1, 1, 2, 3):
        ys = np.roll(y, lag)
        mm = m & np.isfinite(ys)
        if mm.sum() > 100:
            res[f"corr_lag{lag:+d}"] = float(np.corrcoef(x[mm],
                                                       ys[mm])[0, 1])
    # era halves
    med = sdf.index[m][len(sdf.index[m]) // 2]
    m1 = m & (sdf.index <= med)
    m2 = m & (sdf.index > med)
    res["corr_e1"] = float(np.corrcoef(x[m1], y[m1])[0, 1])
    res["corr_e2"] = float(np.corrcoef(x[m2], y[m2])[0, 1])
    res["n_e1"], res["n_e2"] = int(m1.sum()), int(m2.sum())
    # placebo: circular shift of spx series
    rng = np.random.default_rng(seed)
    xv = x[m]
    yv = y[m]
    plac = np.empty(B)
    nspx = len(spx_ret)
    for b in range(B):
        sh = rng.integers(20, min(750, nspx - 21))
        xs = np.roll(xv, sh)
        plac[b] = np.corrcoef(xs, yv)[0, 1]
    res["p_placebo_abs"] = pval(abs(res["corr_same"]),
                                np.abs(plac), "greater")
    res["plac_std"] = float(np.std(plac))
    return res


# ------------------------------------------------------------- H10 XAU
def h10_xau(xau_csv, B=2000, seed=7):
    x = pd.read_csv(xau_csv, parse_dates=["date"]) \
        .sort_values("date").set_index("date")["close"].astype(float)
    m = x.resample("ME").last().dropna()
    lr = np.log(m / m.shift(1)).dropna()
    months = lr.index.month.values
    r = lr.values
    def con(mask):
        a, b = r[mask], r[~mask]
        t, p = sstats.ttest_ind(a, b, equal_var=False)
        return {"mean_in": float(a.mean()), "mean_out": float(b.mean()),
                "diff": float(a.mean() - b.mean()), "n_in": int(len(a)),
                "t": float(t), "p_t": float(p)}
    dec, jan = months == 12, months == 1
    dj = np.isin(months, [12, 1])
    res = {"dec": con(dec), "jan": con(jan), "dec_jan": con(dj),
           "monthly_means": {int(mo): float(r[months == mo].mean())
                             for mo in range(1, 13)},
           "monthly_hit": {int(mo): float((r[months == mo] > 0).mean())
                           for mo in range(1, 13)},
           "n_months": int(len(r)),
           "span": [str(lr.index[0].date()), str(lr.index[-1].date())]}
    med = lr.index[len(lr) // 2]
    for name, mask in (("dec", dec), ("jan", jan), ("dec_jan", dj)):
        e1 = mask & (lr.index <= med)
        e2 = mask & (lr.index > med)
        res[name]["e1_diff"] = float(r[e1].mean() - r[~e1].mean()) \
            if e1.sum() else np.nan
        res[name]["e2_diff"] = float(r[e2].mean() - r[~e2].mean()) \
            if e2.sum() else np.nan
    rng = np.random.default_rng(seed)
    p_dec, p_jan, p_dj = np.empty(B), np.empty(B), np.empty(B)
    for b in range(B):
        pm = rng.permutation(months)
        p_dec[b] = r[pm == 12].mean() - r[pm != 12].mean()
        p_jan[b] = r[pm == 1].mean() - r[pm != 1].mean()
        p_dj[b] = r[np.isin(pm, [12, 1])].mean() - \
            r[~np.isin(pm, [12, 1])].mean()
    for name, pl, key in (("dec", p_dec, "diff"), ("jan", p_jan, "diff"),
                          ("dec_jan", p_dj, "diff")):
        res[name]["p_placebo"] = pval(res[name][key], pl, "greater")
        res[name]["p2"] = pval(res[name][key], pl, "two")
    return res


# ------------------------------------------------------------- H11 usdthb
def h11_usdthb(B=400, seed=7):
    f = os.path.join(GOLD, "usd_thb.csv")
    df = pd.read_csv(f, parse_dates=["date"]).sort_values("date") \
        .set_index("date")
    px = df["close"].astype(float)
    r = np.log(px / px.shift(1))
    cal = px.index
    bot = pd.read_csv(os.path.join(
        REPO, "docs/reports/set-flat-regime-defensive-2026-12-18/inputs/"
              "bot_policy_rate.csv"), parse_dates=["date"])
    ev_dates = []
    for d in bot["date"]:
        i = cal.searchsorted(d, side="left")
        if i < len(cal) and (cal[i] - d).days <= 4:
            ev_dates.append(cal[i])
    ev_dates = sorted(set(ev_dates))
    pos = {d: i for i, d in enumerate(cal)}
    F = 21
    rv = r.values
    cs = np.concatenate([[0.0], np.cumsum(np.nan_to_num(rv))])
    n = len(cal)
    # pre[i]  = sum r[i-F .. i-1]  (21td ending day before event)
    # post[i] = sum r[i .. i+F-1]  (21td starting on event day)
    pre = np.full(n, np.nan)
    post = np.full(n, np.nan)
    i0 = np.arange(F, n)
    pre[i0] = cs[i0] - cs[i0 - F]
    i1 = np.arange(0, n - F)
    post[i1] = cs[i1 + F] - cs[i1]
    up = np.nanmean(pre)
    upo = np.nanmean(post)
    evpos = np.array([pos[e] for e in ev_dates
                      if e in pos and pos[e] - F >= 0
                      and pos[e] + F < n], dtype=int)
    df_ev = pd.DataFrame({
        "date": [str(cal[i].date()) for i in evpos],
        "pre_exc": pre[evpos] - up,
        "post_exc": post[evpos] - upo,
        "d0": rv[evpos],
        "pre_raw": pre[evpos],
        "post_raw": post[evpos]})
    res = {"n_events": len(df_ev),
           "span": [str(df_ev.date.min()) if len(df_ev) else None,
                    str(df_ev.date.max()) if len(df_ev) else None],
           "uncond_pre21": float(up), "uncond_post21": float(upo)}
    for col in ("pre_exc", "post_exc", "d0", "pre_raw", "post_raw"):
        if len(df_ev):
            v = df_ev[col].values
            tt = sstats.ttest_1samp(v, 0)
            res[col] = {"mean": float(np.mean(v)),
                        "median": float(np.median(v)),
                        "t": float(tt.statistic), "p_t": float(tt.pvalue)}
    if len(df_ev):
        med = pd.to_datetime(df_ev.date).median()
        dm = pd.to_datetime(df_ev.date)
        for half, m in (("e1", dm <= med), ("e2", dm > med)):
            res.setdefault("era", {})[half] = {
                "pre_exc": float(df_ev.loc[m, "pre_exc"].mean()),
                "post_exc": float(df_ev.loc[m, "post_exc"].mean()),
                "n": int(m.sum())}
    # placebo: anchors whose TRADING-day distance to every event
    # exceeds F (windows cannot overlap a real event window).
    # MPC spacing ~30-45td makes +-45cd exclusion infeasible; use td.
    if len(evpos):
        evs = np.sort(evpos)
        for margin in (F + 2, F - 4, 10):
            cand = []
            for i in range(F, n - F):
                j = np.searchsorted(evs, i)
                d1 = i - evs[j - 1] if j > 0 else 10 ** 9
                d2 = evs[j] - i if j < len(evs) else 10 ** 9
                if min(d1, d2) > margin:
                    cand.append(i)
            if len(cand) >= 30:
                break
        res["placebo_margin_td"] = int(margin)
        res["n_placebo_cand"] = int(len(cand))
        cand = np.array(cand, dtype=int)
        rng = np.random.default_rng(seed)
        for col, arr, uncond in (("pre", pre, up), ("post", post, upo)):
            plac = np.empty(B)
            for b in range(B):
                idx = rng.choice(cand, size=min(len(evpos), len(cand)),
                                 replace=False)
                plac[b] = np.nanmean(arr[idx] - uncond)
            key = col + "_exc"
            real = res[key]["mean"] if key in res else np.nan
            res[key]["p_placebo"] = pval(real, plac, "greater")
            res[key]["p2"] = pval(real, plac, "two")
            res[key]["plac_mean"] = float(np.nanmean(plac))
    df_ev.to_csv(os.path.join(OUT, "anomaly_sweep_h11_events.csv"),
                 index=False)
    return res


# ------------------------------------------------------------- H12 volume
def h12_volume(B=400, seed=7, max_dates=None):
    """Stock-day level volume-spike reversal. Returns pooled stat +
    per-sign splits + date-matched placebo."""
    bench = load_index("SET")
    bret = bench["ret"]
    cal = bench.index
    bmap = bret.reindex(cal)
    rng = np.random.default_rng(seed)

    # per-stock frames on own calendar
    spike_rows = []    # (date, sign_ret, signed_excess)
    nons_by_date = {}
    n_files = 0
    for f in sorted(os.listdir(PIT)):
        if not f.endswith(".csv") or f[:-4] in IDX_FILES:
            continue
        n_files += 1
        df = pd.read_csv(os.path.join(PIT, f), parse_dates=["date"]) \
            .sort_values("date").drop_duplicates("date") \
            .set_index("date")
        px = df["close"].astype(float)
        vol = df["volume"].astype(float)
        r = np.log(px / px.shift(1))
        r = r.where(r.abs() <= SCRUB)
        medv = vol.shift(1).rolling(60, min_periods=30).median()
        vr = vol / medv
        nxt = np.log(px.shift(-1) / px)
        nd = df.index.to_series().shift(-1).values
        bvals = bmap.reindex(pd.DatetimeIndex(nd)).values \
            if len(nd) else np.array([])
        exc = nxt.values - bvals
        valid = np.isfinite(r.values) & np.isfinite(exc) \
            & np.isfinite(vr.values) & (vr.values > 0)
        sgn = np.sign(r.values)
        s_ex = -sgn * exc  # reversal-signed
        dates = df.index
        spike = valid & (vr.values >= 3.0)
        nons = valid & (vr.values < 1.5)
        for i in np.where(spike)[0]:
            spike_rows.append((dates[i], int(sgn[i]), s_ex[i]))
        for i in np.where(nons)[0]:
            nons_by_date.setdefault(dates[i], []).append(s_ex[i])
    spike_by_date = {}
    spike_signed = {1: [], -1: []}
    for d, s, v in spike_rows:
        spike_by_date.setdefault(d, []).append(v)
        if s in (1, -1):
            spike_signed[s].append(v)
    all_spike = np.array([v for vs in spike_by_date.values() for v in vs])
    all_nons = np.array([v for vs in nons_by_date.values() for v in vs])
    res = {"n_files": n_files,
           "n_spike_days": int(len(all_spike)),
           "n_dates_with_spike": len(spike_by_date),
           "n_nons_days": int(len(all_nons)),
           "spike_mean": float(np.mean(all_spike)),
           "nons_mean": float(np.mean(all_nons)),
           "spike_t": float(sstats.ttest_1samp(all_spike, 0)[0]),
           "spike_p_t": float(sstats.ttest_1samp(all_spike, 0)[1]),
           "nons_t": float(sstats.ttest_1samp(all_nons, 0)[0])}
    for s in (1, -1):
        v = np.array(spike_signed[s])
        res[f"spike_sign{s}_mean"] = float(np.mean(v)) if len(v) else np.nan
        res[f"spike_sign{s}_n"] = int(len(v))
        res[f"spike_sign{s}_t"] = float(sstats.ttest_1samp(v, 0)[0]) \
            if len(v) > 2 else np.nan
    # placebo: per date with spikes, sample same count from that date's
    # non-spike pool (with replacement), all B reps vectorized per date
    dates = sorted(set(spike_by_date) & set(nons_by_date))
    matched = np.array([v for d in dates for v in spike_by_date[d]])
    res["spike_mean_matched"] = float(np.mean(matched)) \
        if len(matched) else np.nan
    plac_sum = np.zeros(B)
    tot = 0
    for d in dates:
        k = len(spike_by_date[d])
        pool = nons_by_date[d]
        if k == 0 or len(pool) == 0:
            continue
        draws = rng.integers(0, len(pool), size=(B, k))
        plac_sum += np.asarray(pool, dtype=float)[draws].sum(axis=1)
        tot += k
    plac = plac_sum / tot if tot else np.full(B, np.nan)
    res["p_placebo"] = pval(res["spike_mean_matched"], plac, "greater")
    res["p2"] = pval(res["spike_mean_matched"], plac, "two")
    res["plac_mean"] = float(np.nanmean(plac))
    return res


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true",
                    help="reduced placebo reps for smoke test")
    ap.add_argument("--only", default=None,
                    help="comma list of hypothesis ids to run")
    args = ap.parse_args()
    quick = args.quick
    Bsort = 60 if quick else 400
    Bcal = 200 if quick else 2000
    only = set(args.only.split(",")) if args.only else None

    reg = yaml.safe_load(open(REGYML))
    seed = 7
    rng = np.random.default_rng(seed)
    results = {}

    need_panel = not only or ({"H1_reversal_5d21d", "H2_52w_high_momentum",
                               "H5_max_lottery", "H12_volume_anomaly"}
                              & only)
    panel = None
    if need_panel or not only:
        log("loading stock panel (tr_close)...")
        P, R, V, cal, bench = load_panel(tr=True)
        log(f"panel: {P.shape[1]} syms x {P.shape[0]} days "
            f"{cal[0].date()}..{cal[-1].date()}")
        panel = (P, R, V, cal, bench)

    setdf = load_index("SET")

    if not only or "H3_turn_of_month" in only:
        log("H3 turn-of-month...")
        results["H3_turn_of_month"] = h3_tom(setdf, B=Bcal, seed=seed)
    if not only or "H4_day_of_week" in only:
        log("H4 day-of-week...")
        results["H4_day_of_week"] = h4_dow(setdf, B=Bcal, seed=seed)
    if not only or "H8_set_seasonality" in only:
        log("H8 SET seasonality...")
        results["H8_set_seasonality"] = h8_seasonality(setdf, B=Bcal,
                                                     seed=seed)
    if not only or "H6_post_crash_drift" in only:
        log("H6 post-crash drift...")
        results["H6_post_crash_drift"] = h6_post_crash(setdf, B=Bcal,
                                                    seed=seed)
    if not only or "H9_us_set_leadlag" in only:
        log("H9 US->SET lead-lag...")
        results["H9_us_set_leadlag"] = h9_leadlag(
            setdf, os.path.join(GOLD, "spx.csv"), B=Bcal, seed=seed)
    if not only or "H10_xau_seasonality" in only:
        log("H10 XAU seasonality...")
        results["H10_xau_seasonality"] = h10_xau(
            os.path.join(GOLD, "xau_usd.csv"), B=Bcal, seed=seed)
    if not only or "H11_usdthb_bot_cycle" in only:
        log("H11 USDTHB BOT cycle...")
        results["H11_usdthb_bot_cycle"] = h11_usdthb(B=Bcal, seed=seed)
    if not only or "H7_index_inclusion" in only:
        log("H7 index inclusion (light; canonical = 2026-12-16 study)...")
        results["H7_index_inclusion"] = h7_index_inclusion(seed=seed)

    if panel is not None:
        P, R, V, cal, bench = panel
        bench_ret = bench["ret"].reindex(cal)
        cells = [
            ("H1_reversal_5d21d", "ret5", 5, "d1_exc"),
            ("H1_reversal_5d21d", "ret21", 21, "d1_exc"),
            ("H2_52w_high_momentum", "near52w", 21, "d10_exc"),
            ("H5_max_lottery", "max21", 21, "d1_minus_d10"),
        ]
        for hid, sk, F, primary in cells:
            if only and hid not in only:
                continue
            log(f"{hid} signal={sk} fwd={F}...")
            frames = build_sort_frame(P, R, cal, bench_ret, sk, F)
            res = sort_cell_stats(frames, B=Bsort, seed=seed, rng=rng)
            res["signal"], res["fwd_F"] = sk, F
            results.setdefault(hid, {})[f"{sk}_fwd{F}"] = res
        if not only or "H12_volume_anomaly" in only:
            log("H12 volume anomaly...")
            results["H12_volume_anomaly"] = h12_volume(
                B=Bsort if quick else 400, seed=seed)

    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "anomaly_sweep_summary.json"), "w") as fh:
        json.dump({"registered": REGYML, "seed": seed,
                   "results": results}, fh, indent=1, default=str)
    log("wrote", os.path.join(OUT, "anomaly_sweep_summary.json"))


if __name__ == "__main__":
    main()
