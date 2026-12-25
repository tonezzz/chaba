#!/usr/bin/env python3
"""Breadth momentum nb10 — pre-registered scoring run
(card lab-breadth-momentum-nb10; post-hoc motivation from the B2
divergence-retest T2 decomposition).

Pre-registration: research/breadth_momentum_nb10.yml — committed
BEFORE this scoring run (commit f4eb310115c); specs may not change
after results are seen.

Reuses breadth_divergence_retest.py machinery verbatim: gap-21
episodes, contiguous-run min_len=3, >=21td thinning, matched-spacing
(>21td pairwise) placebo anchors with span exclusion, and the
circular-shift placebo that preserves clustering — the honest null
for clustered daily-state signals. Adds: daily-mask circular-shift,
nb10 tercile magnitude table, Spearman + circular-shift correlation,
and the optional rolling-z nb10 variant.

Run:  python3 research/breadth_momentum_nb10.py [--quick] [--only T1,T2,T3,T4]
Out:  data/breadth_momentum_nb10_summary.json + *_*.csv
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
import breadth_divergence_retest as bdr         # noqa: E402

GOLD = bs.GOLD
OUT = bs.OUT
REGYML = os.path.join(bs.REPO, "research",
                      "breadth_momentum_nb10.yml")
B = 2000
SEED = 23
GAP = 21                    # trading days; episode gap + window + spacing
MIN_Z_DAYS = 500            # pre-reg T4 skip threshold


def log(*a):
    print(*a, flush=True)


# ------------------------------------------------------------- placebos
def circular_shift_daily_p(mask_vals, excv, valid_idx, real,
                            alternative, B=B, rng=None):
    """Circular-shift placebo on the RAW daily mask (T1): roll the
    boolean state by a uniform lag, stat = mean exc21 over shifted
    days that are breadth-valid with finite exc. Preserves clustering.
    """
    rng = rng or np.random.default_rng(SEED + 3)
    T = len(mask_vals)
    mask = np.asarray(mask_vals, dtype=bool)
    valid_set = np.zeros(T, dtype=bool)
    valid_set[np.asarray(valid_idx, dtype=int)] = True
    plac = np.empty(B)
    for b in range(B):
        lag = int(rng.integers(1, T))
        rolled = np.roll(mask, lag)
        sel = rolled & valid_set & np.isfinite(excv)
        plac[b] = float(np.nanmean(excv[sel])) if sel.sum() >= 30 \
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


def circular_shift_spearman(x, y, B=B, rng=None):
    """Spearman rho(x, y) with circular-shift null: roll y by a uniform
    lag, recompute rho on finite pairs. Preserves each series'
    marginal + autocorrelation structure."""
    rng = rng or np.random.default_rng(SEED + 5)
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    ok = np.isfinite(x) & np.isfinite(y)
    if ok.sum() < 100:
        return {"rho": np.nan, "p_placebo": np.nan, "n": int(ok.sum())}
    xs, ys = x[ok], y[ok]
    real = float(sstats.spearmanr(xs, ys).statistic)
    T = len(y)
    plac = np.empty(B)
    for b in range(B):
        lag = int(rng.integers(1, T))
        yr = np.roll(y, lag)
        okb = np.isfinite(x) & np.isfinite(yr)
        if okb.sum() < 100:
            plac[b] = np.nan
            continue
        plac[b] = float(sstats.spearmanr(x[okb], yr[okb]).statistic)
    pf = plac[np.isfinite(plac)]
    # two-sided: |rho| extremity
    p = float((1 + np.sum(np.abs(pf) >= abs(real))) / (len(pf) + 1)) \
        if len(pf) else np.nan
    return {"rho": real, "p_placebo": p, "n": int(ok.sum()),
            "n_draws": int(len(pf))}


# ------------------------------------------------------------- T1
def run_t1_daily(state_mask, br, exc21, cal, B, rng, alt, label):
    """Daily-state test: sweep anchor placebo (autocorr-suspect) +
    circular-shift on the raw daily mask (honest null)."""
    T = len(cal)
    valid = br["valid"].values
    sig_pos = np.flatnonzero(state_mask.fillna(False).values & valid)
    excv = exc21.values
    pool = np.flatnonzero(valid & np.isfinite(excv))
    mask_bool = state_mask.fillna(False).values.astype(bool) & valid
    res = {"n_signal_days": int(len(sig_pos))}
    if len(sig_pos) == 0:
        res["note"] = "no signal days"
        return res
    vals = excv[sig_pos]
    vals = vals[np.isfinite(vals)]
    res.update({
        "real_mean": float(np.nanmean(vals)),
        "real_median": float(np.nanmedian(vals)),
        "t": float(sstats.ttest_1samp(vals, 0)[0])
        if len(vals) > 2 else np.nan,
    })
    # era split at median date of signal days
    dates = cal[sig_pos]
    med = dates[len(dates) // 2]
    med_pos = int(np.searchsorted(cal, med))
    e1 = excv[sig_pos[sig_pos <= med_pos]]
    e2 = excv[sig_pos[sig_pos > med_pos]]
    res["e1_mean"] = float(np.nanmean(e1)) if len(e1) else np.nan
    res["e2_mean"] = float(np.nanmean(e2)) if len(e2) else np.nan
    res["era_split"] = str(pd.Timestamp(med).date())

    # sweep-convention anchor placebo (iid, flagged suspect)
    r_anchor = bs.anchor_test(excv, sig_pos, pool, GAP, B,
                              np.random.default_rng(SEED), cal, alt)
    res["anchor_iid"] = {k: r_anchor[k] for k in
                         ("n", "real_mean", "p_placebo", "plac_mean",
                          "plac_std", "n_pool_cand") if k in r_anchor}
    if "note" in r_anchor:
        res["anchor_iid"]["note"] = r_anchor["note"]

    # honest null: circular-shift on the daily mask
    res["circular_shift_daily"] = circular_shift_daily_p(
        mask_bool, excv, pool, res["real_mean"], alt, B=B,
        rng=np.random.default_rng(SEED + 3))
    return res


# ------------------------------------------------------------- T2
def _episode_variant(excv, sig_pos, pool, mask_bool, T, cal, alt,
                     cluster, B, seed_off):
    """One episode clustering x (matched anchor + circular shift)."""
    if cluster == "gap":
        starts, spans = bdr.episodes_gap(sig_pos, GAP)
    elif cluster == "contig":
        starts, spans = bdr.contiguous_run_spans(mask_bool, 3)
    else:  # thin: greedy >=GAP-separated signal days; exclusion spans
        # still come from the gap-21 episodes (retest T3 convention)
        starts_l, spans = [], []
        _, spans = bdr.episodes_gap(sig_pos, GAP)
        last = -10 ** 9
        for p in sig_pos:
            if p - last >= GAP:
                starts_l.append(p)
                last = p
        starts = np.array(starts_l, dtype=int)
    starts = np.asarray(starts, dtype=int)
    starts = starts[np.isfinite(excv[starts])] \
        if len(starts) else starts
    real = float(np.nanmean(excv[starts])) if len(starts) else np.nan
    out = {"n": int(len(starts))}
    if len(starts) == 0:
        out["note"] = "no episode starts"
        return out
    vals = excv[starts]
    out.update({
        "real_mean": real,
        "real_median": float(np.nanmedian(vals)),
        "t": float(sstats.ttest_1samp(vals, 0)[0])
        if len(vals) > 2 else np.nan,
    })
    dates = cal[starts]
    med = dates[len(dates) // 2]
    med_pos = int(np.searchsorted(cal, med))
    e1 = excv[starts[starts <= med_pos]]
    e2 = excv[starts[starts > med_pos]]
    out["e1_mean"] = float(np.nanmean(e1)) if len(e1) else np.nan
    out["e2_mean"] = float(np.nanmean(e2)) if len(e2) else np.nan
    out["era_split"] = str(pd.Timestamp(med).date())

    r_anchor = bdr.matched_anchor_test(
        excv, starts, pool, spans, T, cal, alt, B=B,
        rng=np.random.default_rng(SEED + seed_off))
    out["anchor"] = {k: r_anchor[k] for k in
                     ("n", "real_mean", "real_median", "t", "p_placebo",
                      "plac_mean", "plac_std", "n_pool_cand",
                      "pool_tiny", "method") if k in r_anchor}
    if "sep_note" in r_anchor:
        out["anchor"]["sep_note"] = r_anchor["sep_note"]
    if "note" in r_anchor:
        out["anchor"]["note"] = r_anchor["note"]

    out["circular_shift"] = bdr.circular_shift_p(
        mask_bool, excv, pool, real, alt, B=B,
        rng=np.random.default_rng(SEED + seed_off + 1),
        cluster=cluster)
    return out


def run_t2_episodes(state_mask, br, exc21, cal, B, alt, label):
    """T2 headline: gap-21 (primary) + contiguous + thinned, each with
    matched-spacing anchor AND circular-shift placebo."""
    T = len(cal)
    valid = br["valid"].values
    sig_pos = np.flatnonzero(state_mask.fillna(False).values & valid)
    excv = exc21.values
    pool = np.flatnonzero(valid & np.isfinite(excv))
    mask_bool = state_mask.fillna(False).values.astype(bool) & valid
    res = {"n_signal_days": int(len(sig_pos))}
    if len(sig_pos) == 0:
        res["note"] = "no signal days"
        return res
    res["gap21_primary"] = _episode_variant(
        excv, sig_pos, pool, mask_bool, T, cal, alt, "gap", B, 10)
    res["contiguous_min3"] = _episode_variant(
        excv, sig_pos, pool, mask_bool, T, cal, alt, "contig", B, 12)
    res["thinned_21d"] = _episode_variant(
        excv, sig_pos, pool, mask_bool, T, cal, alt, "thin", B, 14)
    return res


# ------------------------------------------------------------- T3
def run_t3_magnitude(nb10, br, exc21, cal):
    """nb10 tercile table + Spearman rho with circular-shift null."""
    valid = br["valid"].values
    excv = exc21.values
    defined = nb10.notna().values & valid & np.isfinite(excv)
    pos = np.flatnonzero(defined)
    if len(pos) < 300:
        return {"note": f"too few defined days: {len(pos)}"}
    x = nb10.values[pos].astype(float)
    y = excv[pos]
    dates = cal[pos]
    med = dates[len(dates) // 2]
    med_pos = int(np.searchsorted(cal, med))
    e1 = pos <= med_pos
    e2 = pos > med_pos

    # terciles by nb10 value
    try:
        terc = pd.Series(
            pd.qcut(x, 3, labels=False, duplicates="drop"),
            index=range(len(x)))
    except Exception:
        terc = pd.Series(np.nan, index=range(len(x)))
    tab = []
    for t in sorted(set(terc.dropna().astype(int))):
        m = (terc == t).values
        xv, yv = x[m], y[m]
        pp = pos[m]
        d = dates[m]
        md = d[len(d) // 2]
        mp = int(np.searchsorted(cal, md))
        h1 = pp <= mp
        tab.append({
            "tercile": int(t),
            "nb10_min": float(np.nanmin(xv)),
            "nb10_max": float(np.nanmax(xv)),
            "n": int(len(yv)),
            "mean_exc": float(np.nanmean(yv)),
            "median_exc": float(np.nanmedian(yv)),
            "e1_mean": float(np.nanmean(yv[h1]))
            if h1.any() else np.nan,
            "e2_mean": float(np.nanmean(yv[~h1]))
            if (~h1).any() else np.nan,
        })

    # Spearman overall + era halves + circ-shift p
    rho_all = circular_shift_spearman(x, y, B=B,
                                      rng=np.random.default_rng(SEED + 5))
    rho_e1 = sstats.spearmanr(x[e1], y[e1]).statistic \
        if e1.sum() > 30 else np.nan
    rho_e2 = sstats.spearmanr(x[e2], y[e2]).statistic \
        if e2.sum() > 30 else np.nan

    return {"n_defined": int(len(pos)),
            "era_split": str(pd.Timestamp(med).date()),
            "terciles": tab,
            "spearman": {**rho_all,
                         "e1_rho": float(rho_e1) if rho_e1 == rho_e1
                         else None,
                         "e2_rho": float(rho_e2) if rho_e2 == rho_e2
                         else None}}


# ------------------------------------------------------------- T4
def run_t4_zscore(nb10, br, exc21, cal, B):
    """Optional: rolling-z nb10 as continuous predictor."""
    valid = br["valid"].values
    excv = exc21.values
    mu = nb10.rolling(252, min_periods=126).mean()
    sd = nb10.rolling(252, min_periods=126).std()
    z = (nb10 - mu) / sd.where(sd > 0)
    defined = z.notna().values & valid & np.isfinite(excv)
    pos = np.flatnonzero(defined)
    if len(pos) < MIN_Z_DAYS:
        return {"status": "SKIPPED",
                "note": f"defined days {len(pos)} < {MIN_Z_DAYS}"}
    x = z.values[pos].astype(float)
    y = excv[pos]
    rho = circular_shift_spearman(x, y, B=B,
                                  rng=np.random.default_rng(SEED + 7))
    # top vs bottom z-tercile daily means
    try:
        terc = pd.Series(
            pd.qcut(x, 3, labels=False, duplicates="drop"),
            index=range(len(x)))
    except Exception:
        terc = pd.Series(np.nan, index=range(len(x)))
    means = {}
    for t in sorted(set(terc.dropna().astype(int))):
        m = (terc == t).values
        means[f"tercile_{int(t)}"] = {
            "n": int(m.sum()),
            "z_min": float(np.nanmin(x[m])),
            "z_max": float(np.nanmax(x[m])),
            "mean_exc": float(np.nanmean(y[m]))}
    return {"status": "ran", "n_defined": int(len(pos)),
            "spearman": rho, "tercile_means": means}


# ------------------------------------------------------------- verdict
def classify(sign, t2):
    """sign: 'NEG' (expect real<0, alt less) or 'POS' (expect >0)."""
    g = t2.get("gap21_primary", {})
    p_anchor = g.get("anchor", {}).get("p_placebo", np.nan)
    p_cs = g.get("circular_shift", {}).get("p_placebo", np.nan)
    e1, e2 = g.get("e1_mean", np.nan), g.get("e2_mean", np.nan)
    real = g.get("real_mean", np.nan)
    if not np.isfinite(real):
        return "KILL/NULL", "no finite episode stat"
    hyp_sign = -1 if sign == "NEG" else 1
    sign_ok = (real * hyp_sign) > 0
    era_ok = np.isfinite(e1) and np.isfinite(e2) \
        and (e1 * hyp_sign) > 0 and (e2 * hyp_sign) > 0
    p_ok = np.isfinite(p_anchor) and p_anchor < 0.05
    cs_ok = np.isfinite(p_cs) and p_cs < 0.05
    if not sign_ok:
        return "KILL/NULL", f"wrong sign (real={real:+.4f})"
    if not np.isfinite(p_anchor) and cs_ok and era_ok:
        return "MONITOR", ("anchor pool degenerate (p=NaN); "
                           f"circ-shift p={p_cs:.4f} only")
    if p_ok and cs_ok and era_ok:
        return "SURVIVES", (f"anchor p={p_anchor:.4f} circ p={p_cs:.4f} "
                            f"era {e1:+.4f}/{e2:+.4f}")
    if p_ok and not cs_ok:
        return "MONITOR", (f"anchor p={p_anchor:.4f} survives but "
                           f"circ-shift p={p_cs if np.isfinite(p_cs) else 'NaN'}"
                           f" — clustering-suspect")
    if np.isfinite(p_anchor) and 0.05 <= p_anchor < 0.15:
        return "MONITOR", f"anchor p={p_anchor:.4f} marginal"
    if p_ok and cs_ok and not era_ok:
        return "MONITOR", "era-inconsistent"
    return "KILL/NULL", (f"anchor p={p_anchor if np.isfinite(p_anchor) else 'NaN'}"
                         f" circ p={p_cs if np.isfinite(p_cs) else 'NaN'}")


# ------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--only", default=None)
    a = ap.parse_args()
    Bq = 200 if a.quick else B
    only = set(a.only.split(",")) if a.only else None
    want = lambda k: not only or k in only

    reg = yaml.safe_load(open(REGYML))
    results = {"registered": REGYML, "seed": SEED, "B": Bq,
               "registered_at_commit": "f4eb310115c"}

    log("loading SET index + breadth...")
    setdf = bs.load_set()
    cal = setdf.index
    br = bs.load_breadth_raw(cal)
    exc21 = bs.fwd_excess(setdf["close"], 21)[0]
    log(f"  cal={len(cal)} days {cal[0].date()}..{cal[-1].date()} "
        f"breadth-valid={int(br['valid'].sum())}")

    nb = br["nb"].where(br["valid"])
    nb10 = nb.rolling(10, min_periods=10).mean()

    state_neg = (nb10 < 0) & br["valid"]     # hypothesized negative
    state_pos = (nb10 > 0) & br["valid"]     # hypothesized positive
    state_zero = (nb10 == 0) & br["valid"]
    results["counts"] = {
        "days_total": int(len(cal)),
        "breadth_valid": int(br["valid"].sum()),
        "nb10_defined_valid": int(
            (nb10.notna() & br["valid"]).sum()),
        "neg_days": int(state_neg.sum()),
        "pos_days": int(state_pos.sum()),
        "zero_days": int(state_zero.sum()),
    }
    log(f"  nb10 states: neg={int(state_neg.sum())} "
        f"pos={int(state_pos.sum())} zero={int(state_zero.sum())}")

    if want("T1") or want("T2"):
        if want("T1"):
            log("T1 daily-state NEG (nb10<0 -> negative)...")
            results["NEG"] = {"T1_daily": run_t1_daily(
                state_neg, br, exc21, cal, Bq,
                np.random.default_rng(SEED), "less", "NEG")}
            log("T1 daily-state POS (nb10>0 -> positive)...")
            results.setdefault("POS", {})["T1_daily"] = run_t1_daily(
                state_pos, br, exc21, cal, Bq,
                np.random.default_rng(SEED + 1), "greater", "POS")
        if want("T2"):
            log("T2 episode-level NEG...")
            results.setdefault("NEG", {})["T2_episode"] = \
                run_t2_episodes(state_neg, br, exc21, cal, Bq,
                               "less", "NEG")
            log("T2 episode-level POS...")
            results.setdefault("POS", {})["T2_episode"] = \
                run_t2_episodes(state_pos, br, exc21, cal, Bq,
                               "greater", "POS")

    if want("T3"):
        log("T3 magnitude/era...")
        results["T3_magnitude"] = run_t3_magnitude(nb10, br, exc21, cal)

    if want("T4"):
        log("T4 z-score (optional)...")
        results["T4_zscore"] = run_t4_zscore(nb10, br, exc21, cal, Bq)

    # verdicts per pre-reg
    verdicts = {}
    for sign in ("NEG", "POS"):
        blk = results.get(sign, {}).get("T2_episode")
        if blk:
            verdicts[sign] = classify(sign, blk)
    surv = sum(1 for v, _ in verdicts.values() if v == "SURVIVES")
    if surv == 2:
        overall = "PROMOTE-CANDIDATE"
    elif surv == 1:
        overall = "SINGLE-SIGN"
    else:
        overall = "NULL"
    results["verdicts"] = {s: {"verdict": v, "why": w}
                           for s, (v, w) in verdicts.items()}
    results["overall_verdict"] = overall
    log(f"VERDICTS: {verdicts} -> overall={overall}")

    os.makedirs(OUT, exist_ok=True)
    out_json = os.path.join(OUT, "breadth_momentum_nb10_summary.json")
    with open(out_json, "w") as fh:
        json.dump(results, fh, indent=1, default=str)
    log("wrote", out_json)


if __name__ == "__main__":
    main()
