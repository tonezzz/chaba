#!/usr/bin/env python3
"""Breadth & interaction sweep — 6 pre-registered hypotheses
(card lab-breadth-factor-sweep).

Pre-registration: research/breadth_sweep.yml (committed BEFORE this
scoring run; specs may not change after results are seen).

Same era-matched placebo machinery as anomaly_sweep.py / OPS-0077:
real statistic vs the SAME statistic on placebo anchors drawn from
the same era span with +-F exclusion around real events.
p_placebo = (1 + #{placebo >= real}) / (B + 1), one-sided in the
hypothesized direction (two-sided also reported where ambiguous).

Survivor rule (pre-registered): p_placebo < 0.05 AND same-sign
effect in both era halves (median-date split of each test's sample).

Data (gitignored lab data, regenerated/collected 2026-12-19 on con01):
  gold-thb-usd-causality/data/set_breadth_daily.csv   (derive_set_breadth.py)
  gold-thb-usd-causality/data/set_market_stats_monthly.csv (cross-check only)
  gold-thb-usd-causality/data/bot_interest_rates_monthly.csv
  set_pit_stocks{,_tr}/ panels (PIT universe)

Run:  .venv/bin/python research/breadth_sweep.py [--quick] [--only B1,B2]
Out:  data/breadth_sweep_summary.json + breadth_sweep_*.csv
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

HERE = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, EXP)
import anomaly_sweep as sw                     # noqa: E402
import microstructure_factor_study as mfs      # noqa: E402
import anomaly_survivor_gauntlet as ga         # noqa: E402

GOLD = sw.GOLD
REPO = sw.REPO
OUT = sw.OUT
REGYML = os.path.join(REPO, "research", "breadth_sweep.yml")
BREADTH_CSV = os.path.join(GOLD, "set_breadth_daily.csv")
MKTSTAT_CSV = os.path.join(GOLD, "set_market_stats_monthly.csv")
BOT_CSV = os.path.join(GOLD, "bot_interest_rates_monthly.csv")

MIN_NSTOCKS = 100          # pre-registered breadth validity gate
SCRUB = sw.SCRUB
COST_SIDE = mfs.COST_SIDE          # 0.0035/side
SIM_START = ga.SIM_START           # 2001-10-01
FRAC = 0.10
SEED = 7


def log(*a):
    print(*a, flush=True)


# ------------------------------------------------------------------ data
def load_set():
    return sw.load_index("SET")


def load_breadth_raw(cal):
    """Raw breadth columns reindexed onto the SET calendar."""
    b = pd.read_csv(BREADTH_CSV, parse_dates=["date"]) \
        .sort_values("date").drop_duplicates("date") \
        .set_index("date").reindex(cal)
    out = pd.DataFrame({
        "pct_adv": pd.to_numeric(b["pct_adv"], errors="coerce"),
        "advancers": pd.to_numeric(b["advancers"], errors="coerce"),
        "decliners": pd.to_numeric(b["decliners"], errors="coerce"),
        "n_stocks": pd.to_numeric(b["n_stocks"], errors="coerce"),
    })
    out["nb"] = (out["advancers"] - out["decliners"]) / out["n_stocks"]
    out["valid"] = (out["n_stocks"] >= MIN_NSTOCKS) & out["nb"].notna()
    return out


def fwd_excess(px, F):
    """Next-F-day log return minus unconditional mean of all valid
    same-F forward windows (h6_post_crash convention)."""
    logp = np.log(px.astype(float))
    fw = logp.shift(-F) - logp
    uncond = float(fw.mean())
    return (fw - uncond).reindex(px.index), fw, uncond


def monthly_index_returns(setdf):
    """Month-end close -> month-end log returns + month-end prices."""
    me = setdf["close"].astype(float).resample("ME").last().dropna()
    return np.log(me / me.shift(1)).dropna(), me


# ------------------------------------------------------------------ stats
def era_split_mask(pos, dates_index):
    """Boolean mask (over sorted pos) for the first era half."""
    pos = np.asarray(sorted(pos))
    d = dates_index[pos]
    med = d[len(d) // 2]
    return pos <= np.searchsorted(dates_index, med), med


def anchor_test(exc, event_pos, pool_pos, excl, B, rng, dates_index,
                alternative="greater"):
    """Real = mean(exc[event_pos]); placebo = same stat on k anchors
    drawn from pool_pos excluding +-excl positions around events.

    exc: 1-D array aligned to dates_index positions.
    event_pos/pool_pos: integer positions into that array.
    """
    event_pos = np.asarray(sorted(set(int(p) for p in event_pos)))
    if len(event_pos) == 0:
        return {"n": 0}
    excv = np.asarray(exc, dtype=float)
    real = float(np.nanmean(excv[event_pos]))
    excl_mask = np.zeros(len(excv), dtype=bool)
    for p in event_pos:
        excl_mask[max(0, p - excl):min(len(excv), p + excl + 1)] = True
    pool_pos = np.asarray(sorted(set(int(p) for p in pool_pos)))
    cand = pool_pos[~excl_mask[pool_pos]]
    cand = cand[np.isfinite(excv[cand])]
    e1m, med = era_split_mask(event_pos, dates_index)
    e1v = excv[event_pos[e1m]]
    e2v = excv[event_pos[~e1m]]
    res = {
        "n": int(len(event_pos)),
        "real_mean": real,
        "real_median": float(np.nanmedian(excv[event_pos])),
        "e1_mean": float(np.nanmean(e1v)) if len(e1v) else np.nan,
        "e2_mean": float(np.nanmean(e2v)) if len(e2v) else np.nan,
        "era_split": str(pd.Timestamp(med).date()),
        "t": float(sstats.ttest_1samp(excv[event_pos], 0)[0])
        if len(event_pos) > 2 else np.nan,
        "n_pool_cand": int(len(cand)),
    }
    if len(cand) < max(30, len(event_pos)):
        res["p_placebo"] = np.nan
        res["note"] = "placebo pool too small"
        return res
    k = len(event_pos)
    plac = np.empty(B)
    for b in range(B):
        idx = rng.choice(cand, size=k, replace=False)
        plac[b] = np.nanmean(excv[idx])
    if alternative == "greater":
        res["p_placebo"] = float((1 + np.sum(plac >= real)) / (B + 1))
    elif alternative == "less":
        res["p_placebo"] = float((1 + np.sum(plac <= real)) / (B + 1))
    elif alternative == "two":
        res["p_placebo"] = float(
            (1 + np.sum(np.abs(plac - np.nanmean(plac))
                        >= abs(real - np.nanmean(plac)))) / (B + 1))
    res["plac_mean"] = float(np.nanmean(plac))
    res["plac_std"] = float(np.nanstd(plac))
    return res


def episode_starts(mask, min_len=3):
    """Start positions of True-runs with length >= min_len."""
    m = mask.fillna(False).values.astype(bool)
    out = []
    i, n = 0, len(m)
    while i < n:
        if m[i]:
            j = i
            while j + 1 < n and m[j + 1]:
                j += 1
            if j - i + 1 >= min_len:
                out.append(i)
            i = j + 1
        else:
            i += 1
    return np.array(out, dtype=int)


# ------------------------------------------------------------------ B1-B3
def run_breadth_index_tests(br, setdf, exc_by_F, B, rng, only=None):
    cal = setdf.index
    results = {}
    want = lambda k: not only or k in only

    nb = br["nb"].where(br["valid"])
    s5 = nb.rolling(5, min_periods=5).sum()
    s5_mu = s5.rolling(252, min_periods=126).mean()
    s5_sd = s5.rolling(252, min_periods=126).std()
    z5 = (s5 - s5_mu) / s5_sd.where(s5_sd > 0)
    nb10 = nb.rolling(10, min_periods=10).mean()
    px = setdf["close"].astype(float)
    hi252 = px.rolling(252, min_periods=200).max()
    dist52 = px / hi252 - 1.0
    near52 = dist52 >= -0.05
    ret21 = np.log(px / px.shift(21))
    s21 = nb.rolling(21, min_periods=21).sum()
    s21_mu = s21.rolling(504, min_periods=252).mean()
    s21_sd = s21.rolling(504, min_periods=252).std()
    z21 = (s21 - s21_mu) / s21_sd.where(s21_sd > 0)

    def positions(mask):
        return np.flatnonzero(mask.fillna(False).values)

    def pool_for(F):
        exc = exc_by_F[F]
        ok = br["valid"].values & np.isfinite(exc.values)
        return np.flatnonzero(ok), exc.values

    # ---------------- B1 breadth thrust ------------------------------
    if want("B1"):
        ev = positions((br["pct_adv"] >= 80) & br["valid"])
        res = {"variant": "pct_adv>=80", "n_days_all_era": int(ev.size)}
        for F in (5, 21):
            pool, excv = pool_for(F)
            res[f"F{F}"] = anchor_test(excv, ev, pool, F, B, rng, cal,
                                       "greater")
        results["B1a_daily_thrust"] = res

        ev5 = positions((z5 >= 2.0) & br["valid"])
        res5 = {"variant": "z5>=2.0 (5d cum net breadth)",
                "n_days_all_era": int(ev5.size)}
        for F in (5, 21):
            pool, excv = pool_for(F)
            res5[f"F{F}"] = anchor_test(excv, ev5, pool, F, B, rng, cal,
                                        "greater")
        results["B1b_cum5_thrust"] = res5

    # ---------------- B2 A/D divergence ------------------------------
    if want("B2"):
        pool, excv = pool_for(21)
        stA = near52 & (nb10 < 0) & br["valid"]
        evA = positions(stA)
        resA = {"state": "near52w & nb10<0",
                "n_days_all_era": int(evA.size)}
        resA["F21"] = anchor_test(excv, evA, pool, 21, B, rng, cal,
                                  "less")
        resA["F21_episodes"] = anchor_test(
            excv, episode_starts(stA), pool, 21, B, rng, cal, "less")
        results["B2a_divergence_top"] = resA

        flat_idx = (dist52 < -0.10) & (ret21.abs() <= 0.10)
        stB = flat_idx & (nb10 > 0) & br["valid"]
        evB = positions(stB)
        resB = {"state": "dist52<-10% & |ret21|<=10% & nb10>0",
                "n_days_all_era": int(evB.size)}
        resB["F21"] = anchor_test(excv, evB, pool, 21, B, rng, cal,
                                  "greater")
        resB["F21_episodes"] = anchor_test(
            excv, episode_starts(stB), pool, 21, B, rng, cal, "greater")
        results["B2b_catchup_mirror"] = resB

    # ---------------- B3 breadth extremes -----------------------------
    if want("B3"):
        pool, excv = pool_for(21)
        hi = positions((z21 >= 2.0) & br["valid"])
        lo = positions((z21 <= -2.0) & br["valid"])
        res = {"tail_hi_n": int(hi.size), "tail_lo_n": int(lo.size)}
        res["tail_hi_F21"] = anchor_test(excv, hi, pool, 21, B, rng,
                                         cal, "less")
        res["tail_lo_F21"] = anchor_test(excv, lo, pool, 21, B, rng,
                                         cal, "greater")
        # pooled contrarian: -sign(z21)*exc over |z21|>=2 days
        both = np.union1d(hi, lo)
        zvals = z21.values[both]
        contr = -np.sign(zvals) * excv[both]
        real_c = float(np.nanmean(contr)) if len(contr) else np.nan
        excl_mask = np.zeros(len(excv), dtype=bool)
        for p in both:
            excl_mask[max(0, p - 21):min(len(excv), p + 22)] = True
        cand = pool[~excl_mask[pool]]
        cand = cand[np.isfinite(excv[cand])]
        plac = np.empty(B)
        for b in range(B):
            idx = rng.choice(cand, size=len(both), replace=False)
            sgn = rng.choice([-1.0, 1.0], size=len(idx))
            plac[b] = np.nanmean(sgn * excv[idx])
        res["pooled_contrarian"] = {
            "n": int(len(both)), "real_mean": real_c,
            "p_placebo": float((1 + np.sum(plac >= real_c)) / (B + 1))
            if np.isfinite(real_c) else np.nan,
            "plac_mean": float(np.mean(plac))}
        results["B3_breadth_extremes"] = res

    return results


# ------------------------------------------------------------------ B4
def traded_value_panel(cal):
    """Daily sum(volume*close) THB across set_pit_stocks panels."""
    base = sw.PIT
    cols = {}
    for f in sorted(os.listdir(base)):
        if not f.endswith(".csv") or f[:-4] in sw.IDX_FILES:
            continue
        df = pd.read_csv(os.path.join(base, f), parse_dates=["date"]) \
            .sort_values("date").drop_duplicates("date") \
            .set_index("date")
        v = (df["volume"].astype(float) * df["close"].astype(float))
        cols[f[:-4]] = v.reindex(cal)
    return pd.DataFrame(cols).sum(axis=1, min_count=30)


def run_b4_turnover_value(setdf, br, TV, B, rng):
    cal = setdf.index
    mr, me = monthly_index_returns(setdf)
    valid_days = br["valid"].reindex(cal).fillna(False)
    TVv = TV.where(valid_days)
    tv_m = TVv.resample("ME").sum()
    # require >=15 breadth-valid trading days inside the month, else
    # the monthly sum is a partial-month artifact -> NaN
    n_days_m = valid_days.astype(float).resample("ME").sum()
    tv_m = tv_m.where(n_days_m >= 15).dropna()
    mu = tv_m.rolling(24, min_periods=12).mean()
    sd = tv_m.rolling(24, min_periods=12).std()
    ztv = (tv_m - mu) / sd.where(sd > 0)
    spike = ztv >= 1.5
    topterc = tv_m >= tv_m.expanding(min_periods=24).quantile(2 / 3)
    mr_next = mr.shift(-1)
    uncond_m = float(mr.mean())
    exc_m = (mr_next - uncond_m).reindex(tv_m.index)
    excv_m = exc_m.values
    dates_m = tv_m.index
    pool = np.flatnonzero(np.isfinite(excv_m))
    res = {"n_months": int(len(tv_m)),
           "span": [str(tv_m.index[0].date()),
                    str(tv_m.index[-1].date())],
           "uncond_monthly_ret": uncond_m}
    pos21_by_mask = {}
    for name, mask in (("zTV>=1.5", spike), ("top_tercile", topterc)):
        ev_dates = mask[mask].index
        ev_m = np.array([dates_m.get_loc(d) for d in ev_dates])
        r = anchor_test(excv_m, ev_m, pool, 1, B, rng, dates_m, "two")
        r["n_spike_months"] = int(mask.sum())
        res[name] = r
        # secondary: next-21td index excess at last td of spike month
        pos21 = []
        for d in ev_dates:
            sub = cal[(cal.year == d.year) & (cal.month == d.month)]
            if len(sub):
                pos21.append(int(cal.get_loc(sub[-1])))
        pos21_by_mask[name] = pos21
    return res, tv_m, ztv, pos21_by_mask, cal


# ------------------------------------------------------------------ B5
def tom_gated_sim(TRW, cal, score, cost_side, mode):
    """TOM-gated variant of the H2 near52w monthly book.

    mode 'tom3': enter at close of month-end E (score as-of E),
        exit at close of 3rd td of next month -> 3 TOM-window days.
    mode 'tom4': enter at close of td before E (score as-of E-1),
        exit at close of 3rd td -> all 4 TOM-window days.
    TRW: (T x N) tr_close panel on cal; score: (T x N) score panel.
    Returns (daily simple returns Series on cal, diagnostics).
    """
    n_days, ncol = TRW.shape
    rec = {}                       # cal pos -> equity level (invested)
    cash = 1.0
    months = pd.Series(cal, index=cal).groupby([cal.year, cal.month])
    groups = [g.index for _, g in months]
    n_windows = 0
    skipped = 0
    for i in range(1, len(groups)):
        prev_last = groups[i - 1][-1]          # E = last td of m-1
        e = cal.get_loc(prev_last)
        wdays = [prev_last] + list(groups[i][:3])
        pos = [cal.get_loc(d) for d in wdays]
        if len(pos) != 4:
            continue
        if mode == "tom3":
            entry_i, sig_i, exit_i = e, e, pos[3]
        else:
            entry_i, sig_i, exit_i = e - 1, e - 1, pos[3]
        if entry_i < 0 or exit_i >= n_days or sig_i < 0:
            continue
        if cal[entry_i] < pd.Timestamp(SIM_START):
            continue
        row = score[sig_i]
        elig = np.flatnonzero(np.isfinite(row))
        if len(elig) < ga.MIN_ELIG:      # same gate as filter_rebal
            skipped += 1
            continue
        n = min(len(elig), max(1, int(math.ceil(FRAC * len(elig)))))
        part = np.argpartition(-row[elig], n - 1)[:n]
        sel = elig[part]
        px_e = TRW[entry_i, sel]
        okp = np.isfinite(px_e) & (px_e > 0)
        sel = sel[okp]
        if len(sel) == 0:
            skipped += 1
            continue
        # share counts fixed at entry (simulate_np convention)
        q = np.zeros(ncol)
        q[sel] = (1.0 / len(sel)) / px_e[okp]
        invested_val = float(np.nansum(TRW[entry_i, sel] * q[sel]))
        if invested_val <= 0:
            skipped += 1
            continue
        # entry: pay cost_side * turnover(=1.0 from flat)
        cash *= (1.0 - cost_side)
        rec[entry_i] = cash
        v_prev = invested_val
        for t in range(entry_i + 1, exit_i + 1):
            v_t = float(np.nansum(TRW[t, sel] * q[sel]))
            if v_prev > 0 and np.isfinite(v_t) and v_t > 0:
                cash *= (v_t / v_prev)
            rec[t] = cash
            if v_t > 0:
                v_prev = v_t
        # exit: pay cost_side * turnover(=1.0 to flat)
        cash *= (1.0 - cost_side)
        rec[exit_i] = cash
        n_windows += 1
    eq = np.ones(n_days)
    cur = 1.0
    for t in range(n_days):
        if t in rec:
            cur = rec[t]
        eq[t] = cur
    r = pd.Series(eq, index=cal).pct_change().fillna(0.0)
    diag = {"mode": mode, "cost_side": cost_side,
            "n_windows": n_windows, "skipped": skipped}
    return r, diag


def perf_stats(r, bench_r=None, start=None):
    """r, bench_r: SIMPLE daily return Series aligned on same index."""
    if start is not None:
        r = r[r.index >= pd.Timestamp(start)]
    rv = r.values.astype(float)
    n = len(rv)
    if n < 20:
        return {"n_days": int(n)}
    eq = np.cumprod(1.0 + rv)
    total = float(eq[-1] - 1.0)
    ann = float((1 + total) ** (252 / n) - 1) if total > -1 else np.nan
    sd = float(np.std(rv, ddof=1))
    sharpe = float(np.mean(rv) / sd * math.sqrt(252)) if sd > 0 else np.nan
    peak = np.maximum.accumulate(eq)
    maxdd = float(np.max(1 - eq / peak))
    out = {"n_days": int(n), "total_ret_pct": round(total * 100, 2),
           "ann_ret_pct": round(ann * 100, 2) if ann == ann else None,
           "sharpe": round(sharpe, 3) if sharpe == sharpe else None,
           "maxdd_pct": round(maxdd * 100, 2)}
    if bench_r is not None:
        bv = bench_r.reindex(r.index).ffill().fillna(0.0).values
        beq = np.cumprod(1.0 + bv)
        btot = float(beq[-1] - 1.0)
        out["bench_total_ret_pct"] = round(btot * 100, 2)
        out["excess_pp"] = round((total - btot) * 100, 2)
        bsd = float(np.std(bv, ddof=1))
        out["bench_sharpe"] = round(
            float(np.mean(bv) / bsd * math.sqrt(252)), 3) if bsd > 0 \
            else None
    return out


def era_perf(r, bench_r, start):
    rr = r[r.index >= pd.Timestamp(start)]
    med = rr.index[len(rr) // 2]
    return {"split": str(med.date()),
            "e1": perf_stats(rr[rr.index <= med], bench_r),
            "e2": perf_stats(rr[rr.index > med], bench_r)}


def run_b5_tom_overlay(cal, bench, bench_px, tickers, TRW, score52,
                       rng):
    """Baseline V0 via mfs.simulate_np + gated variants."""
    bench_simple = pd.Series(np.expm1(bench["ret"].reindex(cal).values),
                             index=cal).fillna(0.0)
    # ---- V0 baseline (gauntlet primary, verbatim machinery) ----------
    rebal = ga.filter_rebal(cal, score52, ga.rebal_schedule(cal,
                                                         "monthend"))
    S = score52.reindex(index=cal, columns=tickers).to_numpy(float)
    led0, picks0, to0 = mfs.simulate_np(
        TRW, cal, S, rebal, bench_px, "top", FRAC, rng,
        cost_side=COST_SIDE)
    eq0 = led0.set_index("date")["eq"].astype(float)
    r0 = eq0.pct_change().fillna(0.0)
    r0 = r0[r0.index >= pd.Timestamp(SIM_START)]
    v0 = perf_stats(r0, bench_simple, start=SIM_START)
    res = {"V0_baseline": {"n_rebal": int(len(rebal)), "stats": v0,
                           "turnover_mean":
                           float(np.mean([t["turnover"] for t in to0]))
                           if to0 else None}}
    log(f"  V0: sharpe={v0['sharpe']} excess={v0.get('excess_pp')}pp "
        f"n_rebal={len(rebal)}")

    Sn = score52.reindex(index=cal, columns=tickers).to_numpy(float)
    out = {"baseline": res, "variants": {}}
    for mode in ("tom3", "tom4"):
        for cs, tag in ((COST_SIDE, "net"), (0.0, "gross"),
                        (0.0075, "stress")):
            r, diag = tom_gated_sim(TRW, cal, Sn, cs, mode)
            rn = r[r.index >= pd.Timestamp(SIM_START)]
            st = perf_stats(rn, bench_simple, start=SIM_START)
            st["delta_sharpe_vs_V0"] = round(
                st["sharpe"] - v0["sharpe"], 3) \
                if st.get("sharpe") is not None \
                and v0.get("sharpe") is not None else None
            st["era"] = era_perf(r, bench_simple, SIM_START)
            out["variants"][f"{mode}_{tag}"] = {"stats": st, **diag}
            log(f"  {mode}_{tag}: sharpe={st.get('sharpe')} "
                f"dSharpe={st['delta_sharpe_vs_V0']} "
                f"excess={st.get('excess_pp')}pp "
                f"ann={st.get('ann_ret_pct')}% nwin={diag['n_windows']}")
    return out


# ------------------------------------------------------------------ B6
def policy_rate_series(bot_csv):
    """Monthly policy-rate level Series (index = month start)."""
    df = pd.read_csv(bot_csv, dtype={"period": str})
    lab = df["row_label"].astype(str)
    cand = df[lab.str.contains("policy rate", case=False, na=False)]
    if cand.empty:
        cand = df[lab.str.contains("policy", case=False, na=False)]
    per = pd.to_datetime(cand["period"] + "-01", errors="coerce")
    val = pd.to_numeric(cand["value"], errors="coerce")
    ser = pd.Series(val.values, index=per).dropna() \
        .groupby(level=0).mean().sort_index()
    return ser


def run_b6_bot_regime(frames, bot_csv, B=2000, rng=None):
    """H2 near52w sort frames split by BOT policy-rate 6m regime."""
    rng = rng or np.random.default_rng(SEED)
    rate = policy_rate_series(bot_csv)
    rows = []
    for f in frames:
        lab = sw.decile_labels(f["sig"])
        fe = f["fwd_exc"]
        d10 = float(np.mean(fe[lab == 9]))
        d1 = float(np.mean(fe[lab == 0]))
        rows.append({"date": pd.Timestamp(f["date"]),
                     "d10_exc": d10, "spread": d10 - d1,
                     "mean_exc": float(np.mean(fe))})
    df = pd.DataFrame(rows).sort_values("date")
    reg = []
    for d in df["date"]:
        upto = rate[rate.index <= d]
        if len(upto) < 7:
            reg.append(np.nan)
            continue
        delta = float(upto.iloc[-1] - upto.iloc[-7])
        reg.append(1.0 if delta > 0 else (-1.0 if delta < 0 else 0.0))
    df["regime"] = reg
    cov = df.dropna(subset=["regime"]).copy()
    res = {"n_frames": int(len(df)), "n_covered": int(len(cov)),
           "coverage_span": [str(cov.date.min().date()),
                             str(cov.date.max().date())],
           "rate_span": [str(rate.index.min().date()),
                         str(rate.index.max().date())],
           "rate_n_months": int(len(rate))}
    for stat in ("d10_exc", "spread", "mean_exc"):
        sub = cov[cov.regime != 0]
        r_up = sub.loc[sub.regime > 0, stat]
        r_dn = sub.loc[sub.regime < 0, stat]
        r_st = cov.loc[cov.regime == 0, stat]
        inter = float(r_up.mean() - r_dn.mean()) \
            if len(r_up) and len(r_dn) else np.nan
        med = sub["date"].median() if len(sub) else pd.NaT
        halves = {}
        for half, m in (("e1", sub.date <= med),
                        ("e2", sub.date > med)):
            s = sub[m]
            a = s.loc[s.regime > 0, stat]
            b = s.loc[s.regime < 0, stat]
            halves[half] = {"n_up": int(len(a)), "n_dn": int(len(b)),
                            "diff": float(a.mean() - b.mean())
                            if len(a) and len(b) else np.nan}
        plac = np.empty(B)
        labs = sub["regime"].values.copy()
        vals = sub[stat].values.astype(float)
        med_ts = sub["date"].median() if len(sub) else None
        m_e1 = (sub["date"] <= med_ts).values if len(sub) else None
        m_e2 = ~m_e1 if m_e1 is not None else None
        for b in range(B):
            perm = labs.copy()
            if m_e1 is not None:
                perm[m_e1] = rng.permutation(perm[m_e1])
                perm[m_e2] = rng.permutation(perm[m_e2])
            up = vals[perm > 0]
            dn = vals[perm < 0]
            plac[b] = (np.mean(up) - np.mean(dn)) \
                if len(up) and len(dn) else np.nan
        finite = np.isfinite(plac)
        res[stat] = {
            "rising_mean": float(r_up.mean()) if len(r_up) else np.nan,
            "falling_mean": float(r_dn.mean()) if len(r_dn) else np.nan,
            "steady_mean": float(r_st.mean()) if len(r_st) else np.nan,
            "n_rising": int(len(r_up)), "n_falling": int(len(r_dn)),
            "n_steady": int(len(r_st)),
            "interaction": inter,
            "p_placebo_two": float(
                (1 + np.sum(np.abs(plac[finite])
                            >= abs(inter)))
                / (int(finite.sum()) + 1))
            if np.isfinite(inter) else np.nan,
            "plac_std": float(np.nanstd(plac)),
            "era": halves}
    cov.to_csv(os.path.join(OUT, "breadth_sweep_b6_regime_frames.csv"),
               index=False)
    return res


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--only", default=None)
    a = ap.parse_args()
    quick = a.quick
    B = 100 if quick else 2000
    only = set(a.only.split(",")) if a.only else None
    want = lambda k: not only or k in only
    rng = np.random.default_rng(SEED)

    reg = yaml.safe_load(open(REGYML))
    results = {"registered": REGYML, "seed": SEED, "B": B}

    log("loading SET index + breadth...")
    setdf = load_set()
    cal = setdf.index
    br = load_breadth_raw(cal)
    exc_by_F = {}
    for F in (5, 21):
        exc_by_F[F] = fwd_excess(setdf["close"], F)[0]
    log(f"  cal={len(cal)} days {cal[0].date()}..{cal[-1].date()} "
        f"breadth-valid={int(br['valid'].sum())}")

    if want("B1") or want("B2") or want("B3"):
        log("B1-B3 breadth index tests...")
        results.update(run_breadth_index_tests(
            br, setdf, exc_by_F, B, rng, only))

    if want("B4"):
        log("B4 turnover-value regime (panel-derived TV)...")
        TV = traded_value_panel(cal)
        (res4, tv_m, ztv, pos21_by_mask,
         calx) = run_b4_turnover_value(setdf, br, TV, B, rng)
        # secondary: next-21td index excess at spike month-ends
        exc21 = exc_by_F[21].values
        sec = {}
        for name, pos21 in pos21_by_mask.items():
            ev = np.array(pos21, dtype=int)
            pool = np.flatnonzero(
                br["valid"].values & np.isfinite(exc21))
            sec[name] = anchor_test(exc21, ev, pool, 21, B, rng, cal,
                                    "two")
        res4["secondary_fwd21"] = sec
        # mktstat cross-check (2026 overlap, appendix)
        try:
            ms = pd.read_csv(MKTSTAT_CSV, dtype={"period": str})
            ms = ms[(ms.market == "SET")
                    & (ms.section == "Total Turnover1")
                    & (ms.item.str.contains("Value", na=False))
                    & (ms.period.str.contains("-", na=False))]
            ms["ym"] = pd.to_datetime(ms["period"] + "-01",
                                      errors="coerce")
            msv = pd.to_numeric(ms["value"], errors="coerce") \
                .groupby(ms["ym"]).sum()
            # align on calendar month (tv_m is month-END indexed)
            tv_p = tv_m.copy()
            tv_p.index = tv_p.index.to_period("M")
            msv_p = msv.copy()
            msv_p.index = msv_p.index.to_period("M")
            both = pd.concat([tv_p.rename("panel"),
                              msv_p.rename("mktstat")], axis=1) \
                .dropna()
            if len(both) >= 3:
                res4["mktstat_xcheck"] = {
                    "n_overlap": int(len(both)),
                    "corr": float(both["panel"].corr(
                        both["mktstat"])),
                    "panel_sum": float(both["panel"].sum()),
                    "mktstat_sum": float(both["mktstat"].sum()),
                    "note": "panel TV = lab-universe (291 names) vs "
                            "official whole-market — levels differ; "
                            "rank correlation is the check"}
        except Exception as e:
            res4["mktstat_xcheck"] = {"error": str(e)}
        tv_m.to_csv(os.path.join(OUT, "breadth_sweep_b4_monthly_tv.csv"))
        ztv.to_csv(os.path.join(OUT, "breadth_sweep_b4_ztv.csv"))
        results["B4_turnover_value"] = res4

    if want("B5") or want("B6"):
        log("loading PIT panel + mfs universe for B5/B6...")
        P, R, V, calp, bench = sw.load_panel(tr=True)
        bench_px = bench["close"].reindex(calp).ffill()
        log(f"  panel {P.shape[1]} syms x {len(calp)} days")
        panels, native, first, last = mfs.load_universe(
            os.path.join(GOLD, "set_pit_stocks_tr"),
            pd.Series(bench_px.values, index=calp))
        tickers = list(panels["trp"].columns)
        TRW = panels["trp"].to_numpy(dtype=float)
        hist = P.notna().cumsum()
        elig = ga.elig_matrix((first, last), calp, tickers)
        scores = ga.score_panels(P, R, calp, elig, hist)
        for k in scores:
            scores[k] = scores[k].reindex(columns=tickers)
        score52 = scores["H2_near52w"]

        if want("B5"):
            log("B5 TOM overlay on H2 52w-high sim...")
            results["B5_tom_overlay"] = run_b5_tom_overlay(
                calp, bench, bench_px, tickers, TRW, score52, rng)

        if want("B6"):
            log("B6 BOT rate regime interaction...")
            bench_ret = bench["ret"].reindex(calp)
            frames = sw.build_sort_frame(P, R, calp, bench_ret,
                                         "near52w", 21)
            results["B6_bot_regime"] = run_b6_bot_regime(
                frames, BOT_CSV, B=B, rng=rng)

    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "breadth_sweep_summary.json"), "w") as fh:
        json.dump(results, fh, indent=1, default=str)
    log("wrote", os.path.join(OUT, "breadth_sweep_summary.json"))


if __name__ == "__main__":
    main()
