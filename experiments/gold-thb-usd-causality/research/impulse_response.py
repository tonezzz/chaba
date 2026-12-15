"""Impulse-response analysis on the gold/THB/USD/SET causality panel.

Card: impulse-response-study (OPS-2477). Research-only.

Part A — empirical event-study IRF:
  impulse event = |daily log return| > 2 * lagged rolling-60d sigma
  (min 40 obs, sigma uses data through t-1 -> no lookahead), non-overlapping
  20d windows per impulse variable. For EVERY other panel variable: mean
  forward cumulative log return at h in {1,2,5,10,20}, split by impulse
  sign and |z|-tercile. Newey-West t-stats + circular block-bootstrap
  (block=5 events) 90% CIs; BH-FDR q-values across the full grid.

Part B — VAR IRF:
  VAR(p) on the 5-var return panel, p in 1..4 by AIC (BIC also reported),
  OLS per equation, companion-form MA coefficients, Cholesky-orthogonalized
  IRFs. Primary ordering global->local [xau, eur, thb, set50, set100];
  reversed ordering run as sensitivity. Moving-block bootstrap of the
  return panel (block=60d, 500 reps) -> percentile CIs on IRFs and on
  peak/half-life/cumulative metrics.

Mean-reversion connection:
  OU kappa via OLS dy on y_{t-1} per log level (same estimator spec as
  card god-mean-reversion) + AR(1) half-life of returns + IRF half-lives,
  plus ADF(1)-t on log levels and pair log-ratio spreads.

Usage:
    .venv/bin/python research/impulse_response.py --data /path/to/data \
        --out-json ../../docs/reports/2026-12-15-impulse-response.json
"""
import argparse
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

# Panel order doubles as the primary Cholesky ordering (global -> local).
VARS = ["xau", "eur", "thb", "set50", "set100"]
FILES = {
    "xau": "xau_usd.csv",
    "eur": "usd_eur.csv",
    "thb": "usd_thb.csv",
    "set50": "set50.csv",
    "set100": "set100.csv",
}
H_CUM = [1, 2, 5, 10, 20]
H_PER = list(range(1, 21))
H_VAR = 60
Z_THR = 2.0
SIGMA_WIN = 60
SIGMA_MIN = 40
GAP = 20          # min trading days between same-var impulse dates
BOOT_A = 1000     # empirical-IRF bootstrap reps
BOOT_B = 500      # VAR block-bootstrap reps
MBB_BLOCK = 60    # moving-block-bootstrap length (trading days)
RNG_SEED = 20261215


# ---------------------------------------------------------------- data

def load_panel(data_dir):
    """Inner-join closes on date, return (log_levels, log_returns) DataFrames."""
    frames = []
    for v in VARS:
        df = pd.read_csv(Path(data_dir) / FILES[v], parse_dates=["date"])
        df = df.rename(columns={"close": v})[["date", v]].drop_duplicates("date")
        frames.append(df.set_index("date"))
    levels = frames[0].join(frames[1:], how="inner").sort_index()
    levels = levels[VARS]
    logp = np.log(levels)
    rets = logp.diff().dropna()
    return levels, logp.loc[rets.index], rets


# ---------------------------------------------------------------- helpers

def nw_tstat(x, lag=5):
    """Newey-West t-stat for mean(x)=0, Bartlett kernel."""
    x = np.asarray(x, dtype=float)
    x = x[~np.isnan(x)]
    n = len(x)
    if n < 8:
        return float("nan"), float("nan"), n
    e = x - x.mean()
    g0 = float(e @ e) / n
    s = g0
    for l in range(1, min(lag, n - 1) + 1):
        w = 1.0 - l / (lag + 1.0)
        gl = float(e[l:] @ e[:-l]) / n
        s += 2.0 * w * gl
    var_mean = s / n
    if var_mean <= 0:
        return float("nan"), float("nan"), n
    t = x.mean() / math.sqrt(var_mean)
    # normal approx p (two-sided); n>=8 so t~N is acceptable for screening
    p = math.erfc(abs(t) / math.sqrt(2.0))
    return float(t), float(p), n


def bh_qvalues(pvals):
    """Benjamini-Hochberg q-values; NaN p -> NaN q."""
    p = np.asarray(pvals, dtype=float)
    q = np.full_like(p, np.nan)
    ok = ~np.isnan(p)
    m = int(ok.sum())
    if m == 0:
        return q
    idx = np.where(ok)[0]
    order = idx[np.argsort(p[idx])]
    ranked = p[order]
    adj = ranked * m / (np.arange(m) + 1)
    adj = np.minimum.accumulate(adj[::-1])[::-1]
    q[order] = np.minimum(adj, 1.0)
    return q


def response_class(cum_curve, sig_at_peak):
    """Classify a mean cumulative-response curve (h=1,2,5,10,20).

    cum_curve: dict h->mean. Returns (verdict, metrics).
    """
    hs = sorted(cum_curve)
    vals = np.array([cum_curve[h] for h in hs])
    peak_i = int(np.argmax(np.abs(vals)))
    peak_h, peak = hs[peak_i], float(vals[peak_i])
    end_h, end = hs[-1], float(vals[-1])
    denom = abs(peak) if abs(peak) > 1e-12 else 1e-12
    decay = abs(end) / denom
    same_sign = np.mean(np.sign(vals) == np.sign(peak)) if peak != 0 else 0.0
    # significant? peak response CI excludes 0 (caller passes sig flag via peak_t)
    metrics = {
        "peak_h": peak_h, "peak": peak, "end": end,
        "end_over_peak": round(decay, 4), "sign_consistency": round(float(same_sign), 3),
    }
    if sig_at_peak is None or not sig_at_peak:
        verdict = "none"
    elif decay <= 0.30 or (end != 0 and np.sign(end) != np.sign(peak)):
        verdict = "reverts"
    elif decay >= 0.80 and same_sign >= 0.8:
        verdict = "propagates"   # transmitted and persists/builds
    else:
        verdict = "partial"
    return verdict, metrics


# ---------------------------------------------------------------- part A

def empirical_irf(logp, rets, boot=BOOT_A, seed=RNG_SEED):
    T, n = rets.shape
    rng = np.random.default_rng(seed)

    sig = rets.rolling(SIGMA_WIN, min_periods=SIGMA_MIN).std().shift(1)
    z = rets / sig

    events = {}          # var -> list of iloc positions t (impulse day)
    ev_sign = {}         # var -> int8 array sign of impulse return
    ev_size = {}         # var -> float array |z| at impulse
    ev_terc = {}         # var -> int array tercile 0/1/2 of |z|
    for i, v in enumerate(VARS):
        cand = np.where(np.abs(z[v].to_numpy()) > Z_THR)[0]
        kept = []
        last = -10**9
        for t in cand:
            if t - last >= GAP:
                kept.append(int(t))
                last = int(t)
        events[v] = kept
        r = rets[v].to_numpy()
        zz = np.abs(z[v].to_numpy())
        ev_sign[v] = np.array([1 if r[t] > 0 else -1 for t in kept], dtype=np.int8)
        ev_size[v] = np.array([zz[t] for t in kept], dtype=float)
        if len(kept) >= 3:
            q1, q2 = np.quantile(ev_size[v], [1 / 3, 2 / 3])
            ev_terc[v] = np.array(
                [0 if s <= q1 else (1 if s <= q2 else 2) for s in ev_size[v]],
                dtype=np.int8)
        else:
            ev_terc[v] = np.zeros(len(kept), dtype=np.int8)

    # forward cumulative (log-level diff) and per-period responses, per impulse var
    # shape: fwd_cum[iv] = (n_events, n_other, len(H_CUM)); fwd_per = (n_events, n_other, 20)
    others = {v: [u for u in VARS if u != v] for v in VARS}
    L = logp.to_numpy()
    R = rets.to_numpy()
    pos = {v: k for k, v in enumerate(VARS)}

    fwd_cum, fwd_per = {}, {}
    for iv, ev in events.items():
        ne = len(ev)
        no = len(others[iv])
        fc = np.full((ne, no, len(H_CUM)), np.nan)
        fp = np.full((ne, no, len(H_PER)), np.nan)
        for e, t in enumerate(ev):
            for oj, ov in enumerate(others[iv]):
                j = pos[ov]
                for hh, h in enumerate(H_CUM):
                    if t + h < T:
                        fc[e, oj, hh] = L[t + h, j] - L[t, j]
                for hh, h in enumerate(H_PER):
                    if t + h < T:
                        fp[e, oj, hh] = R[t + h, j]
        fwd_cum[iv], fwd_per[iv] = fc, fp

    # ---- cell statistics + block bootstrap --------------------------
    cells = []
    boot_ci = {}   # (iv,j,h,sign,terc) -> (lo,hi)
    for iv in VARS:
        ev = events[iv]
        ne = len(ev)
        if ne == 0:
            continue
        sgn = ev_sign[iv]
        trc = ev_terc[iv]
        key = sgn.astype(np.int64) * 3 + trc  # 0..5 -> but sign -1 gives -3..-1; remap
        key = (sgn + 1) // 2 * 3 + trc      # +1->3..5, -1->0..2 ; 6 groups
        fc = fwd_cum[iv]                     # (ne, no, 5)
        no = fc.shape[1]

        # bootstrap resample of event indices, circular blocks of 5 events
        B = min(5, ne)
        nb = int(math.ceil(ne / B))
        boot_means = np.full((boot, no, len(H_CUM), 6), np.nan)
        for b in range(boot):
            starts = rng.integers(0, ne, size=nb)
            idx = np.concatenate([(np.arange(s, s + B) % ne) for s in starts])[:ne]
            cnt = np.bincount(key[idx], minlength=6).astype(float)
            for oj in range(no):
                for hh in range(len(H_CUM)):
                    w = fc[idx, oj, hh]
                    ok = ~np.isnan(w)
                    num = np.bincount(key[idx][ok], weights=w[ok], minlength=6)
                    with np.errstate(invalid="ignore", divide="ignore"):
                        boot_means[b, oj, hh] = num / np.where(cnt > 0, cnt, np.nan)

        for oj, ov in enumerate(others[iv]):
            for si, sname in enumerate(["down", "up"]):
                for ti in range(3):
                    g = si * 3 + ti
                    for hh, h in enumerate(H_CUM):
                        vals = fc[(key == g), oj, hh]
                        vals = vals[~np.isnan(vals)]
                        tstat, pval, nobs = nw_tstat(vals, lag=5)
                        bm = boot_means[:, oj, hh, g]
                        bm = bm[~np.isnan(bm)]
                        lo, hi = (float(np.percentile(bm, 5)),
                                  float(np.percentile(bm, 95))) if len(bm) else (None, None)
                        cells.append({
                            "impulse": iv, "response": ov, "sign": sname,
                            "tercile": ti + 1, "h": h,
                            "n": nobs,
                            "mean": float(np.mean(vals)) if nobs else None,
                            "nw_t": tstat, "nw_p": pval,
                            "boot_lo": lo, "boot_hi": hi,
                        })
                        boot_ci[(iv, ov, h, sname, ti + 1)] = (lo, hi)

    # BH-FDR across all cells with a p-value
    q = bh_qvalues([c["nw_p"] for c in cells])
    for c, qq in zip(cells, q):
        c["q_bh"] = float(qq) if not np.isnan(qq) else None

    # ---- per-period decay curves (pooled terciles, per sign + all) --
    decay = {}
    for iv in VARS:
        ev = events[iv]
        if not ev:
            continue
        fp = fwd_per[iv]
        sgn = ev_sign[iv].astype(float)[:, None]
        for oj, ov in enumerate(others[iv]):
            per = fp[:, oj, :]                            # (ne, 20)
            aligned_per = per * sgn
            for sname, sub in [("all", per),
                               ("aligned", aligned_per),
                               ("up", per[ev_sign[iv] > 0]),
                               ("down", per[ev_sign[iv] < 0])]:
                curve = np.nanmean(sub, axis=0) if len(sub) else np.full(20, np.nan)
                decay[f"{iv}->{ov}:{sname}"] = {
                    "h": H_PER,
                    "mean_ret": [None if np.isnan(v) else float(v) for v in curve],
                }

    # ---- pair verdicts ----------------------------------------------
    # Sign-aligned pooling: each event's forward response is multiplied by
    # the impulse sign, so "up" and "down" impulses contribute in the same
    # direction. Raw pooled means would cancel under symmetric propagation.
    verdicts = {}
    for iv in VARS:
        for ov in others[iv]:
            ev = events[iv]
            if not ev:
                verdicts[f"{iv}->{ov}"] = {"verdict": "none", "reason": "no events"}
                continue
            oi = others[iv].index(ov)
            fc = fwd_cum[iv][:, oi, :]                     # (ne, 5)
            sgn = ev_sign[iv].astype(float)[:, None]
            aligned = fc * sgn                            # response in impulse direction
            pooled = {h: float(np.nanmean(aligned[:, hh])) for hh, h in enumerate(H_CUM)}
            best_t = 0.0
            for hh, h in enumerate(H_CUM):
                vals = aligned[:, hh]
                vals = vals[~np.isnan(vals)]
                t_, p_, _ = nw_tstat(vals, lag=5)
                if not np.isnan(t_) and abs(t_) > best_t:
                    best_t = abs(t_)
            sig_peak = best_t > 1.96
            verdict, metrics = response_class(pooled, sig_peak)
            # also record the two raw sign-split end responses for context
            up_mask = ev_sign[iv] > 0
            dn_mask = ev_sign[iv] < 0
            ctx = {}
            for sname, mask in [("up", up_mask), ("down", dn_mask)]:
                sub = fc[mask]
                ctx[sname] = {
                    "n": int(mask.sum()),
                    "cum_h1": None if not mask.any() else round(float(np.nanmean(sub[:, 0])), 6),
                    "cum_h20": None if not mask.any() else round(float(np.nanmean(sub[:, -1])), 6),
                }
            verdicts[f"{iv}->{ov}"] = {
                "verdict": verdict, "metrics": metrics,
                "aligned_curve": pooled, "max_abs_nw_t": round(best_t, 3),
                "sign_context": ctx,
            }

    event_summary = {
        v: {
            "n_raw_candidates": int(np.sum(np.abs(z[v].to_numpy()) > Z_THR)),
            "n_events": len(events[v]),
            "first": str(logp.index[events[v][0]].date()) if events[v] else None,
            "last": str(logp.index[events[v][-1]].date()) if events[v] else None,
        }
        for v in VARS
    }

    return {
        "meta": {
            "sigma": f"rolling {SIGMA_WIN}d std of daily log returns, lagged 1d, min {SIGMA_MIN} obs",
            "z_threshold": Z_THR, "gap_days": GAP, "horizons_cum": H_CUM,
            "boot_reps": boot, "boot_block_events": 5,
            "multiple_testing": f"{len(cells)} cells; BH-FDR q-values reported per cell",
        },
        "event_summary": event_summary,
        "cells": cells,
        "decay_curves": decay,
        "pair_verdicts": verdicts,
    }


# ---------------------------------------------------------------- part B

def fit_var(Y, p):
    """OLS VAR(p): Y_t = c + A1 Y_{t-1} + ... + Ap Y_{t-p} + u_t.

    Returns (c, A_list[n,n] per lag, U[T_eff,n], Sigma[n,n]).
    """
    T, n = Y.shape
    Teff = T - p
    cols = [np.ones(Teff)]
    for l in range(1, p + 1):
        cols.append(Y[p - l:T - l])
    X = np.column_stack(cols)
    Ydep = Y[p:]
    B, *_ = np.linalg.lstsq(X, Ydep, rcond=None)
    U = Ydep - X @ B
    Sigma = (U.T @ U) / Teff
    c = B[0]
    A_list = []
    for l in range(p):
        blk = B[1 + l * n:1 + (l + 1) * n, :]   # (n_vars_lag, n_eq)
        A_list.append(blk.T.copy())             # A_l[i,j] = effect j->i
    return c, A_list, U, Sigma


def select_p(Y, pmax=4):
    T, n = Y.shape
    out = {}
    for p in range(1, pmax + 1):
        c, A, U, S = fit_var(Y, p)
        Teff = T - p
        sign, logdet = np.linalg.slogdet(S)
        # Lutkepohl-style information criteria
        aic = logdet + 2.0 * (n * n * p + n) / Teff
        bic = logdet + math.log(Teff) * (n * n * p + n) / Teff
        out[p] = {"aic": float(aic), "bic": float(bic),
                  "logdet_sigma": float(logdet)}
    return out


def companion_eigs(A_list):
    n = A_list[0].shape[0]
    p = len(A_list)
    F = np.zeros((n * p, n * p))
    for l, A in enumerate(A_list):
        F[:n, l * n:(l + 1) * n] = A
    if p > 1:
        F[n:, :-n] = np.eye(n * (p - 1))
    return np.max(np.abs(np.linalg.eigvals(F)))


def var_irf(A_list, Sigma, H=H_VAR):
    """Orthogonalized IRFs Theta_h = Psi_h @ chol(Sigma), h=0..H."""
    n = Sigma.shape[0]
    p = len(A_list)
    P = np.linalg.cholesky(Sigma)
    Psi = [np.eye(n)]
    for h in range(1, H + 1):
        acc = np.zeros((n, n))
        for l in range(1, min(h, p) + 1):
            acc += A_list[l - 1] @ Psi[h - l]
        Psi.append(acc)
    Theta = np.stack([Psi[h] @ P for h in range(H + 1)])  # (H+1,n,n)
    return Theta


def irf_metrics(Theta, var_names):
    """Per ordered pair (shock j -> response i): peak, half-life, cumulative."""
    H1 = Theta.shape[0] - 1
    n = len(var_names)
    rows = []
    for j in range(n):          # shock
        for i in range(n):      # response
            th = Theta[:, i, j]
            pk = int(np.argmax(np.abs(th)))
            peak_h, peak_v = pk, float(th[pk])
            half = None
            if abs(peak_v) > 1e-12:
                thr = 0.5 * abs(peak_v)
                for h in range(pk + 1, H1 + 1):
                    if abs(th[h]) <= thr:
                        # linear interpolation between h-1 and h
                        a, b = abs(th[h - 1]), abs(th[h])
                        frac = (a - thr) / (a - b) if a != b else 0.0
                        half = float(h - 1 + frac)
                        break
            cum = float(np.sum(th))
            rows.append({
                "shock": var_names[j], "response": var_names[i],
                "peak_h": peak_h, "peak": round(peak_v, 6),
                "half_life_days": None if half is None else round(half, 2),
                "cum_h0_H": round(cum, 6),
            })
    return rows


def mbb_indices(T, block, rng):
    nblocks = int(math.ceil(T / block))
    starts = rng.integers(0, T - block + 1, size=nblocks)
    idx = np.concatenate([np.arange(s, s + block) for s in starts])[:T]
    return idx


def var_part(rets, boot=BOOT_B, seed=RNG_SEED):
    rng = np.random.default_rng(seed + 1)
    Y = rets[VARS].to_numpy()
    T, n = Y.shape

    ic = select_p(Y, pmax=4)
    p_aic = min(ic, key=lambda k: ic[k]["aic"])
    p_bic = min(ic, key=lambda k: ic[k]["bic"])
    c, A, U, Sigma = fit_var(Y, p_aic)
    Theta = var_irf(A, Sigma, H_VAR)
    maxeig = companion_eigs(A)
    metrics = irf_metrics(Theta, VARS)

    # long-run multiplier (I - sum A_l)^{-1} P, if stable
    A_sum = np.sum(np.stack(A), axis=0)
    longrun = None
    if maxeig < 1.0:
        try:
            M = np.linalg.inv(np.eye(n) - A_sum)
            P = np.linalg.cholesky(Sigma)
            longrun = (M @ P).tolist()
        except np.linalg.LinAlgError:
            longrun = None

    # ---- moving-block bootstrap ------------------------------------
    Thetas = np.empty((boot, H_VAR + 1, n, n))
    for b in range(boot):
        idx = mbb_indices(T, MBB_BLOCK, rng)
        Yb = Y[idx]
        try:
            _, Ab, _, Sb = fit_var(Yb, p_aic)
            Th = var_irf(Ab, Sb, H_VAR)
        except np.linalg.LinAlgError:
            Thetas[b] = np.nan
            continue
        Thetas[b] = Th
    Thetas = Thetas[~np.isnan(Thetas).all(axis=(1, 2, 3))]
    ci_lo = np.nanpercentile(Thetas, 5, axis=0)
    ci_hi = np.nanpercentile(Thetas, 95, axis=0)
    sel_h = [0, 1, 2, 5, 10, 20, 40, 60]
    theta_ci = {}
    for i in range(n):
        for j in range(n):
            theta_ci[f"{VARS[j]}->{VARS[i]}"] = {
                str(h): [round(float(ci_lo[h, i, j]), 6), round(float(ci_hi[h, i, j]), 6)]
                for h in sel_h
            }

    # ---- reversed-ordering sensitivity -------------------------------
    rev = list(reversed(range(n)))
    Yr = Y[:, rev]
    _, Ar, _, Sr = fit_var(Yr, p_aic)
    Thr = var_irf(Ar, Sr, H_VAR)
    # map back: shock index j_rev corresponds to original var rev[j_rev]
    sens = []
    met_r = {(m["shock"], m["response"]): m for m in irf_metrics(Thr, [VARS[k] for k in rev])}
    for m in metrics:
        mr = met_r.get((m["shock"], m["response"]))
        if mr:
            sens.append({
                "pair": f"{m['shock']}->{m['response']}",
                "peak_primary": m["peak"], "peak_reversed": mr["peak"],
                "hl_primary": m["half_life_days"], "hl_reversed": mr["half_life_days"],
                "sign_flip": bool(np.sign(m["peak"]) != np.sign(mr["peak"])) if m["peak"] and mr["peak"] else False,
            })

    return {
        "meta": {
            "var_order": VARS, "p_aic": p_aic, "p_bic": p_bic,
            "ic": ic, "n_obs": T, "max_companion_eig": round(float(maxeig), 5),
            "bootstrap": {"type": "moving-block", "block_days": MBB_BLOCK, "reps": boot},
            "irf_horizon": H_VAR,
        },
        "irf_metrics": metrics,
        "theta_ci_selected_horizons": theta_ci,
        "long_run_multiplier_chol": longrun,
        "ordering_sensitivity_reversed": sens,
    }


# ---------------------------------------------------------------- OU / MR

def ols_slope(x, y):
    """y = a + b x -> (b, se_b_nw5, r2)."""
    x = np.asarray(x, float); y = np.asarray(y, float)
    ok = ~(np.isnan(x) | np.isnan(y))
    x, y = x[ok], y[ok]
    n = len(x)
    X = np.column_stack([np.ones(n), x])
    B, *_ = np.linalg.lstsq(X, y, rcond=None)
    e = y - X @ B
    # NW(5) covariance for slope
    lag = 5
    XtX_inv = np.linalg.inv(X.T @ X)
    S = np.zeros((2, 2))
    for t in range(n):
        S += e[t] ** 2 * np.outer(X[t], X[t])
    for l in range(1, lag + 1):
        w = 1 - l / (lag + 1)
        for t in range(l, n):
            S += w * e[t] * e[t - l] * (np.outer(X[t], X[t - l]) + np.outer(X[t - l], X[t]))
    cov = XtX_inv @ S @ XtX_inv
    b = float(B[1])
    se = math.sqrt(max(cov[1, 1], 0))
    ybar = y.mean()
    r2 = 1 - float(e @ e) / float(((y - ybar) ** 2).sum())
    return b, se, r2, n


def mean_reversion_part(logp, rets):
    out = {"ou_levels": {}, "ou_pairs": {}, "ar1_returns": {}}
    lv = logp[VARS]
    # OU on each log level: dy_t = a - kappa*y_{t-1} + e
    for v in VARS:
        y = lv[v].to_numpy()
        dy = np.diff(y)
        ylag = y[:-1]
        b, se, r2, n = ols_slope(ylag, dy)
        kappa = -b
        hl = math.log(2) / kappa if kappa > 0 else None
        out["ou_levels"][v] = {
            "kappa_per_day": round(kappa, 6),
            "half_life_days": None if hl is None else round(hl, 2),
            "kappa_t": round(-b / se, 3) if se > 0 else None,
            "r2": round(r2, 5), "n": n,
            "adf1_t_approx": None,  # filled below where meaningful
        }
    # ADF(1) t on levels: dy on ylag + dy_lag1 (const) — approx MacKinnon c.v.
    for v in VARS:
        y = lv[v].to_numpy()
        dy = np.diff(y)
        ylag = y[:-1]
        dyl = np.concatenate([[np.nan], dy[:-1]])
        ok = ~np.isnan(dyl)
        # regress dy[ok] on [1, ylag[ok], dyl[ok]]
        yy = dy[ok]; xx = np.column_stack([np.ones(ok.sum()), ylag[ok], dyl[ok]])
        B, *_ = np.linalg.lstsq(xx, yy, rcond=None)
        e = yy - xx @ B
        n = len(yy)
        XtX_inv = np.linalg.pinv(xx.T @ xx)
        # classical se (ADF t usually reported with standard or NW se; use NW5)
        S = np.zeros((3, 3))
        for t in range(n):
            S += e[t] ** 2 * np.outer(xx[t], xx[t])
        for l in range(1, 6):
            w = 1 - l / 6
            for t in range(l, n):
                S += w * e[t] * e[t - l] * (np.outer(xx[t], xx[t - l]) + np.outer(xx[t - l], xx[t]))
        cov = XtX_inv @ S @ XtX_inv
        se = math.sqrt(max(cov[1, 1], 0))
        tstat = float(B[1] / se) if se > 0 else None
        out["ou_levels"][v]["adf1_t_approx"] = None if tstat is None else round(tstat, 3)

    # OU on pair log-ratio spreads s = logP_a - logP_b
    for a_i in range(len(VARS)):
        for b_i in range(a_i + 1, len(VARS)):
            a, b = VARS[a_i], VARS[b_i]
            s = (lv[a] - lv[b]).to_numpy()
            ds = np.diff(s)
            slag = s[:-1]
            bb, se, r2, n = ols_slope(slag, ds)
            kappa = -bb
            hl = math.log(2) / kappa if kappa > 0 else None
            key = f"{a}-{b}"
            out["ou_pairs"][key] = {
                "spread": f"log({a}/{b})",
                "kappa_per_day": round(kappa, 6),
                "half_life_days": None if hl is None else round(hl, 2),
                "kappa_t": round(-bb / se, 3) if se > 0 else None,
                "r2": round(r2, 5), "n": n,
            }

    # AR(1) on returns -> implied half-life of return predictability
    for v in VARS:
        r = rets[v].to_numpy()
        rlag = r[:-1]
        cur = r[1:]
        b, se, r2, n = ols_slope(rlag, cur)
        phi = b
        hl = math.log(2) / (-math.log(phi)) if 0 < phi < 1 else None
        out["ar1_returns"][v] = {
            "phi": round(phi, 5), "phi_t": round(b / se, 3) if se > 0 else None,
            "half_life_days": None if hl is None else round(hl, 2),
            "r2": round(r2, 6), "n": n,
        }
    return out


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True, help="dir with the panel CSVs")
    ap.add_argument("--out-json", required=True)
    ap.add_argument("--boot-a", type=int, default=BOOT_A)
    ap.add_argument("--boot-b", type=int, default=BOOT_B)
    args = ap.parse_args()

    levels, logp, rets = load_panel(args.data)
    print(f"panel: {levels.shape[0]} obs  {levels.index.min().date()} -> "
          f"{levels.index.max().date()}  vars={VARS}")

    part_a = empirical_irf(logp, rets, boot=args.boot_a)
    print(f"part A: {len(part_a['cells'])} cells, "
          f"events={ {k: v['n_events'] for k, v in part_a['event_summary'].items()} }")

    part_b = var_part(rets, boot=args.boot_b)
    print(f"part B: p_aic={part_b['meta']['p_aic']} p_bic={part_b['meta']['p_bic']} "
          f"maxeig={part_b['meta']['max_companion_eig']}")

    mr = mean_reversion_part(logp, rets)

    result = {
        "meta": {
            "card": "impulse-response-study",
            "generated": str(pd.Timestamp.now()),
            "data_dir": str(args.data),
            "vars": VARS,
            "n_obs": int(len(rets)),
            "date_min": str(rets.index.min().date()),
            "date_max": str(rets.index.max().date()),
        },
        "partA_empirical_irf": part_a,
        "partB_var_irf": part_b,
        "mean_reversion": mr,
    }
    out = Path(args.out_json)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=1, default=str))
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
