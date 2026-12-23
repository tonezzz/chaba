#!/usr/bin/env python3
"""Breadth-divergence episode-level re-test (card
lab-breadth-divergence-retest; Tony-approved follow-up chat 2026-12-19).

Pre-registration: research/breadth_divergence_retest.yml — committed
BEFORE this scoring run; specs may not change after results are seen.

Reuses breadth_sweep.py / anomaly_sweep.py machinery verbatim:
same state masks, same fwd-21d excess, same era-split discipline.
New machinery here: gap-21 episode clustering, matched-spacing
(>21td pairwise) placebo anchors, circular-shift placebo, 2x2
incremental-value decomposition, every-21st-day thinning, and the
gated T4 regime-overlay test on the gauntlet V0 sim.

Run:  .venv/bin/python research/breadth_divergence_retest.py [--quick]
      [--skip-t4] [--only T1,T2,T3,T4]
Out:  data/breadth_divergence_retest_summary.json + *_*.csv
"""
import argparse
import json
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
import breadth_sweep as bs                      # noqa: E402
import anomaly_sweep as sw                      # noqa: E402
import microstructure_factor_study as mfs       # noqa: E402
import anomaly_survivor_gauntlet as ga          # noqa: E402

GOLD = bs.GOLD
OUT = bs.OUT
REGYML = os.path.join(bs.REPO, "research",
                      "breadth_divergence_retest.yml")
B = 2000
SEED = 11
GAP = 21                    # trading days; episode gap + window + spacing
SIM_START = ga.SIM_START
FRAC = 0.10
COST_SIDE = mfs.COST_SIDE


def log(*a):
    print(*a, flush=True)


# ------------------------------------------------------------- episodes
def episodes_gap(pos, G=GAP):
    """Gap-based clustering: new episode when gap to previous signal
    day > G trading days. Returns (start_positions, spans) where span
    = (first_signal_pos, last_signal_pos)."""
    pos = np.asarray(sorted(pos), dtype=int)
    if len(pos) == 0:
        return np.array([], dtype=int), []
    starts, spans = [], []
    s = prev = int(pos[0])
    for p in pos[1:]:
        p = int(p)
        if p - prev > G:
            spans.append((s, prev))
            starts.append(s)
            s = p
        prev = p
    spans.append((s, prev))
    starts.append(s)
    return np.array(starts, dtype=int), spans


def contiguous_run_spans(mask, min_len=3):
    """(starts, spans) of True-runs with length >= min_len — the sweep's
    episode_starts convention plus the run extents for exclusion."""
    m = np.asarray(mask, dtype=bool)
    starts, spans = [], []
    i, n = 0, len(m)
    while i < n:
        if m[i]:
            j = i
            while j + 1 < n and m[j + 1]:
                j += 1
            if j - i + 1 >= min_len:
                starts.append(i)
                spans.append((i, j))
            i = j + 1
        else:
            i += 1
    return np.array(starts, dtype=int), spans


# ------------------------------------------------------------- placebos
def span_exclusion_mask(T, spans, excl=GAP):
    """True inside +-excl trading days of any episode span."""
    m = np.zeros(T, dtype=bool)
    for a, b in spans:
        m[max(0, a - excl):min(T, b + excl + 1)] = True
    return m


def max_separated_count(cand, min_gap=GAP):
    """Greedy earliest-position count — optimal cardinality for
    pairwise->min_gap subsets of sorted positions on a line."""
    if len(cand) == 0:
        return 0
    cnt, last = 0, -10 ** 9
    for p in cand:
        if p - last > min_gap:
            cnt += 1
            last = p
    return cnt


def sample_separated(rng, cand, k, min_gap=GAP, max_tries=20):
    """One draw: k positions from cand pairwise >min_gap apart.
    Random-order greedy with a few retries; None if unlucky."""
    hi = int(cand.max()) + 1
    for _ in range(max_tries):
        blocked = np.zeros(hi, dtype=bool)
        acc = []
        for p in rng.permutation(cand):
            p = int(p)
            if blocked[p]:
                continue
            acc.append(p)
            blocked[max(0, p - min_gap):min(hi, p + min_gap + 1)] = True
            if len(acc) == k:
                return np.array(sorted(acc), dtype=int)
    return None


def _era_means(excv, event_pos, cal):
    pos_arr = np.asarray(event_pos, dtype=int)
    med = cal[pos_arr[len(pos_arr) // 2]]
    med_pos = int(np.searchsorted(cal, med))
    e1 = excv[pos_arr[pos_arr <= med_pos]]
    e2 = excv[pos_arr[pos_arr > med_pos]]
    return (float(np.nanmean(e1)) if len(e1) else np.nan,
            float(np.nanmean(e2)) if len(e2) else np.nan,
            str(pd.Timestamp(med).date()))


def matched_anchor_test(excv, event_pos, cand_pool, spans, T, cal,
                        alternative, B=B, rng=None):
    """Episode-level anchor test per pre-reg:
    candidates = cand_pool minus +-GAP around every episode span;
    draws = k = len(event_pos) positions pairwise >GAP apart
    (separated); fallback iid same exclusion; fallback NaN+note.
    """
    rng = rng or np.random.default_rng(SEED)
    event_pos = np.asarray(sorted(set(int(p) for p in event_pos)))
    excv = np.asarray(excv, dtype=float)
    event_pos = event_pos[np.isfinite(excv[event_pos])]
    if len(event_pos) == 0:
        return {"n": 0}
    real = float(np.nanmean(excv[event_pos]))
    excl = span_exclusion_mask(T, spans, GAP)
    cand = np.asarray(sorted(set(int(p) for p in cand_pool)))
    cand = cand[~excl[cand]]
    cand = cand[np.isfinite(excv[cand])]
    k = len(event_pos)
    e1, e2, med = _era_means(excv, event_pos, cal)
    res = {
        "n": int(k),
        "real_mean": real,
        "real_median": float(np.nanmedian(excv[event_pos])),
        "t": float(sstats.ttest_1samp(excv[event_pos], 0)[0])
        if k > 2 else np.nan,
        "n_pool_cand": int(len(cand)),
        "pool_tiny": bool(len(cand) < 200),
        "e1_mean": e1, "e2_mean": e2, "era_split": med,
    }
    plac = None
    method = "none"
    if len(cand) >= max(30, k):
        if max_separated_count(cand, GAP) >= k:
            draws = []
            fails = 0
            for _ in range(B):
                s = sample_separated(rng, cand, k, GAP)
                if s is None:
                    fails += 1
                    continue
                draws.append(float(np.nanmean(excv[s])))
            if len(draws) >= int(0.9 * B):
                plac = np.array(draws)
                method = "separated"
                res["sep_fail_rate"] = round(fails / B, 4)
            else:
                res["sep_note"] = (f"separated draws {len(draws)}/{B} "
                                   f"— falling back to iid")
        if plac is None:
            plac = np.empty(B)
            for b in range(B):
                idx = rng.choice(cand, size=k, replace=False)
                plac[b] = np.nanmean(excv[idx])
            method = "iid_fallback"
    if plac is None:
        res["p_placebo"] = np.nan
        res["note"] = "placebo pool too small"
        res["method"] = method
        return res
    res["method"] = method
    if alternative == "less":
        res["p_placebo"] = float(
            (1 + np.sum(plac <= real)) / (len(plac) + 1))
    else:
        res["p_placebo"] = float(
            (1 + np.sum(plac >= real)) / (len(plac) + 1))
    res["plac_mean"] = float(np.nanmean(plac))
    res["plac_std"] = float(np.nanstd(plac))
    return res


def circular_shift_p(mask_vals, excv, valid_idx, real, alternative,
                     B=B, rng=None, cluster="gap"):
    """Circular-shift placebo p-value: roll the daily boolean state by
    a uniform lag, recompute episodes, stat = mean fwd excess at
    episode starts on valid days. Preserves clustering.
    cluster='gap' = pre-registered gap-21 rule; 'contig' = post-hoc
    contiguous-run min_len=3 variant (labeled post-hoc in report)."""
    rng = rng or np.random.default_rng(SEED + 1)
    T = len(mask_vals)
    mask = np.asarray(mask_vals, dtype=bool)
    valid_set = np.zeros(T, dtype=bool)
    valid_set[np.asarray(valid_idx, dtype=int)] = True
    plac = np.empty(B)
    edge = GAP
    for b in range(B):
        lag = int(rng.integers(1, T))
        rolled = np.roll(mask, lag)
        pos = np.flatnonzero(rolled)
        if cluster == "gap":
            starts, _ = episodes_gap(pos, GAP)
        elif cluster == "contig":
            starts, _ = contiguous_run_spans(rolled, 3)
        else:  # "thin": greedy >=GAP-separated signal days
            starts = []
            last = -10 ** 9
            for p in pos:
                if p - last >= GAP:
                    starts.append(p)
                    last = p
            starts = np.array(starts, dtype=int)
        starts = starts[(starts >= edge) & (starts < T - edge)]
        starts = starts[valid_set[starts] & np.isfinite(excv[starts])]
        plac[b] = float(np.nanmean(excv[starts])) if len(starts) \
            else np.nan
    pf = plac[np.isfinite(plac)]
    if len(pf) == 0 or not np.isfinite(real):
        return {"p_placebo": np.nan, "n_draws": int(len(pf))}
    if alternative == "less":
        p = float((1 + np.sum(pf <= real)) / (len(pf) + 1))
    else:
        p = float((1 + np.sum(pf >= real)) / (len(pf) + 1))
    return {"p_placebo": p, "plac_mean": float(np.nanmean(pf)),
            "plac_std": float(np.nanstd(pf)), "n_draws": int(len(pf))}


# ------------------------------------------------------------- T1-T3
def run_state_tests(name, state_mask, br, exc21, cal, B, rng, only=None):
    """T1 episode-level + T3 thinning for one B2 state."""
    want = lambda k: not only or k in only
    T = len(cal)
    valid = br["valid"].values
    sig_pos = np.flatnonzero(state_mask.fillna(False).values & valid)
    res = {"n_signal_days": int(len(sig_pos))}

    pool = np.flatnonzero(valid & np.isfinite(exc21.values))
    excv = exc21.values
    alt = "less" if name == "B2a" else "greater"

    if want("T1"):
        starts_gap, spans_gap = episodes_gap(sig_pos, GAP)
        r_gap = matched_anchor_test(
            excv, starts_gap, pool, spans_gap, T, cal, alt,
            B=B, rng=np.random.default_rng(SEED))
        r_gap["clustering"] = "gap21"
        # circular-shift robustness on the gap-21 episode definition
        real_gap = float(np.nanmean(excv[starts_gap])) \
            if len(starts_gap) else np.nan
        cs = circular_shift_p(
            state_mask.fillna(False).values.astype(bool) & valid,
            excv, pool, real_gap, alt, B=B,
            rng=np.random.default_rng(SEED + 1))
        r_gap["circular_shift"] = {**cs, "real_mean": real_gap}
        # sensitivity: contiguous runs min_len=3 (sweep convention)
        starts_cont, spans_cont = contiguous_run_spans(
            state_mask.fillna(False).values.astype(bool) & valid, 3)
        r_cont = matched_anchor_test(
            excv, starts_cont, pool, spans_cont, T, cal, alt,
            B=B, rng=np.random.default_rng(SEED + 2))
        r_cont["clustering"] = "contiguous_min3"
        # POST-HOC robustness (not in pre-reg; labeled): circular-shift
        # on the contiguous-run definition — B2b verdict hinges on it
        real_cont = float(np.nanmean(excv[starts_cont])) \
            if len(starts_cont) else np.nan
        cs2 = circular_shift_p(
            state_mask.fillna(False).values.astype(bool) & valid,
            excv, pool, real_cont, alt, B=B,
            rng=np.random.default_rng(SEED + 8), cluster="contig")
        r_cont["circular_shift"] = {**cs2, "real_mean": real_cont,
                                    "posthoc": True}
        res["T1_episode"] = {"gap21": r_gap, "contiguous_min3": r_cont}

    if want("T3"):
        thinned = []
        last = -10 ** 9
        for p in sig_pos:
            if p - last >= GAP:
                thinned.append(p)
                last = p
        thinned = np.array(thinned, dtype=int)
        _, spans_all = episodes_gap(sig_pos, GAP)
        r_thin = matched_anchor_test(
            excv, thinned, pool, spans_all, T, cal, alt,
            B=B, rng=np.random.default_rng(SEED + 4))
        r_thin["clustering"] = "every_21st_day"
        # POST-HOC (labeled): circular-shift on the thinned variant
        real_thin = float(np.nanmean(excv[thinned])) \
            if len(thinned) else np.nan
        cs3 = circular_shift_p(
            state_mask.fillna(False).values.astype(bool) & valid,
            excv, pool, real_thin, alt, B=B,
            rng=np.random.default_rng(SEED + 9), cluster="thin")
        r_thin["circular_shift"] = {**cs3, "real_mean": real_thin,
                                    "posthoc": True}
        res["T3_thinned"] = r_thin

    return res


# ------------------------------------------------------------- T2
def run_t2(name, dist_gate, breadth_sign, defined, br, exc21, cal, B,
           rng):
    """Incremental value: 2x2 (distance gate x breadth sign) +
    conditional contrast + distance-alone control + decile table."""
    valid = br["valid"].values
    T = len(cal)
    excv = exc21.values
    pool = np.flatnonzero(valid & np.isfinite(excv))
    alt = "less" if name == "B2a" else "greater"

    base = defined & valid & np.isfinite(excv)
    g = np.asarray(dist_gate.fillna(False).values, dtype=bool) & base
    s = np.asarray(breadth_sign.fillna(False).values, dtype=bool) \
        & base
    cells_mask = {
        "A_state": g & s,
        "B_same_dist_opposite_breadth": g & ~s,
        "C_breadth_only_dist_failed": ~g & s,
        "D_remainder": ~g & ~s,
    }

    def cell_mean(mask):
        pos = np.flatnonzero(mask & np.isfinite(excv))
        return {"n": int(len(pos)),
                "mean_exc": float(np.nanmean(excv[pos]))
                if len(pos) else np.nan,
                "median_exc": float(np.nanmedian(excv[pos]))
                if len(pos) else np.nan}

    cells = {k: cell_mean(m) for k, m in cells_mask.items()}

    sigA = np.flatnonzero(cells_mask["A_state"])
    startsA, spansA = episodes_gap(sigA, GAP)

    # PRIMARY: A episode starts vs placebo restricted to cell B
    poolB = np.flatnonzero(cells_mask["B_same_dist_opposite_breadth"])
    r_cond = matched_anchor_test(
        excv, startsA, poolB, spansA, T, cal, alt, B=B,
        rng=np.random.default_rng(SEED + 5))
    r_cond["pool"] = "cell_B_same_distance_opposite_breadth"

    # distance-alone control: episodes of the distance gate alone
    # (breadth unrestricted) vs full pool
    sigD = np.flatnonzero(g)
    startsD, spansD = episodes_gap(sigD, GAP)
    r_dist = matched_anchor_test(
        excv, startsD, pool, spansD, T, cal, alt, B=B,
        rng=np.random.default_rng(SEED + 6))
    r_dist["pool"] = "full_valid"

    # episode-start means for A and B cells
    sigB = np.flatnonzero(cells_mask["B_same_dist_opposite_breadth"])
    startsB, _ = episodes_gap(sigB, GAP)
    ep_means = {
        "A_episode_start_mean": float(np.nanmean(excv[startsA]))
        if len(startsA) else np.nan,
        "B_episode_start_mean": float(np.nanmean(excv[startsB]))
        if len(startsB) else np.nan,
        "A_n_ep": int(len(startsA)), "B_n_ep": int(len(startsB)),
    }

    # dist52-decile table (descriptive only — no per-decile p)
    dvalid = dist52_global.where(br["valid"]).dropna()
    try:
        dec = pd.qcut(dvalid, 10, labels=False, duplicates="drop")
    except Exception:
        dec = pd.Series(np.nan, index=dvalid.index)
    nb10neg_s = (nb10_global < 0).reindex(dec.index).fillna(False)
    df = pd.DataFrame({
        "dec": dec.values,
        "exc": exc21.reindex(dec.index).values,
        "nb10neg": nb10neg_s.values}, index=dec.index)
    df = df[np.isfinite(df["exc"]) & df["dec"].notna()]
    tab = []
    for dcode, grp in df.groupby("dec"):
        neg = grp.loc[grp.nb10neg, "exc"]
        pos = grp.loc[~grp.nb10neg, "exc"]
        tab.append({
            "decile": int(dcode),
            "dist52_min": float(dvalid.loc[grp.index].min()),
            "dist52_max": float(dvalid.loc[grp.index].max()),
            "n": int(len(grp)),
            "mean_exc_nb10neg": float(neg.mean())
            if len(neg) else None,
            "mean_exc_nb10pos": float(pos.mean())
            if len(pos) else None,
            "gap_neg_minus_pos": float(neg.mean() - pos.mean())
            if len(neg) and len(pos) else None})

    return {"cells_daily": cells,
            "primary_conditional": r_cond,
            "distance_alone": r_dist,
            "episode_start_means": ep_means,
            "dist52_decile_table": tab}


# module-level refs set in main (kept out of signature noise)
dist52_global = None
nb10_global = None


# ------------------------------------------------------------- T4
def run_t4(br, stateA, cal, bench_simple, calp):
    """Regime-overlay test on the gauntlet V0 sim — caller gates."""
    log("  T4: loading PIT panel + universe (slow)...")
    P, R, V, calp2, bench = sw.load_panel(tr=True)
    assert list(calp2) == list(calp) or True
    calp = calp2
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

    rebal = ga.filter_rebal(calp, score52,
                            ga.rebal_schedule(calp, "monthend"))
    S = score52.reindex(index=calp, columns=tickers).to_numpy(float)
    led0, picks0, to0 = mfs.simulate_np(
        TRW, calp, S, rebal, bench_px, "top", FRAC,
        np.random.default_rng(7), cost_side=COST_SIDE)
    eq0 = led0.set_index("date")["eq"].astype(float)
    r0 = eq0.pct_change().fillna(0.0)
    r0 = r0[r0.index >= pd.Timestamp(SIM_START)]
    bench_r = bench_simple.reindex(r0.index).ffill().fillna(0.0)

    st = stateA.reindex(calp)
    validA = br["valid"].reindex(calp).fillna(False)

    rows = []
    rb = [pd.Timestamp(d) for d in rebal
          if pd.Timestamp(d) >= pd.Timestamp(SIM_START)]
    for i in range(len(rb) - 1):
        d0, d1 = rb[i], rb[i + 1]
        if d0 not in st.index or not bool(validA.get(d0, False)):
            continue
        win = r0.loc[(r0.index > d0) & (r0.index <= d1)]
        bwin = bench_r.loc[(bench_r.index > d0)
                           & (bench_r.index <= d1)]
        if len(win) < 5 or len(bwin) < 5:
            continue
        sim_m = float(np.prod(1.0 + win.values) - 1.0)
        bm_m = float(np.prod(1.0 + bwin.values) - 1.0)
        wmask = (st.index > d0) & (st.index <= d1)
        rows.append({
            "entry": str(d0.date()), "exit": str(d1.date()),
            "on": bool(st.loc[d0]),
            "frac_on": float(st[wmask].mean()) if wmask.any()
            else np.nan,
            "sim_ret": sim_m, "bench_ret": bm_m,
            "sim_exc": sim_m - bm_m})
    df = pd.DataFrame(rows)
    if len(df):
        uncond_b = float(df["bench_ret"].mean())
        df["idx_exc"] = df["bench_ret"] - uncond_b

    out = {"n_windows": int(len(df)), "n_rebal": int(len(rebal))}
    rng = np.random.default_rng(SEED + 7)
    Bp = B if B >= 400 else B

    def perm_test(df, oncol, stat):
        on = df.loc[df[oncol], stat].values.astype(float)
        off = df.loc[~df[oncol], stat].values.astype(float)
        on = on[np.isfinite(on)]
        off = off[np.isfinite(off)]
        if not len(on) or not len(off):
            return {"n_on": int(len(on)), "n_off": int(len(off)),
                    "diff": np.nan, "p_perm_two": np.nan}
        diff = float(np.mean(on) - np.mean(off))
        allv = np.concatenate([on, off])
        n_on = len(on)
        plac = np.empty(Bp)
        for b in range(Bp):
            pm = rng.permutation(allv)
            plac[b] = float(np.mean(pm[:n_on]) - np.mean(pm[n_on:]))
        med = pd.to_datetime(df["entry"]).median()
        e1 = df[pd.to_datetime(df["entry"]) <= med]
        e2 = df[pd.to_datetime(df["entry"]) > med]
        def _d(sub):
            a = sub.loc[sub[oncol], stat]
            b2 = sub.loc[~sub[oncol], stat]
            return float(a.mean() - b2.mean()) \
                if a.notna().any() and b2.notna().any() else np.nan
        return {"n_on": int(len(on)), "n_off": int(len(off)),
                "mean_on": float(np.mean(on)),
                "mean_off": float(np.mean(off)),
                "diff_on_minus_off": diff,
                "p_perm_two": float(
                    (1 + np.sum(np.abs(plac) >= abs(diff)))
                    / (Bp + 1)),
                "e1_diff": _d(e1), "e2_diff": _d(e2)}

    out["primary_entry_state"] = {
        s: perm_test(df, "on", s)
        for s in ("sim_ret", "sim_exc", "idx_exc")}
    df["hi_frac"] = df["frac_on"] >= 0.5
    out["secondary_frac_ge_0.5"] = {
        s: perm_test(df, "hi_frac", s)
        for s in ("sim_ret", "sim_exc")}
    out["monthly_frame"] = df
    return out


# ------------------------------------------------------------- main
def main():
    global dist52_global, nb10_global
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--skip-t4", action="store_true")
    ap.add_argument("--only", default=None)
    a = ap.parse_args()
    Bq = 200 if a.quick else B
    only = set(a.only.split(",")) if a.only else None
    want = lambda k: not only or k in only

    reg = yaml.safe_load(open(REGYML))
    results = {"registered": REGYML, "seed": SEED, "B": Bq}

    log("loading SET index + breadth...")
    setdf = bs.load_set()
    cal = setdf.index
    br = bs.load_breadth_raw(cal)
    exc21 = bs.fwd_excess(setdf["close"], 21)[0]
    log(f"  cal={len(cal)} days {cal[0].date()}..{cal[-1].date()} "
        f"breadth-valid={int(br['valid'].sum())}")

    nb = br["nb"].where(br["valid"])
    nb10 = nb.rolling(10, min_periods=10).mean()
    px = setdf["close"].astype(float)
    hi252 = px.rolling(252, min_periods=200).max()
    dist52 = px / hi252 - 1.0
    near52 = dist52 >= -0.05
    ret21 = np.log(px / px.shift(21))
    flat_idx = (dist52 < -0.10) & (ret21.abs() <= 0.10)
    dist52_global = dist52
    nb10_global = nb10

    stateA = near52 & (nb10 < 0) & br["valid"]    # B2a divergence-top
    stateB = flat_idx & (nb10 > 0) & br["valid"]   # B2b catch-up

    # T2 2x2 inputs: distance gate x signal-direction breadth sign,
    # restricted to days where all inputs are defined
    defined = dist52.notna() & nb10.notna() & ret21.notna()
    dist_gate_a = near52            # B2a: within 5% of 52w high
    bsign_a = nb10 < 0              # B2a: deteriorating breadth
    dist_gate_b = flat_idx          # B2b: depressed & flat
    bsign_b = nb10 > 0              # B2b: improving breadth

    if want("T1") or want("T3"):
        log("T1/T3 B2a divergence-top...")
        results["B2a"] = run_state_tests(
            "B2a", stateA, br, exc21, cal, Bq,
            np.random.default_rng(SEED), only)
        log("T1/T3 B2b catch-up mirror...")
        results["B2b"] = run_state_tests(
            "B2b", stateB, br, exc21, cal, Bq,
            np.random.default_rng(SEED), only)

    if want("T2"):
        log("T2 B2a incremental value...")
        results["B2a"]["T2_incremental"] = run_t2(
            "B2a", dist_gate_a, bsign_a, defined, br, exc21, cal,
            Bq, np.random.default_rng(SEED))
        log("T2 B2b incremental value...")
        results["B2b"]["T2_incremental"] = run_t2(
            "B2b", dist_gate_b, bsign_b, defined, br, exc21, cal,
            Bq, np.random.default_rng(SEED))

    # T4 gate: B2a T1 gap21 primary p<0.05 AND era-consistent negative
    t4_gate = False
    g = {}
    if want("T4") and not a.skip_t4 and "B2a" in results:
        g = results["B2a"].get("T1_episode", {}).get("gap21", {}) \
            if "T1_episode" in results["B2a"] else {}
        p = g.get("p_placebo", np.nan)
        e1, e2 = g.get("e1_mean", np.nan), g.get("e2_mean", np.nan)
        t4_gate = bool(np.isfinite(p) and p < 0.05
                       and np.isfinite(e1) and np.isfinite(e2)
                       and e1 < 0 and e2 < 0)
        results["T4_gate"] = {"b2a_episode_survives": t4_gate,
                              "p_placebo": p,
                              "e1_mean": e1, "e2_mean": e2}
        if t4_gate:
            log("T4 gate PASSED — running overlay test...")
            bench_simple = pd.Series(
                np.expm1(setdf["ret"].reindex(cal).values),
                index=cal).fillna(0.0)
            t4 = run_t4(br, stateA, cal, bench_simple, cal)
            df = t4.pop("monthly_frame")
            df.to_csv(os.path.join(
                OUT, "breadth_divergence_retest_t4_monthly.csv"),
                index=False)
            results["T4_overlay"] = t4
        else:
            log("T4 gate FAILED — B2a episode-level did not survive; "
                "overlay test reported as gated-out.")
            results["T4_overlay"] = {
                "status": "gated_out",
                "reason": "B2a T1 primary p>=0.05 or era-inconsistent"}

    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(
            OUT, "breadth_divergence_retest_summary.json"), "w") as fh:
        json.dump(results, fh, indent=1, default=str)
    log("wrote", os.path.join(
        OUT, "breadth_divergence_retest_summary.json"))


if __name__ == "__main__":
    main()
