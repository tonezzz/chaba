#!/usr/bin/env python3
"""Anomaly-survivor gauntlet — card lab-anomaly-survivor-validation.

Follow-up to lab-anomaly-sweep (OPS-2656): the 6 survivors get the
OPS-1743-style implementability gauntlet BEFORE any promotion talk.
Gates are PRE-REGISTERED in research/anomaly_survivor_validation.yml
(committed before this script ran).

Survivors and expressions (score = higher is the preferred long leg):
  H1a_rev5   5d reversal  -> long bottom decile of trailing-5td ret
  H1b_mom21  21d momentum -> long top decile of trailing-21td ret
  H2_near52w 52w-high     -> long top decile of nearness-to-52w-high
  H3_tom     turn-of-month index timing (SET + SET50 vehicle check)
  H4_dow     day-of-week as EXECUTION-TIMING overlay only
  H9_spx     SPX->SET lead-lag as daily exposure OVERLAY
  H10_xau    XAU January on spliced 1991+ series + THB/DXY variants

Reuses anomaly_sweep.py (signal/sort stats, PIT panel loader) and
microstructure_factor_study.py + lowvol_implementability.py (share-count
sim, turnover panels, concentration masking) VERBATIM via import.

Run:
  /tmp/fdi-venv/bin/python research/anomaly_survivor_gauntlet.py \
      --out ../../docs/reports/anomaly-survivor-validation-2026-12-19
"""
import argparse
import json
import math
import os
import sys

import numpy as np
import pandas as pd
from scipy import stats as sstats

HERE = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, EXP)                       # for `import backtest`
import anomaly_sweep as sw                     # noqa: E402
import microstructure_factor_study as mfs      # noqa: E402
from lowvol_implementability import (          # noqa: E402
    masked_topk, build_turnover_panel)

GOLD = sw.GOLD
REPO = sw.REPO
OUTDATA = sw.OUT
COST_BASE = mfs.COST_SIDE          # 0.0035/side ~0.70% RT
TOPKS = [5, 10, 15, 20, 25, 30, 40, 50]
COST_SIDES = [0.0025, 0.0035, 0.0050, 0.0075]   # 0.5/0.7/1.0/1.5% RT
LIQ_FLOORS = [10.0, 50.0]                       # M THB/day
MIN_ELIG = 100                                  # min eligible names/reb
SIM_START = "2001-10-01"                        # mfs/lowvol convention
TRADING_DAYS = 252


def log(*a):
    print(*a, flush=True)


# ------------------------------------------------------------- helpers --
def beta_panel(R, bench_ret, win=126, minp=60):
    """Trailing OLS beta of each stock's daily log ret on SET daily ret.

    beta = (E[xy]-E[x]E[y]) / (E[y^2]-E[y]^2) over `win` rows, minp obs.
    Returns DataFrame on R.index x R.columns.
    """
    b = bench_ret.reindex(R.index)
    ex = R.rolling(win, min_periods=minp).mean()
    exy = R.mul(b, axis=0).rolling(win, min_periods=minp).mean()
    ey = b.rolling(win, min_periods=minp).mean()
    ey2 = (b ** 2).rolling(win, min_periods=minp).mean()
    cov = exy.sub(ex.mul(ey, axis=0))
    var = (ey2 - ey ** 2)
    return cov.div(var.where(var > 1e-12), axis=0)


def score_panels(P, R, cal, elig_mat, hist):
    """Score panels (higher = preferred long) masked to eligibility.

    Returns dict name -> DataFrame on cal x P.columns (NaN = ineligible).
    """
    out = {}
    r5 = sw.roll_sum(R, 5)
    cov5 = R.notna().rolling(5, min_periods=1).sum() >= 4
    out["H1a_rev5"] = (-r5).where(cov5)
    r21 = sw.roll_sum(R, 21)
    cov21 = R.notna().rolling(21, min_periods=1).sum() >= 17
    out["H1b_mom21"] = r21.where(cov21)
    near = P / P.rolling(252, min_periods=200).max() - 1.0
    out["H2_near52w"] = near
    base_elig = elig_mat.reindex(index=cal, columns=P.columns) \
        .fillna(False) & (hist.reindex(index=cal, columns=P.columns)
                          >= 126)
    for k in out:
        out[k] = out[k].where(base_elig).sort_index()
    return out


def elig_matrix(native_first_last, cal, tickers):
    """mfs.make_eligible -> bool DataFrame on cal x tickers."""
    first, last = native_first_last
    elig = mfs.make_eligible(first, last, cal)
    rows = []
    for d in cal:
        el = elig(d)
        rows.append([t in el for t in tickers])
    return pd.DataFrame(rows, index=cal, columns=tickers)


def rebal_schedule(cal, kind):
    """kind: 'step5' | 'step21' | 'monthend'. Returns candidate dates."""
    if kind == "monthend":
        return [pd.Timestamp(d) for d in
                mfs.month_end_dates(cal, SIM_START, "2100-01-01")]
    step = 5 if kind == "step5" else 21
    pos = np.arange(0, len(cal), step)
    return [cal[i] for i in pos if cal[i] >= pd.Timestamp(SIM_START)]


def filter_rebal(cal, score, dates, min_elig=MIN_ELIG):
    cnt = score.notna().sum(axis=1)
    return [d for d in dates
            if d in cnt.index and cnt.loc[d] >= min_elig]


# ------------------------------------------------- G1 beta-adjusted -----
def resid_spread_stats(frames, beta, bench_ret, F, direction):
    """Decile spread on beta-residual forward returns.

    direction: 'lo_hi' = d1-d10 (reversal: losers win),
               'hi_lo' = d10-d1 (momentum/near52w: winners win).
    Returns per-rebalance arrays {raw, resid, beta_d1, beta_d10} + agg.
    """
    bench_fwd = sw.fwd_sum(bench_ret.to_frame("b"), F)["b"]
    rows = []
    for f in frames:
        d = f["date"]
        if d not in bench_fwd.index or not np.isfinite(bench_fwd.get(d,
                                                                    np.nan)):
            continue
        fb = float(bench_fwd.loc[d])
        syms = f["syms"]
        bvals = beta.loc[d].reindex(syms).values \
            if d in beta.index else np.full(len(syms), np.nan)
        fwd_i = f["fwd_exc"] + fb                     # stock fwd sum
        resid = fwd_i - np.nan_to_num(bvals, nan=1.0) * fb
        lab = sw.decile_labels(f["sig"])
        fe, fr = f["fwd_exc"], resid
        d1r = np.nanmean(fr[lab == 0])
        d10r = np.nanmean(fr[lab == 9])
        d1b = np.nanmean(bvals[lab == 0])
        d10b = np.nanmean(bvals[lab == 9])
        if direction == "lo_hi":
            raw = np.nanmean(fe[lab == 0]) - np.nanmean(fe[lab == 9])
            res = d1r - d10r
        else:
            raw = np.nanmean(fe[lab == 9]) - np.nanmean(fe[lab == 0])
            res = d10r - d1r
        rows.append({"date": d, "raw": raw, "resid": res,
                     "beta_d1": d1b, "beta_d10": d10b})
    df = pd.DataFrame(rows)
    if df.empty:
        return {"n": 0}
    dates = pd.to_datetime(df["date"])
    med = dates.median()
    e1 = dates <= med
    out = {"n": int(len(df)),
           "raw_mean": float(df["raw"].mean()),
           "resid_mean": float(df["resid"].mean()),
           "retention": float(abs(df["resid"].mean())
                              / max(abs(df["raw"].mean()), 1e-12)),
           "beta_d1_mean": float(df["beta_d1"].mean()),
           "beta_d10_mean": float(df["beta_d10"].mean()),
           "resid_e1": float(df.loc[e1, "resid"].mean()),
           "resid_e2": float(df.loc[~e1, "resid"].mean()),
           "raw_e1": float(df.loc[e1, "raw"].mean()),
           "raw_e2": float(df.loc[~e1, "raw"].mean()),
           "t_resid": float(sstats.ttest_1samp(df["resid"], 0)[0])
           if len(df) > 2 else np.nan,
           "span": [str(dates.min().date()), str(dates.max().date())]}
    return out


def floored_frames(frames, TV, floor_m, min_n=30):
    """Restrict each frame's members to names with TV >= floor (M THB)."""
    out = []
    for f in frames:
        d = f["date"]
        if d not in TV.index:
            continue
        tv = TV.loc[d].reindex(f["syms"]).values
        ok = np.isfinite(tv) & (tv >= floor_m * 1e6)
        if ok.sum() < min_n:
            continue
        out.append({"date": d,
                    "sig": f["sig"][ok],
                    "fwd_exc": f["fwd_exc"][ok],
                    "syms": f["syms"][ok],
                    "n": int(ok.sum())})
    return out


# ------------------------------------------------------- portfolio sim --
def run_sim(TRW, cal, score, rebal, bench_px, frac, rng, cost_side,
            tag, tickers):
    S = score.reindex(index=cal, columns=tickers).to_numpy(dtype=float) \
        if isinstance(score, pd.DataFrame) else score
    led, picks, trows = mfs.simulate_np(
        TRW, cal, S, rebal, bench_px, "top", frac, rng,
        cost_side=cost_side)
    met = mfs.all_metrics(led, SIM_START, "2100-01-01")
    to = pd.DataFrame(trows)
    return {"ledger": led, "picks": picks, "turnover": trows,
            "metrics": met,
            "turnover_stats": {
                "mean": round(float(to["turnover"].mean()), 4),
                "median": round(float(to["turnover"].median()), 4),
                "p90": round(float(to["turnover"].quantile(0.9)), 4),
                "max": round(float(to["turnover"].max()), 4),
                "n_reb": int(len(to)),
                "n_pick_med": float(to["n_pick"].median())
                if len(to) else None}}


def era_excess(met):
    return {k: (v["excess_pp"] if v else None)
            for k, v in met.items() if k != "full"}


def gate_from_excess(excess):
    """G6: >0 in >=2 of 3 eras."""
    vals = [v for v in excess.values() if v is not None]
    npos = sum(1 for v in vals if v > 0)
    full = excess.get("full")
    if npos >= 2:
        return "PASS"
    if npos == 1 and full is not None and full > 0:
        return "WEAK"
    return "FAIL"


# ------------------------------------------------------------- H3 TOM ---
def h3_tom_tradeable(setdf, set50df):
    """Turn-of-month: per-month 4-session window (last td prev month +
    first 3 td of month). Tradeable = buy close of td BEFORE window,
    sell close of last window day -> earns exactly the window's 4 rets.
    ~12 switches/yr."""
    def windows(df):
        cal = df.index
        ret = df["ret"]
        months = pd.Series(cal, index=cal).groupby(
            [cal.year, cal.month])
        groups = [g.index for _, g in months]
        rows = []
        for i in range(1, len(groups)):
            prev_last = groups[i - 1][-1]
            wdays = [prev_last] + list(groups[i][:3])
            pos = [cal.get_loc(d) for d in wdays]
            if len(pos) == 4 and pos[0] >= 1:
                entry = pos[0] - 1           # buy at close before window
                lg = float(ret.iloc[pos].sum())
                rows.append({
                    "month": str(groups[i][0].date())[:7],
                    "entry_date": str(cal[entry].date()),
                    "exit_date": str(cal[pos[-1]].date()),
                    "ret": lg,
                    "ret_simple": float(np.expm1(lg)),
                    "dow_entry": int(cal[entry].dayofweek)})
        return pd.DataFrame(rows)

    out = {}
    for name, df in (("SET", setdf), ("SET50", set50df)):
        if df is None or len(df) < 100:
            continue
        w = windows(df)
        if w.empty:
            continue
        med = pd.to_datetime(w["month"] + "-01").median()
        e1 = pd.to_datetime(w["month"] + "-01") <= med
        rs = w["ret_simple"]
        res = {"n_months": int(len(w)),
               "span": [w["month"].min(), w["month"].max()],
               "mean_window_ret_simple": float(rs.mean()),
               "mean_window_ret_log": float(w["ret"].mean()),
               "t_log": float(sstats.ttest_1samp(w["ret"], 0)[0]),
               "hit": float((rs > 0).mean()),
               "e1_mean": float(rs[e1].mean()),
               "e2_mean": float(rs[~e1].mean()),
               "ann_gross_simple_sum": float(rs.mean() * 12),
               # net at RT-per-switch levels (1 switch/month)
               "net_mean_simple": {f"rt{rt}": float(rs.mean() - rt)
                                   for rt in (0.0010, 0.0025, 0.0050)},
               "ann_net_simple_sum": {
                   f"rt{rt}": float((rs.mean() - rt) * 12)
                   for rt in (0.0010, 0.0025, 0.0050)}}
        # vs always-long same span (descriptive): mean monthly simple ret
        cl = df["close"].astype(float)
        mo = cl.resample("ME").last().dropna()
        per_mo_all = float(np.expm1(np.log(mo / mo.shift(1))).mean())
        res["bh_monthly_mean_simple"] = per_mo_all
        res["excess_vs_bh_per_window"] = float(
            rs.mean() - per_mo_all * (4 / 21))
        out[name] = res
        w.to_csv(os.path.join(OUTDATA, f"gauntlet_h3_{name}_windows.csv"),
                 index=False)
    return out


# ------------------------------------------------------------- H4 DOW ---
def avoid_curve(logret, flat_mask, cs, cb):
    """always-long minus flat days (inline of backtest.avoid_equity_curve
    to avoid the event_study import chain). flat_mask bool array on the
    same daily grid; merged contiguous flat runs pay one sell (cs) at the
    close before the run and one buy (cb) at the run's last close."""
    n = len(logret)
    flat = np.zeros(n, dtype=bool)
    r = np.zeros(n)
    idx = np.flatnonzero(flat_mask)
    if len(idx):
        splits = np.split(idx, np.where(np.diff(idx) > 1)[0] + 1)
        for run in splits:
            e, x = int(run[0]) - 1, int(run[-1])
            if e < 0:
                e = 0
            flat[e + 1:x + 1] = True
            r[e] -= cs
            r[x] -= cb
    for d in range(n):
        if flat[d]:
            continue
        v = logret[d]
        if np.isfinite(v):
            r[d] += float(np.expm1(v))
    return r


def h4_dow_overlay(setdf, cal):
    """DOW as execution-timing overlay.

    (a) standalone weekday-rotation variants net of costs (expect KILL).
    (b) overlay: month-end rebalance first-holding-day is Monday ->
        delaying entry one day forgoes that day's index return.
    """
    df = setdf.dropna(subset=["ret"]).copy()
    df["dow"] = df.index.day_of_week
    logret = np.log(df["close"].astype(float) /
                    df["close"].astype(float).shift(1)).values
    bench_simple = np.expm1(df["ret"].values)

    variants = {}
    for name, keep_dows in (("fri_only", [4]), ("thu_fri", [3, 4]),
                            ("avoid_mon", [1, 2, 3, 4])):
        flat = (~df["dow"].isin(keep_dows)).values
        for cs in (0.0, 0.0010, 0.0015):       # per-side cost levels
            rr = avoid_curve(logret, flat, cs, cs)
            variants[f"{name}_side{cs}"] = bt_perf(rr, bench_simple)
    # --- overlay: month-end rebalance entry-DOW ------------------------
    me = [pd.Timestamp(d) for d in
          mfs.month_end_dates(cal, "1990-01-01", "2100-01-01")]
    sret = setdf["ret"]
    overlay_rows = []
    for d in me:
        if d not in sret.index:
            continue
        i = sret.index.get_loc(d)
        if i + 1 >= len(sret):
            continue
        d1 = sret.index[i + 1]
        overlay_rows.append({"reb": str(d.date()), "d1": str(d1.date()),
                             "dow1": int(d1.dayofweek),
                             "r_d1": float(sret.loc[d1])})
    od = pd.DataFrame(overlay_rows)
    mon = od[od.dow1 == 0]
    overlay = {
        "n_reb": int(len(od)),
        "pct_entry_mon": round(float((od.dow1 == 0).mean()), 3),
        "mean_r_d1_by_dow": {int(k): round(float(v), 6)
                             for k, v in od.groupby("dow1")["r_d1"]
                             .mean().items()},
        "overlay_bp_per_month":
            round(float(-mon["r_d1"].mean()) * (len(mon) / len(od))
                  * 1e4, 2) if len(mon) else 0.0,
        "overlay_ann_pct":
            round(float(-mon["r_d1"].mean()) * (len(mon) / len(od))
                  * 12 * 100, 3) if len(mon) else 0.0,
        "note": "delay entry to day2 close when day1 is Monday; forgoes "
                "day1 index return (~basket proxy), keeps days 2+; "
                "extra cost ~0 (same trade, 1d later)",
    }
    return {"standalone": variants, "overlay": overlay,
            "dow_means_bp": {int(d): round(float(m) * 1e4, 2)
                             for d, m in df.groupby("dow")["ret"]
                             .mean().items()}}


def bt_perf(r, bench_r):
    """Minimal perf stats on simple daily returns vs bench."""
    r = np.asarray(r, dtype=float)
    eq = np.cumprod(1.0 + r)
    n = len(r)
    total = float(eq[-1] - 1.0) if n else np.nan
    ann = float((1 + total) ** (TRADING_DAYS / n) - 1) if n else np.nan
    peak = np.maximum.accumulate(eq)
    maxdd = float(np.max(1 - eq / peak)) if n else np.nan
    sd = float(np.std(r, ddof=1))
    sharpe = float(np.mean(r) / sd * math.sqrt(TRADING_DAYS)) \
        if sd > 0 else np.nan
    beq = np.cumprod(1.0 + np.nan_to_num(bench_r))
    btot = float(beq[-1] - 1.0)
    return {"total_ret_pct": round(total * 100, 2),
            "ann_ret_pct": round(ann * 100, 2) if ann == ann else None,
            "maxdd_pct": round(maxdd * 100, 2),
            "sharpe": round(sharpe, 2) if sharpe == sharpe else None,
            "bench_total_ret_pct": round(btot * 100, 2)}


# ------------------------------------------------------------- H9 SPX ---
def h9_spx_overlay(setdf, spx_csv):
    """Daily SET exposure conditioned on prior-SPX-session return.

    Causal execution: SPX bar (latest US date < SET date t) is known
    ~04:00-05:00 ICT on day t, before SET open -> trade at day-t OPEN,
    earn open->close only (intraday). Overnight hold would need a
    close-t decision on x_{t+1} which is NOT yet known -> not allowed.
    Rules: sign1d, sign5d (sum last5 SPX rets), deadband5d (hysteresis).
    """
    spx = pd.read_csv(spx_csv, parse_dates=["date"]) \
        .sort_values("date").set_index("date")["close"].astype(float)
    spx_ret = np.log(spx / spx.shift(1)).dropna()
    sdf = setdf.copy()
    sdf = sdf[sdf.index >= spx_ret.index.min() + pd.Timedelta(days=10)]
    spx_dates = spx_ret.index.values
    dates = sdf.index.values
    j = np.searchsorted(spx_dates, dates, side="left") - 1
    ok = j >= 0
    x1 = np.full(len(sdf), np.nan)
    x1[ok] = spx_ret.values[j[ok]]
    # 5d SPX sum aligned the same way
    spx_c = np.log(spx).diff().rolling(5).sum().dropna()
    sd = spx_c.index.values
    j5 = np.searchsorted(sd, dates, side="left") - 1
    ok5 = j5 >= 0
    x5 = np.full(len(sdf), np.nan)
    x5[ok5] = spx_c.values[j5[ok5]]

    oc = np.log(sdf["close"].astype(float) /
                sdf["open"].astype(float)).values      # intraday log ret
    cc = sdf["ret"].values                            # close-to-close
    dow = sdf.index.dayofweek.values

    def exp_sign1():
        return np.where(np.isfinite(x1), (x1 > 0).astype(float), np.nan)

    def exp_sign5():
        return np.where(np.isfinite(x5), (x5 > 0).astype(float), np.nan)

    def exp_db():
        e = np.full(len(sdf), np.nan)
        cur = 1.0
        for i in range(len(sdf)):
            if not np.isfinite(x5[i]):
                continue
            if x5[i] > 0.005:
                cur = 1.0
            elif x5[i] < -0.005:
                cur = 0.0
            e[i] = cur
        return e

    out = {}
    bench_oc = np.nanmean(oc)
    for name, ex in (("sign1d", exp_sign1()), ("sign5d", exp_sign5()),
                     ("deadband5d", exp_db())):
        m = np.isfinite(ex) & np.isfinite(oc)
        exv = ex[m]
        # switches = |diff| on consecutive valid days
        sw_n = int(np.nansum(np.abs(np.diff(exv))))
        days = int(m.sum())
        gross = float(np.nansum(exv * oc[m]))
        bh_oc = float(np.nansum(oc[m]))
        rec = {"n_days": days,
               "span": [str(sdf.index[m][0].date()),
                        str(sdf.index[m][-1].date())],
               "exposure_mean": round(float(np.nanmean(exv)), 3),
               "switches_per_yr": round(sw_n / (days / TRADING_DAYS), 1),
               "strat_total_oc_pct": round(gross * 100, 2),
               "always_intraday_total_pct": round(bh_oc * 100, 2),
               "excess_vs_intraday_pp": round((gross - bh_oc) * 100, 2),
               # non-causal reference: full close-to-close conditioned
               "ref_cc_total_pct":
                   round(float(np.nansum(exv * cc[m])) * 100, 2),
               "ref_cc_always_pct":
                   round(float(np.nansum(cc[m])) * 100, 2)}
        # daily returns for sharpe/net
        rd = exv * oc[m]
        rd = rd[np.isfinite(rd)]
        if len(rd) > 10:
            rec["sharpe"] = round(float(rd.mean() / rd.std()
                                       * math.sqrt(TRADING_DAYS)), 2) \
                if rd.std() > 0 else None
            rec["ann_pct"] = round(float(rd.mean() * TRADING_DAYS
                                         * 100), 2)
        # net at cost/side levels: cost charged per unit |dex|
        dex = np.abs(np.diff(np.concatenate([[exv[0]], exv])))
        dex = dex[np.isfinite(dex)]
        for cs in (0.0005, 0.0010, 0.0020):
            net = gross - float(np.nansum(dex)) * cs
            rec[f"net_total_side{cs}"] = round(net * 100, 2)
        # era halves (median split of days)
        dm = sdf.index[m]
        med = dm[len(dm) // 2]
        for half, hm in (("e1", dm <= med), ("e2", dm > med)):
            exv_h = exv[hm]
            oc_h = oc[m][hm]
            rec[f"{half}_excess_pp"] = round(
                float(np.nansum(exv_h * oc_h)
                      - np.nansum(oc_h)) * 100, 2)
        out[name] = rec
    # always-long close-to-close reference on same span
    m_all = np.isfinite(cc)
    out["bench"] = {"cc_total_pct":
                    round(float(np.nansum(cc[m_all])) * 100, 2),
                    "ann_pct": round(float(np.nanmean(cc) * TRADING_DAYS
                                           * 100), 2)}
    return out


# ------------------------------------------------------------- H10 XAU --
def xau_monthly(close_series):
    m = close_series.resample("ME").last().dropna()
    return np.log(m / m.shift(1)).dropna()


def month_label_permute(r, months, B, seed, contrasts):
    rng = np.random.default_rng(seed)
    plac = {c: np.empty(B) for c in contrasts}
    for b in range(B):
        pm = rng.permutation(months)
        for c, mask_fn in contrasts.items():
            mk = mask_fn(pm)
            plac[c][b] = r[mk].mean() - r[~mk].mean()
    return plac


def xau_jan_test(lr, label, B=2000, seed=7):
    months = lr.index.month.values
    r = lr.values
    dates = lr.index

    def con(mask):
        a, bb = r[mask], r[~mask]
        t, p = sstats.ttest_ind(a, bb, equal_var=False)
        return {"mean_in": float(a.mean()), "mean_out": float(bb.mean()),
                "diff": float(a.mean() - bb.mean()), "n_in": int(len(a)),
                "t": float(t), "p_t": float(p),
                "hit_in": float((a > 0).mean())}

    jan = months == 1
    dec = months == 12
    dj = np.isin(months, [12, 1])
    res = {"label": label, "n_months": int(len(r)),
           "span": [str(dates[0].date()), str(dates[-1].date())],
           "jan": con(jan), "dec": con(dec), "dec_jan": con(dj),
           "monthly_means": {int(mo): round(float(r[months == mo].mean()),
                                            5) for mo in range(1, 13)}}
    med = dates[len(dates) // 2]
    for name, mask in (("jan", jan), ("dec_jan", dj)):
        e1 = mask & (dates <= med)
        e2 = mask & (dates > med)
        res[name]["e1_diff"] = float(r[e1].mean() - r[~e1].mean()) \
            if e1.sum() else np.nan
        res[name]["e2_diff"] = float(r[e2].mean() - r[~e2].mean()) \
            if e2.sum() else np.nan
        res[name]["e1_n"], res[name]["e2_n"] = int(e1.sum()), int(e2.sum())
    # subsample eras: pre/post 2011-06 (sweep span boundary)
    cut = pd.Timestamp("2011-06-01")
    for name, mask in (("jan", jan),):
        pre = mask & (dates < cut)
        post = mask & (dates >= cut)
        res[name]["pre2011_diff"] = float(
            r[pre].mean() - r[~pre & (dates < cut)].mean()) \
            if pre.sum() else np.nan
        res[name]["post2011_diff"] = float(
            r[post].mean() - r[~post & (dates >= cut)].mean()) \
            if post.sum() else np.nan
        res[name]["pre2011_n"], res[name]["post2011_n"] = \
            int(pre.sum()), int(post.sum())
    contrasts = {"jan": lambda pm: pm == 1,
                 "dec": lambda pm: pm == 12,
                 "dec_jan": lambda pm: np.isin(pm, [12, 1])}
    plac = month_label_permute(r, months, B, seed, contrasts)
    for name in ("jan", "dec", "dec_jan"):
        res[name]["p_placebo"] = sw.pval(res[name]["diff"], plac[name],
                                         "greater")
        res[name]["p2"] = sw.pval(res[name]["diff"], plac[name], "two")
    return res


def h10_xau():
    out = {}
    # A: spliced 1991+ (primary — thicken n)
    sp = pd.read_csv(os.path.join(GOLD, "xau_usd_spliced.csv"),
                     parse_dates=["date"]).sort_values("date") \
        .set_index("date")["close"].astype(float)
    out["xau_usd_spliced_1991"] = xau_jan_test(xau_monthly(sp),
                                            "xau_usd_spliced")
    # B: sweep replication 2011+
    xu = pd.read_csv(os.path.join(GOLD, "xau_usd.csv"),
                     parse_dates=["date"]).sort_values("date") \
        .set_index("date")["close"].astype(float)
    out["xau_usd_2011"] = xau_jan_test(xau_monthly(xu), "xau_usd_2011+")
    # C: XAU-THB = xau * usd_thb_extended (1991+ both)
    thb = pd.read_csv(os.path.join(GOLD, "usd_thb_extended.csv"),
                      parse_dates=["date"]).sort_values("date") \
        .set_index("date")["close"].astype(float)
    both = pd.concat([sp.rename("x"), thb.rename("t")], axis=1).dropna()
    xau_thb = both["x"] * both["t"]
    out["xau_thb_1991"] = xau_jan_test(xau_monthly(xau_thb), "xau_thb")
    # D: DXY-adjusted — monthly xau ret minus dxy ret (2010+ overlap)
    dxy = pd.read_csv(os.path.join(GOLD, "dxy.csv"),
                      parse_dates=["date"]).sort_values("date") \
        .set_index("date")["close"].astype(float)
    dxm = np.log(dxy / dxy.shift(1)).resample("ME").sum().dropna()
    xm = xau_monthly(sp)
    j = pd.concat([xm.rename("x"), dxm.rename("d")], axis=1).dropna()
    adj = j["x"] - j["d"]
    out["xau_minus_dxy_2011"] = xau_jan_test(adj, "xau_minus_dxy")
    return out


# ---------------------------------------------------------------- main --
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--only", default=None)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    os.makedirs(OUTDATA, exist_ok=True)
    only = set(a.only.split(",")) if a.only else None
    want = lambda k: not only or k in only

    log("loading PIT panel (anomaly_sweep.load_panel tr=True)...")
    P, R, V, cal, bench = sw.load_panel(tr=True)
    bench_ret = bench["ret"].reindex(cal)
    bench_px = bench["close"].reindex(cal).ffill()
    log(f"  panel {P.shape[1]} syms x {len(cal)} days")

    log("loading mfs universe (share-count sim panels)...")
    bench_for_cal = pd.Series(bench_px.values, index=cal)
    panels, native, first, last = mfs.load_universe(
        os.path.join(GOLD, "set_pit_stocks_tr"), bench_for_cal)
    tickers = list(panels["trp"].columns)
    TRW = panels["trp"].to_numpy(dtype=float)
    log(f"  mfs tickers={len(tickers)}")

    hist = P.notna().cumsum()
    elig = elig_matrix((first, last), cal, tickers)
    scores = score_panels(P, R, cal, elig, hist)
    # align score columns to TRW columns
    for k in scores:
        scores[k] = scores[k].reindex(columns=tickers)

    TV = build_turnover_panel(native, cal, tickers)
    beta = beta_panel(R, bench_ret)
    beta = beta.reindex(columns=tickers)

    rng = np.random.default_rng(7)
    results = {"config": {"sim_start": SIM_START, "min_elig": MIN_ELIG,
                          "cost_sides": COST_SIDES, "topks": TOPKS,
                          "liq_floors_m": LIQ_FLOORS,
                          "prereg": "research/anomaly_survivor_validation.yml"},
               "xs": {}, "index": {}}

    # ============ cross-sectional survivors ============================
    XS = {
        "H1a_rev5": {"sig_kind": "ret5", "fwd_F": 5, "direction": "lo_hi",
                     "schedules": ["step5", "monthend"],
                     "primary_sched": "step5"},
        "H1b_mom21": {"sig_kind": "ret21", "fwd_F": 21,
                      "direction": "hi_lo",
                      "schedules": ["step21", "monthend"],
                      "primary_sched": "step21"},
        "H2_near52w": {"sig_kind": "near52w", "fwd_F": 21,
                       "direction": "hi_lo", "schedules": ["monthend"],
                       "primary_sched": "monthend"},
    }
    frac = 0.10

    for sid, cfg in XS.items():
        if not want(sid):
            continue
        log(f"===== {sid} =====")
        res = {"config": cfg}
        # ---- G1: beta-adjusted sort stats (monthly, full history) ------
        frames = sw.build_sort_frame(P, R, cal, bench_ret,
                                     cfg["sig_kind"], cfg["fwd_F"])
        log(f"  sort frames: {len(frames)} monthly rebalances")
        res["G1_beta"] = {
            "base": resid_spread_stats(frames, beta, bench_ret,
                                       cfg["fwd_F"], cfg["direction"]),
            "liq50m": resid_spread_stats(
                floored_frames(frames, TV, 50.0), beta, bench_ret,
                cfg["fwd_F"], cfg["direction"]),
        }
        # ---- portfolio sims -------------------------------------------
        variants = {"base": scores[sid]}
        for fl in LIQ_FLOORS:
            variants[f"liq{int(fl)}m"] = scores[sid].where(TV >= fl * 1e6)
        res["sims"] = {}
        res["cost"] = {}
        res["concentration"] = []
        picks_primary = None
        for vname, sc in variants.items():
            for sched in cfg["schedules"]:
                rebal = filter_rebal(cal, sc, rebal_schedule(cal, sched))
                if not rebal:
                    continue
                key = f"{vname}_{sched}"
                if vname == "base" and sched == cfg["primary_sched"]:
                    sim = run_sim(TRW, cal, sc, rebal, bench_px, frac,
                                  rng, COST_BASE, key, tickers)
                    picks_primary = sim["picks"]
                    res["sims"]["primary"] = {
                        "variant": key, "metrics": sim["metrics"],
                        "turnover": sim["turnover_stats"],
                        "n_rebal": len(rebal)}
                    res["sims"]["primary"]["era_excess"] = \
                        era_excess(sim["metrics"])
                    res["sims"]["primary"]["full"] = \
                        sim["metrics"]["full"]
                    log(f"  {key}: excess={sim['metrics']['full']['excess_pp']}pp "
                        f"eras={res['sims']['primary']['era_excess']}")
                else:
                    sim = run_sim(TRW, cal, sc, rebal, bench_px, frac,
                                  rng, COST_BASE, key, tickers)
                    res["sims"][key] = {
                        "metrics": sim["metrics"],
                        "turnover": sim["turnover_stats"],
                        "n_rebal": len(rebal)}
                    log(f"  {key}: excess={sim['metrics']['full']['excess_pp']}pp")
            # cost sensitivity on base variant only (primary sched)
        # G3: cost sweep on primary variant
        rebal_p = filter_rebal(cal, scores[sid],
                               rebal_schedule(cal, cfg["primary_sched"]))
        for cs in COST_SIDES:
            sim = run_sim(TRW, cal, scores[sid], rebal_p, bench_px, frac,
                          rng, cs, f"{sid}_cost{cs}", tickers)
            res["cost"][f"side{cs}"] = {
                "excess_pp": sim["metrics"]["full"]["excess_pp"],
                "strat_total_ret_pct":
                    sim["metrics"]["full"]["strat_total_ret_pct"],
                "era_excess": era_excess(sim["metrics"]),
                "turnover_mean": sim["turnover_stats"]["mean"]}
            log(f"  cost side={cs}: excess={res['cost'][f'side{cs}']['excess_pp']}pp")
        # floored variants at stress cost too
        for fl in LIQ_FLOORS:
            sc = variants[f"liq{int(fl)}m"]
            rebal_f = filter_rebal(cal, sc,
                                   rebal_schedule(cal, cfg["primary_sched"]))
            sim = run_sim(TRW, cal, sc, rebal_f, bench_px, frac, rng,
                          0.0075, f"{sid}_liq{int(fl)}m_cost075",
                          tickers)
            res["cost"][f"liq{int(fl)}m_side0.0075"] = {
                "excess_pp": sim["metrics"]["full"]["excess_pp"],
                "n_pick_med": sim["turnover_stats"]["n_pick_med"],
                "era_excess": era_excess(sim["metrics"])}
        # G5: concentration curve on base variant
        for k in TOPKS:
            Sk = masked_topk(scores[sid], cal, rebal_p, k)
            Skdf = pd.DataFrame(Sk, index=cal, columns=tickers)
            sim = run_sim(TRW, cal, Skdf, rebal_p, bench_px, 1.0, rng,
                          COST_BASE, f"{sid}_top{k}", tickers)
            res["concentration"].append({
                "k": k, "excess_pp": sim["metrics"]["full"]["excess_pp"],
                "strat_sharpe": sim["metrics"]["full"]["strat_sharpe"],
                "era_excess": era_excess(sim["metrics"])})
            log(f"  top{k}: excess={res['concentration'][-1]['excess_pp']}pp")
        # G4: capacity — per-pick TV stats from primary picks
        if picks_primary:
            rows = []
            for ds, sel in picks_primary.items():
                d = pd.Timestamp(ds)
                if d not in TV.index:
                    continue
                tv = TV.loc[d].iloc[sel].dropna()
                rows.extend(tv.tolist())
            if rows:
                to = pd.Series(rows)
                res["capacity"] = {
                    "pick_turnover_thb": {
                        "p10": round(float(to.quantile(0.10)), 0),
                        "p25": round(float(to.quantile(0.25)), 0),
                        "p50": round(float(to.quantile(0.50)), 0),
                        "p75": round(float(to.quantile(0.75)), 0),
                        "p90": round(float(to.quantile(0.90)), 0),
                        "mean": round(float(to.mean()), 0)},
                    "n_picks": int(len(to))}
                p10 = float(to.quantile(0.10))
                n_pick = res["sims"]["primary"]["turnover"]["n_pick_med"]
                for nav_m in (1, 5, 10):
                    pos = nav_m * 1e6 / max(n_pick or 1, 1)
                    res["capacity"][f"nav_{nav_m}m"] = {
                        "avg_pos_thb": round(pos, 0),
                        "part_at_p10_pct":
                            round(pos / p10 * 100, 3) if p10 else None}
        results["xs"][sid] = res

    # ============ index-level survivors ================================
    setdf = sw.load_index("SET")
    set50df = None
    p50 = os.path.join(GOLD, "set50.csv")
    if os.path.exists(p50):
        s50 = pd.read_csv(p50, parse_dates=["date"]) \
            .sort_values("date").set_index("date")
        set50df = pd.DataFrame({"close": s50["close"].astype(float)})
        set50df["ret"] = np.log(set50df["close"] /
                                set50df["close"].shift(1))
    if want("H3_tom"):
        log("===== H3 TOM =====")
        results["index"]["H3_tom"] = h3_tom_tradeable(setdf, set50df)
    if want("H4_dow"):
        log("===== H4 DOW =====")
        results["index"]["H4_dow"] = h4_dow_overlay(setdf, cal)
    if want("H9_spx"):
        log("===== H9 SPX overlay =====")
        results["index"]["H9_spx"] = h9_spx_overlay(
            setdf, os.path.join(GOLD, "spx.csv"))
    if want("H10_xau"):
        log("===== H10 XAU =====")
        results["index"]["H10_xau"] = h10_xau()

    with open(os.path.join(OUTDATA, "anomaly_survivor_gauntlet.json"),
              "w") as f:
        json.dump(results, f, indent=1, default=str)
    log("wrote", os.path.join(OUTDATA, "anomaly_survivor_gauntlet.json"))


if __name__ == "__main__":
    main()
