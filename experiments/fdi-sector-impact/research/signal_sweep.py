#!/usr/bin/env python3
"""Signal-processing sweep — 6 pre-registered hypotheses
(card lab-signal-processing-sweep).

Pre-registration: research/signal_sweep.yml (committed BEFORE this
scoring run; specs may not change after results are seen).

Aerospace/telemetry toolkit applied to our panels:
  S1 AR-residual "surprise index" -> forward returns
  S2 BOCPD (Adams & MacKay 2007, NIG predictive) regime breaks
     vs 2%-zigzag legs + post-break drift
  S3 CUSUM on breadth -> timing-lift vs index turns / B2a
  S4 permutation entropy (m=3, tau=1, 60d) regime -> fwd vol/returns
  S5 wavelet scale atlas (pywt.swt, db4) — DESCRIPTIVE
  S6 spectral peaks (FFT periodogram; regular sampling => Lomb-
     Scargle equivalent) vs 21d-block permutation null

Placebo machinery follows anomaly_sweep.py / breadth_sweep.py:
p_placebo = (1 + #{placebo >= real}) / (B + 1), one-sided in the
pre-registered direction; era halves at the median date of each
test's own sample. Survivor rule: p<0.05 AND same-sign both halves.

Run:  <worktree>/.venv/bin/python experiments/fdi-sector-impact/research/signal_sweep.py [--quick]
Out:  data/signal_sweep_summary.json + signal_sweep_*.csv
"""
import argparse
import json
import os
import sys

import numpy as np
import pandas as pd
from scipy import stats as sstats

ROOT = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(ROOT)
sys.path.insert(0, ROOT)
import scheduled_events_lib as L  # noqa: E402

GOLD = L.DATA
PIT = L.PIT
REPO = os.path.dirname(os.path.dirname(EXP))
REGYML = os.path.join(REPO, "research", "signal_sweep.yml")
OUT = os.path.join(L.EXP, "data")
BREADTH_CSV = os.path.join(GOLD, "set_breadth_daily.csv")
SEED = 7
B = 1000


def log(*a):
    print(*a, flush=True)


# ------------------------------------------------------------------ data
def load_close(path, col="close"):
    df = pd.read_csv(path, parse_dates=["date"]).sort_values("date")
    df = df.drop_duplicates("date").set_index("date")
    return df[col].astype(float)


def series_frame():
    """name -> DataFrame(date, close, ret) on own trading days."""
    out = {}
    for name, path in (
        ("SET50", os.path.join(PIT, "SET50.csv")),
        ("XAUUSD", os.path.join(GOLD, "xau_usd.csv")),
        ("USDTHB", os.path.join(GOLD, "usd_thb.csv")),
        ("SET", os.path.join(PIT, "SET.csv")),
    ):
        px = load_close(path)
        df = pd.DataFrame({"close": px})
        df["ret"] = np.log(px / px.shift(1))
        out[name] = df.dropna(subset=["ret"])
    return out


def fwd_ret(ret, F):
    """Forward F-day log return: out[t] = sum ret[t+1..t+F]."""
    r = ret.iloc[::-1]
    c = r.rolling(F, min_periods=F).sum().iloc[::-1]
    return c.shift(-1)


def fwd_excess(ret, F):
    fw = fwd_ret(ret, F)
    return fw - float(fw.mean())


def era_halves_idx(dates):
    d = pd.Series(pd.to_datetime(dates))
    med = d.median()
    m = (d <= med).values
    return m, med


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


# ================================================================== S1
def ar5_surprise(ret, win=504, min_obs=252):
    """Rolling AR(5) OLS surprise index.

    Design row at time t: u_t = [1, r_{t-1..t-5}], target r_t.
    Window = last `win` rows ending at t. Coefficients via cumulative
    sums of u u^T and u r_t (27 channels). Returns Series surprise =
    resid / rolling-60d std(resid), aligned to ret.index.
    """
    r = ret.values.astype(float)
    n = len(r)
    # build u (n x 6) and y (n): row t uses lags -> valid from t>=5
    u = np.full((n, 6), np.nan)
    u[:, 0] = 1.0
    # u[t,k] = r[t-k] for k=1..5
    for k in range(1, 6):
        u[k:, k] = r[:n - k]
    y = r.copy()
    valid_row = np.isfinite(u).all(axis=1) & np.isfinite(y)

    # per-row outer products -> cumulative sums
    # channels: 21 unique of uu^T (incl diag) + 6 of u*y
    iu = np.triu_indices(6)
    ncols = 21 + 6
    feats = np.full((n, ncols), np.nan)
    ok = valid_row
    feats[ok, :21] = (u[ok][:, iu[0]] * u[ok][:, iu[1]])
    feats[ok, 21:] = u[ok] * y[ok, None]
    # rows with any nan feat -> treat as 0 contribution but count obs
    feats = np.nan_to_num(feats, nan=0.0)
    csum = np.vstack([np.zeros(ncols), np.cumsum(feats, axis=0)])
    cnt = np.concatenate([[0], np.cumsum(ok.astype(int))])

    surprise = np.full(n, np.nan)
    resid = np.full(n, np.nan)
    for t in range(n):
        lo = max(0, t - win + 1)
        # window rows [lo, t] inclusive -> csum indices t+1-lo .. t+1
        a, b = t + 1 - (t - lo + 1), t + 1
        # simpler: window = rows lo..t -> sum = csum[t+1]-csum[lo]
        s = csum[t + 1] - csum[lo]
        m = cnt[t + 1] - cnt[lo]
        if m < min_obs or not ok[t]:
            continue
        Sxx = np.zeros((6, 6))
        Sxx[iu] = s[:21]
        Sxx[(iu[1], iu[0])] = s[:21]
        Sxy = s[21:]
        try:
            beta = np.linalg.solve(Sxx + 1e-8 * np.eye(6), Sxy)
        except np.linalg.LinAlgError:
            continue
        e = y[t] - u[t] @ beta
        resid[t] = e
    # surprise = resid / rolling std(resid, 60)
    rs = pd.Series(resid, index=ret.index)
    sd = rs.rolling(60, min_periods=30).std()
    surprise = (rs / sd.where(sd > 0))
    return surprise, rs


def quintile_labels(s):
    """0..4 quintile labels (0=lowest), NaN preserved."""
    v = s.dropna()
    if len(v) < 50:
        return pd.Series(np.nan, index=s.index)
    qs = pd.qcut(v.rank(method="first"), 5, labels=False)
    return qs.reindex(s.index)


def spread_stat(sig_labels, vals, top=4, bot=0):
    """mean(vals[label==top]) - mean(vals[label==bot]); NaN-safe."""
    a = vals[sig_labels == top]
    b = vals[sig_labels == bot]
    a = a[np.isfinite(a)]
    b = b[np.isfinite(b)]
    if len(a) < 5 or len(b) < 5:
        return np.nan
    return float(a.mean() - b.mean())


def label_permutation_test(labels, vals, stat_fn, B, rng):
    """Placebo: permute quintile labels across valid days."""
    lab = labels.values
    vv = np.asarray(vals, dtype=float)
    valid = np.isfinite(lab) & np.isfinite(vv)
    idx = np.flatnonzero(valid)
    real = stat_fn(lab[idx], vv[idx])
    plac = np.empty(B)
    labs = lab[idx].copy()
    for b in range(B):
        perm = rng.permutation(labs)
        plac[b] = stat_fn(perm, vv[idx])
    return real, plac


def s1_surprise(frames, B, rng, quick=False):
    results = {}
    b = B // 4 if quick else B
    for name, df in frames.items():
        if name == "SET":
            continue  # prereg: SET50, XAUUSD, USDTHB
        ret = df["ret"]
        surprise, resid = ar5_surprise(ret)
        surprise.to_csv(os.path.join(
            OUT, f"signal_sweep_s1_surprise_{name}.csv"))
        lab = quintile_labels(surprise)
        res = {"series": name, "n_valid": int(lab.notna().sum())}
        for F in (5, 21):
            fw = fwd_ret(ret, F)
            fwex = fw - float(fw.mean())
            cell = {}
            # (a) |surprise| quintile -> |fwd_exc| and signed fwd_exc
            al = quintile_labels(surprise.abs())
            for tag, vv in (("abs_fwd", fwex.abs()),
                            ("signed_fwd", fwex)):
                real, plac = label_permutation_test(
                    al, vv, lambda L, V: spread_stat(L, V), b, rng)
                # era halves: positions valid for BOTH label and value
                pos = np.flatnonzero(al.notna().values
                                     & np.isfinite(vv.values))
                mm, _ = era_halves_idx(ret.index[pos])
                vv2 = vv.values
                e1 = spread_stat(al.values[pos[mm]], vv2[pos[mm]])
                e2 = spread_stat(al.values[pos[~mm]], vv2[pos[~mm]])
                cell[f"absQ_{tag}"] = {
                    "spread": real,
                    "p_greater": pval(real, plac, "greater"),
                    "p_less": pval(real, plac, "less"),
                    "e1": e1, "e2": e2,
                    "n": int(len(pos))}
            # (b) signed surprise top-vs-bottom -> signed fwd (reversal dir)
            real, plac = label_permutation_test(
                lab, fwex, lambda L, V: spread_stat(L, V), b, rng)
            pos = np.flatnonzero(lab.notna().values & np.isfinite(fwex.values))
            mm, _ = era_halves_idx(ret.index[pos])
            vv2 = fwex.values
            e1 = spread_stat(lab.values[pos[mm]], vv2[pos[mm]])
            e2 = spread_stat(lab.values[pos[~mm]], vv2[pos[~mm]])
            cell["signedQ_signedF"] = {
                "spread": real,
                "p_greater": pval(real, plac, "greater"),
                "p_less": pval(real, plac, "less"),
                "e1": e1, "e2": e2, "n": int(len(pos))}
            res[f"F{F}"] = cell
        results[name] = res
        log("S1", name, "done")
    return results


# ================================================================== S2
def bocpd(ret, hazard=1 / 250.0, rmax=500, prior=None):
    """Adams & MacKay (2007) BOCPD, Normal-Inverse-Gamma predictive.

    Returns (dates_index, cp_prob array P(r_t=0))."""
    x = ret.values.astype(float)
    x = x[np.isfinite(x)]
    n = len(x)
    if prior is None:
        mu0 = float(np.mean(x))
        var0 = float(np.var(x)) + 1e-12
        prior = (mu0, 1.0, 1.0, var0)  # mu,kappa,alpha,beta

    def t_logpdf(v, df, loc, scale):
        return sstats.t.logpdf(v, df, loc=loc, scale=scale)

    R = rmax
    P = np.zeros(R + 1)
    P[0] = 1.0
    MU = np.full(R + 1, prior[0])
    KA = np.full(R + 1, prior[1])
    AL = np.full(R + 1, prior[2])
    BE = np.full(R + 1, prior[3])
    cp_prob = np.zeros(n)

    for t in range(n):
        # predictive for each current run length r (0..R-1 used):
        # x_t CONTINUES segment r -> posterior predictive of run r.
        df = 2 * AL[:R]
        scale = np.sqrt(BE[:R] * (KA[:R] + 1) / (AL[:R] * KA[:R] + 1e-12))
        lp = t_logpdf(x[t], df, MU[:R], scale)
        lp = np.where(np.isfinite(lp), lp, -1e300)
        # changepoint predictive: x_t starts a NEW segment -> prior
        # predictive (mu0,kappa0,alpha0,beta0)
        lp_new = float(t_logpdf(
            x[t], 2 * prior[2], prior[0],
            np.sqrt(prior[3] * (prior[1] + 1)
                    / (prior[2] * prior[1] + 1e-12))))
        if not np.isfinite(lp_new):
            lp_new = -1e300
        ref = max(float(lp.max()), lp_new)
        pred = np.exp(lp - ref)
        pred = np.where(np.isfinite(pred), pred, 0.0)
        pred_new = np.exp(lp_new - ref)

        grow = np.zeros(R + 1)
        grow[1:] = P[:R] * (1 - hazard) * pred
        # cp mass = H * p_new(x_t) * sum_r P(r) = H * p_new (sum P = 1)
        cp = hazard * pred_new * float(P[:R].sum())
        tot = grow.sum() + cp
        if tot <= 0:
            P = np.zeros(R + 1); P[0] = 1.0
        else:
            P = grow / tot
            P[0] = cp / tot
        cp_prob[t] = P[0]

        # update sufficient stats: new[r+1] = update(old[r], x_t);
        # new[0] = prior
        nMU = np.empty(R + 1); nKA = np.empty(R + 1)
        nAL = np.empty(R + 1); nBE = np.empty(R + 1)
        nMU[0], nKA[0], nAL[0], nBE[0] = prior
        # vectorized NIG update for grown lengths
        k = KA[:R]; m = MU[:R]; a = AL[:R]; b = BE[:R]
        knew = k + 1.0
        mnew = (k * m + x[t]) / knew
        knew2 = (x[t] - m) ** 2
        bnew = b + (k * knew2) / (2 * knew)
        anew = a + 0.5
        nMU[1:] = mnew; nKA[1:] = knew
        nAL[1:] = anew; nBE[1:] = bnew
        # tail beyond observed mass decays naturally; cap stale:
        MU, KA, AL, BE = nMU, nKA, nAL, nBE
    return cp_prob


def extract_breaks(idx, cp_prob, thresh=0.5, merge=10):
    """Changepoint days = local maxima of P(r=0) above thresh,
    suppressed for `merge` days after each pick."""
    breaks = []
    last = -merge - 1
    order = np.argsort(-cp_prob)
    taken = np.zeros(len(cp_prob), dtype=bool)
    for t in order:
        if cp_prob[t] < thresh or taken[t]:
            break
        if t - last <= merge:
            continue
        breaks.append(t)
        taken[max(0, t - merge):t + merge + 1] = True
        last = t
    breaks = sorted(breaks)
    return [idx[i] for i in breaks], [float(cp_prob[i]) for i in breaks]


def zigzag_legs(px, dates, thresh=0.02):
    """2% zigzag pivots (same convention as usdthb_sentiment_legs.py).
    Returns list of (date, price) reversal pivots (excl. final)."""
    prices = px.values
    piv = [(0, dates[0], prices[0])]
    trend = 0
    ext_i, ext_p = 0, prices[0]
    for i in range(1, len(prices)):
        p = prices[i]
        if trend >= 0:
            if p > ext_p:
                ext_i, ext_p = i, p
            if p <= ext_p * (1 - thresh):
                piv.append((ext_i, dates[ext_i], ext_p))
                trend = -1
                ext_i, ext_p = i, p
        else:
            if p < ext_p:
                ext_i, ext_p = i, p
            if p >= ext_p * (1 + thresh):
                piv.append((ext_i, dates[ext_i], ext_p))
                trend = 1
                ext_i, ext_p = i, p
    return piv[:-1]  # drop final sentinel


def s2_bocpd(frames, B, rng, quick=False):
    b = B // 4 if quick else B
    results = {}
    all_break_events = []
    for name in ("USDTHB", "XAUUSD", "SET50"):
        df = frames[name]
        ret = df["ret"]
        px = df["close"]
        idx = ret.index
        cp = bocpd(ret)
        brk_dates, brk_probs = extract_breaks(idx, cp, thresh=0.5)
        brk25_dates, _ = extract_breaks(idx, cp, thresh=0.25)
        brk_pos = np.array([idx.get_loc(d) for d in brk_dates])
        brk25_pos = np.array([idx.get_loc(d) for d in brk25_dates])
        results[name] = {
            "n_breaks": len(brk_dates),
            "n_breaks_p025": len(brk25_dates),
            "breaks_p025": [str(d.date()) for d in brk25_dates],
            "breaks": [{"date": str(d.date()), "p0": p}
                       for d, p in zip(brk_dates, brk_probs)],
        }
        pd.DataFrame({"date": brk_dates, "p0": brk_probs}) \
            .to_csv(os.path.join(OUT, f"signal_sweep_s2_breaks_{name}.csv"),
                    index=False)
        # ---- zigzag overlap (USDTHB only; others descriptive n/a)
        if name == "USDTHB":
            piv = zigzag_legs(px, idx, 0.02)
            zz_dates = [pd.Timestamp(d) for _, d, _ in piv]
            zz_pos = np.array([idx.get_loc(z) for z in zz_dates
                               if z in idx])
            hit, tot = 0, len(zz_pos)
            if len(brk25_pos):
                for zi in zz_pos:
                    if np.min(np.abs(brk25_pos - zi)) <= 10:
                        hit += 1
            # reverse: breaks near a zigzag pivot
            bhit = 0
            if len(zz_pos) and len(brk25_pos):
                d = np.abs(brk25_pos[:, None] - zz_pos[None, :])
                bhit = int((d.min(axis=1) <= 10).sum())
            results[name]["zigzag"] = {
                "n_pivots": int(len(zz_dates)),
                "pivots_scored": int(tot),
                "pivots_with_break_p025_10d": hit,
                "recall_p025": hit / tot if tot else np.nan,
                "breaks_p025_with_pivot_10d": bhit,
                "precision_p025": bhit / len(brk25_pos)
                if len(brk25_pos) else np.nan,
            }
        # ---- post-break drift
        fw5 = fwd_ret(ret, 5)
        fw21 = fwd_ret(ret, 21)
        fw5ex = fw5 - float(fw5.mean())
        fw21ex = fw21 - float(fw21.mean())
        events = []
        for bp in brk_pos:
            if bp + 21 >= len(ret):
                continue
            pre_dir = np.sign(ret.values[max(0, bp - 21):bp + 1].sum())
            events.append({
                "pos": int(bp),
                "f5": float(fw5ex.iloc[bp]) if np.isfinite(fw5ex.iloc[bp]) else np.nan,
                "f21": float(fw21ex.iloc[bp]) if np.isfinite(fw21ex.iloc[bp]) else np.nan,
                "pre_dir": float(pre_dir),
            })
        for F, key in ((5, "f5"), (21, "f21")):
            ev_ok = [e for e in events if np.isfinite(e[key])]
            mag = np.abs(np.array([e[key] for e in ev_ok]))
            dirs = np.array([e["pre_dir"] for e in ev_ok])
            vv = np.array([e[key] for e in ev_ok])
            okd = dirs != 0
            signed = float(np.mean(dirs[okd] * vv[okd])) \
                if okd.sum() else np.nan
            # placebo: random dates same count, same era span
            valid_pos = np.flatnonzero(np.isfinite(fw5ex.values
                                                    if F == 5 else fw21ex.values))
            real_mag = float(mag.mean()) if len(mag) else np.nan
            fwx = (fw5ex.values if F == 5 else fw21ex.values)
            plac_mag = np.empty(b)
            plac_sgn = np.empty(b)
            ev_pos = np.array([e["pos"] for e in ev_ok])
            for bb in range(b):
                cand = rng.choice(valid_pos, size=min(len(ev_pos),
                                                      len(valid_pos)),
                                  replace=False)
                # exclude +-21d around real breaks
                keep = np.ones(len(cand), dtype=bool)
                for ep in ev_pos:
                    keep &= np.abs(cand - ep) > 21
                cand = cand[keep]
                if len(cand) == 0:
                    plac_mag[bb] = np.nan
                    plac_sgn[bb] = np.nan
                    continue
                pm = np.abs(fwx[cand])
                pm = pm[np.isfinite(pm)]
                plac_mag[bb] = pm.mean() if len(pm) else np.nan
                # signed: use pre-direction at placebo dates
                rr = ret.values
                pd_ = np.array([np.sign(rr[max(0, p - 21):p + 1].sum())
                                for p in cand])
                vvx = fwx[cand]
                okk = np.isfinite(vvx) & (pd_ != 0)
                plac_sgn[bb] = float(np.mean(pd_[okk] * vvx[okk])) \
                    if okk.sum() else np.nan
            # era halves on |fwd_exc| (aligned to ev_ok positions)
            if len(mag):
                ed = idx[np.array([e["pos"] for e in ev_ok])]
                m, _ = era_halves_idx(ed)
                e1 = float(np.mean(mag[m])) if m.sum() else np.nan
                e2 = float(np.mean(mag[~m])) if (~m).sum() else np.nan
            else:
                e1 = e2 = np.nan
            cell = {
                "n_breaks_scored": int(len(mag)),
                "mean_abs_fwd_exc": real_mag,
                "p_mag": pval(real_mag, plac_mag, "greater"),
                "mean_signed_fwd_exc": signed,
                "p_signed": pval(signed, plac_sgn, "greater"),
                "e1_abs": e1, "e2_abs": e2,
            }
            results[name][f"F{F}_drift"] = cell
            all_break_events.extend(events)
        log("S2", name, f"{len(brk_dates)} breaks")
    return results


# ================================================================== S3
def load_breadth_set():
    setdf = pd.read_csv(os.path.join(PIT, "SET.csv"),
                        parse_dates=["date"]).sort_values("date") \
        .drop_duplicates("date").set_index("date")
    cal = setdf.index
    b = pd.read_csv(BREADTH_CSV, parse_dates=["date"]) \
        .sort_values("date").drop_duplicates("date").set_index("date") \
        .reindex(cal)
    br = pd.DataFrame({
        "pct_adv": pd.to_numeric(b["pct_adv"], errors="coerce"),
        "n_stocks": pd.to_numeric(b["n_stocks"], errors="coerce"),
        "new_highs_252": pd.to_numeric(b["new_highs_252"],
                                      errors="coerce"),
        "new_lows_252": pd.to_numeric(b["new_lows_252"],
                                     errors="coerce"),
    })
    br["valid"] = br["n_stocks"] >= 100
    px = setdf["close"].astype(float)
    ret = np.log(px / px.shift(1))
    # B2a state (breadth_sweep convention)
    nb = ((br["new_highs_252"] - br["new_lows_252"])
          / br["n_stocks"]).where(br["valid"])
    nb10 = nb.rolling(10, min_periods=10).mean()
    hi252 = px.rolling(252, min_periods=200).max()
    dist52 = px / hi252 - 1.0
    near52 = dist52 >= -0.05
    b2a = (near52 & (nb10 < 0) & br["valid"]).fillna(False)
    return ret, br, b2a


def cusum_alarms(x, k, h):
    """One-sided CUSUM; alarm at first t where S>h, then reset."""
    S = 0.0
    alarms = []
    for i, v in enumerate(x):
        if not np.isfinite(v):
            continue
        S = max(0.0, S + v - k)
        if S > h:
            alarms.append(i)
            S = 0.0
    return np.array(alarms, dtype=int)


def turn_mask(ret21past, ret21fwd):
    """turn_t = sign(fwd21) != sign(past21), both nonzero."""
    s_p = np.sign(ret21past)
    s_f = np.sign(ret21fwd)
    return (s_p != 0) & (s_f != 0) & (s_p != s_f)


def timing_stat(alarm_pos, turn, F=5):
    """frac alarms with a turn in next F days minus frac with turn in
    prev F days (excluding alarm day)."""
    n = len(turn)
    post = pre = 0
    for a in alarm_pos:
        w_post = turn[a + 1:a + 1 + F] if a + 1 + F <= n else turn[a + 1:]
        w_pre = turn[max(0, a - F):a]
        post += bool(np.any(w_post))
        pre += bool(np.any(w_pre))
    if len(alarm_pos) == 0:
        return np.nan, np.nan, np.nan
    return (post / len(alarm_pos) - pre / len(alarm_pos),
            post / len(alarm_pos), pre / len(alarm_pos))


def s3_cusum(B, rng, quick=False):
    ret, br, b2a = load_breadth_set()
    results = {}
    # x aligned to SET calendar; breadth-valid days only contribute,
    # invalid days -> NaN (CUSUM skips them)
    x = ((br["pct_adv"] - 50.0) / 100.0).where(br["valid"]).values
    # index turn series on the SET calendar
    past21 = ret.rolling(21, min_periods=15).sum().shift(21).values
    # past21 at t = sum ret[t-41..t-21]? define: prior 21d = ret[t-41:t-20]
    # simpler: prior21 = sum ret[t-41..t-21] -> rolling(21).sum().shift(21)
    fwd21 = fwd_ret(ret, 21).values
    # turn indicator uses fwd21 sign vs prior21 sign
    tm = turn_mask(past21, fwd21)
    tm = np.nan_to_num(tm.astype(float))

    for h in (0.50, 0.60):
        alarms = cusum_alarms(x, k=0.02, h=h)
        real, post_f, pre_f = timing_stat(alarms, tm, 5)
        # placebo: block-permute x in 21d blocks, regenerate alarms
        b = B // 4 if quick else B
        plac = np.empty(b)
        n = len(x)
        bl = 21
        nblk = int(np.ceil(n / bl))
        xv = np.where(np.isfinite(x), x, 0.0)
        for bb in range(b):
            perm = rng.permutation(nblk)
            xp = np.concatenate([xv[i * bl:(i + 1) * bl]
                                 for i in perm])[:n]
            # restore nan mask positions
            xp[~np.isfinite(x)] = np.nan
            al = cusum_alarms(xp, k=0.02, h=h)
            st, _, _ = timing_stat(al, tm, 5)
            plac[bb] = st
        # era halves: split alarms at median date
        ed = ret.index[alarms]
        m, med = era_halves_idx(ed) if len(ed) else (np.array([], bool), None)
        stat_e = {}
        for half, mm in (("e1", m), ("e2", ~m)):
            aa = alarms[mm] if len(alarms) else alarms
            stat_e[half] = timing_stat(aa, tm, 5)[0] \
                if len(aa) else np.nan
        results[f"h{h}"] = {
            "n_alarms": int(len(alarms)),
            "stat": real, "post_frac": post_f, "pre_frac": pre_f,
            "p": pval(real, plac, "greater"),
            "e1": stat_e.get("e1"), "e2": stat_e.get("e2"),
        }
        pd.DataFrame({"date": ret.index[alarms]}) \
            .to_csv(os.path.join(OUT, f"signal_sweep_s3_alarms_h{h}.csv"),
                    index=False)
    # B2a descriptive comparison: same timing stat on B2a state entries
    b2a_pos = np.flatnonzero(b2a.fillna(False).values)
    # episode starts only
    ep = b2a_pos[np.concatenate([[True], np.diff(b2a_pos) > 1])]
    st, pf, prf = timing_stat(ep, tm, 5)
    results["b2a_reference"] = {
        "n_episodes": int(len(ep)), "stat": st,
        "post_frac": pf, "pre_frac": prf}
    log("S3 done", {k: v.get("n_alarms", v.get("n_episodes"))
                    for k, v in results.items()})
    return results


# ================================================================== S4
def perm_entropy_rolling(ret, m=3, tau=1, win=60):
    """Rolling permutation entropy, order m, delay tau, window win.

    Patterns counted on embedding vectors (x_i..x_{i+(m-1)tau})."""
    from itertools import permutations
    x = ret.values.astype(float)
    n = len(x)
    perms = list(permutations(range(m)))
    pidx = {p: i for i, p in enumerate(perms)}
    nperm = len(perms)
    log2n = np.log2(nperm)
    pe = np.full(n, np.nan)
    # stride tricks per window is O(n*win); do it directly, n~12k fine
    emb_len = (m - 1) * tau + 1
    for t in range(win - 1, n):
        w = x[t - win + 1:t + 1]
        if not np.isfinite(w).all():
            continue
        counts = np.zeros(nperm)
        for i in range(0, win - emb_len + 1):
            v = w[i:i + emb_len:tau]
            # ordinal pattern of the m values
            order = tuple(np.argsort(v, kind="mergesort"))
            # pattern = ranks sequence
            ranks = np.empty(m, dtype=int)
            ranks[list(order)] = np.arange(m)
            counts[pidx[tuple(ranks)]] += 1
        p = counts / counts.sum()
        p = p[p > 0]
        pe[t] = -np.sum(p * np.log2(p)) / log2n
    return pd.Series(pe, index=ret.index)


def s4_entropy(frames, B, rng, quick=False):
    b = B // 4 if quick else B
    results = {}
    for name in ("SET50", "XAUUSD", "USDTHB"):
        ret = frames[name]["ret"]
        pe = perm_entropy_rolling(ret)
        pe.to_csv(os.path.join(OUT, f"signal_sweep_s4_pe_{name}.csv"))
        res = {"series": name, "n": int(pe.notna().sum()),
               "pe_mean": float(pe.mean()), "pe_std": float(pe.std())}
        v = pe.dropna()
        terc = pd.qcut(v.rank(method="first"), 3, labels=False) \
            .reindex(pe.index)
        for F in (5, 21):
            fw = fwd_ret(ret, F)
            fwex = fw - float(fw.mean())
            vol = fw.abs()  # |fwd return| as vol proxy
            cell = {}
            for tag, vv in (("vol", vol), ("signed", fwex)):
                real, plac = label_permutation_test(
                    terc, vv, lambda L, V: spread_stat(L, V, top=0,
                                                        bot=2), b, rng)
                # stat = low-PE minus high-PE (structured minus random)
                pos = np.flatnonzero(terc.notna().values
                                     & np.isfinite(vv.values))
                mm, _ = era_halves_idx(ret.index[pos])
                vv2 = vv.values
                e1 = spread_stat(terc.values[pos[mm]], vv2[pos[mm]],
                                 top=0, bot=2)
                e2 = spread_stat(terc.values[pos[~mm]], vv2[pos[~mm]],
                                 top=0, bot=2)
                cell[tag] = {"spread_lowPE_minus_highPE": real,
                             "p_greater": pval(real, plac, "greater"),
                             "p_less": pval(real, plac, "less"),
                             "e1": e1, "e2": e2, "n": int(len(pos))}
            res[f"F{F}"] = cell
        results[name] = res
        log("S4", name, "done")
    return results


# ================================================================== S5
def s5_wavelet(frames):
    """DESCRIPTIVE scale atlas: pywt.swt db4 levels 1..8 on SET50 ret.
    Report per-scale detail energy share + |corr| of each anomaly
    feature with each scale's detail coefficients."""
    import pywt
    ret = frames["SET50"]["ret"].dropna()
    level = 8
    # swt requires len % 2**level == 0 -> trim tail (edge loss ~256d,
    # documented; anomalies are scored on the retained span)
    n_full = len(ret)
    keep = (n_full // (2 ** level)) * (2 ** level)
    ret = ret.iloc[:keep]
    x = ret.values.astype(float)
    x = (x - x.mean()) / (x.std() + 1e-12)
    coeffs = pywt.swt(x, "db4", level=level, norm=True)
    # coeffs[i] = (cA_{level-i}, cD_{level-i}); detail j has period ~2^j*2?
    # map: list index i -> level L-i; detail scale j (1..level)
    details = {}
    for i, (ca, cd) in enumerate(coeffs):
        j = level - i  # 1..level
        details[j] = cd
    n = len(x)
    total_var = float(np.var(x))
    scale_energy = {}
    for j, d in details.items():
        d = d[:n] if len(d) >= n else np.pad(d, (0, n - len(d)))
        scale_energy[j] = float(np.var(d) / total_var) if total_var else np.nan
    # anomaly features (daily, aligned to ret.index)
    px = frames["SET50"]["close"]
    ret5 = np.log(px / px.shift(5))
    ret21 = np.log(px / px.shift(21))
    fwd5 = fwd_ret(ret, 5)
    fwd21 = fwd_ret(ret, 21)
    # (a) 5d reversal feature: expected fwd5 ~ -ret5 -> feature = -ret5
    #     correlate feature with fwd5? atlas: which scale carries the
    #     reversal ANOMALY = corr(scale_detail, fwd5) weighted by
    #     reversal signal strength. Simplest honest atlas: per scale,
    #     corr(detail_j, fwd5_ret) and corr(detail_j, fwd21_ret),
    #     plus energy share. The anomaly 'lives' where |corr| peaks.
    feats = {
        "rev5_feature_-ret5": (-ret5).reindex(ret.index).values,
        "mom21_feature_ret21": ret21.reindex(ret.index).values,
        "fwd5": fwd5.reindex(ret.index).values,
        "fwd21": fwd21.reindex(ret.index).values,
        "tom_feature": None,
    }
    # TOM feature: +1 on first 3 td of month else 0, interacted w/ ret
    months = pd.Series(ret.index, index=ret.index).groupby(
        [ret.index.year, ret.index.month])
    tom = np.zeros(n)
    pos = {d: i for i, d in enumerate(ret.index)}
    for _, g in months:
        days = list(g.index[:3])
        for d in days:
            if d in pos:
                tom[pos[d]] = 1.0
    tomf = pd.Series(tom, index=ret.index) * ret
    feats["tom_feature"] = tomf.values
    atlas = {}
    for fname, f in feats.items():
        if f is None:
            continue
        f = np.asarray(f, dtype=float)
        ok = np.isfinite(f)
        row = {}
        for j, d in details.items():
            dd = d[:n] if len(d) >= n else np.pad(d, (0, n - len(d)))
            m = ok & np.isfinite(dd)
            if m.sum() < 100 or f[m].std() == 0 or dd[m].std() == 0:
                row[j] = np.nan
            else:
                row[j] = float(np.corrcoef(f[m], dd[m])[0, 1])
        atlas[fname] = row
    out = {
        "wavelet": "db4", "transform": "swt (maximal overlap)",
        "levels": level,
        "nominal_periods": {str(j): f"{2**j}-{2**(j+1)}d"
                            for j in sorted(details)},
        "scale_energy_share": {str(j): v for j, v in
                               sorted(scale_energy.items())},
        "feature_detail_corr": {
            k: {str(j): (None if not np.isfinite(v) else round(v, 4))
                for j, v in sorted(row.items())}
            for k, row in atlas.items()},
    }
    return out


# ================================================================== S6
def periodogram_peak(x, periods_grid):
    """FFT periodogram peak power + period in the 5..120d band.
    Regular daily sampling => equivalent to Lomb-Scargle. Evaluated
    on the native rfft frequency grid (denser than periods_grid);
    periods_grid kept for API compatibility / era-half calls."""
    x = np.asarray(x, dtype=float)
    x = x[np.isfinite(x)]
    n = len(x)
    xd = x - x.mean()
    spec = np.abs(np.fft.rfft(xd)) ** 2
    freqs = np.fft.rfftfreq(n, d=1.0)  # cycles/day
    pers = np.where(freqs > 0, 1.0 / np.maximum(freqs, 1e-12), np.inf)
    band = (pers >= periods_grid.min()) & (pers <= periods_grid.max())
    band[0] = False
    idx = np.flatnonzero(band)
    i = idx[int(np.argmax(spec[idx]))]
    return float(spec[i] / (np.sum(xd ** 2) + 1e-12)), float(pers[i]), spec


def s6_spectral(frames, B, rng, quick=False):
    b = B // 4 if quick else B
    periods = np.linspace(5, 120, 400)
    results = {}
    for name in ("SET50", "XAUUSD", "USDTHB"):
        df = frames[name]
        res = {}
        for tag, ser in (("ret", df["ret"]), ("absret", df["ret"].abs())):
            x = ser.values.astype(float)
            x = x[np.isfinite(x)]
            # restrict to common valid span
            real_pow, real_per, _ = periodogram_peak(x, periods)
            # null: 21d block permutation (preserves short-range
            # autocorr, destroys phase coherence at tested periods)
            n = len(x)
            bl = 21
            nblk = int(np.ceil(n / bl))
            plac = np.empty(b)
            for bb in range(b):
                perm = rng.permutation(nblk)
                xp = np.concatenate([x[i * bl:(i + 1) * bl]
                                     for i in perm])[:n]
                pp, _, _ = periodogram_peak(xp, periods)
                plac[bb] = pp
            p = pval(real_pow, plac, "greater")
            # era halves: peak period on each half
            half = n // 2
            _, per1, _ = periodogram_peak(x[:half], periods)
            _, per2, _ = periodogram_peak(x[half:], periods)
            era_ok = (abs(per1 - real_per) / real_per <= 0.20
                      and abs(per2 - real_per) / real_per <= 0.20)
            res[tag] = {
                "peak_period_d": real_per, "peak_power": real_pow,
                "p": p, "era_peak1": per1, "era_peak2": per2,
                "era_consistent": bool(era_ok),
                "n": n,
            }
        results[name] = res
        log("S6", name, "done")
    return results


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true",
                    help="B//4 placebo draws")
    ap.add_argument("--only", default=None,
                    help="comma list S1..S6")
    a = ap.parse_args()
    only = set(a.only.split(",")) if a.only else None
    want = lambda k: not only or k in only

    os.makedirs(OUT, exist_ok=True)
    with open(REGYML) as fh:
        import yaml
        yaml.safe_load(fh)  # prereg must exist; content fixed already
    rng = np.random.default_rng(SEED)
    B = 1000

    frames = series_frame()
    log("series loaded:",
        {k: (str(v.index[0].date()), str(v.index[-1].date()),
             len(v)) for k, v in frames.items()})

    results = {"meta": {"seed": SEED, "B": B, "quick": a.quick,
                        "registered": "research/signal_sweep.yml"}}
    if want("S1"):
        results["S1_residual_surprise"] = s1_surprise(frames, B, rng, a.quick)
    if want("S2"):
        results["S2_bocpd_legs"] = s2_bocpd(frames, B, rng, a.quick)
    if want("S3"):
        results["S3_cusum_breadth"] = s3_cusum(B, rng, a.quick)
    if want("S4"):
        results["S4_permutation_entropy"] = s4_entropy(frames, B, rng,
                                                      a.quick)
    if want("S5"):
        results["S5_wavelet_atlas"] = s5_wavelet(frames)
    if want("S6"):
        results["S6_spectral"] = s6_spectral(frames, B, rng, a.quick)

    outj = os.path.join(OUT, "signal_sweep_summary.json")
    with open(outj, "w") as fh:
        json.dump(results, fh, indent=1, default=str)
    log("wrote", outj)


if __name__ == "__main__":
    main()
