#!/usr/bin/env python3
"""spectral_screen.py — wavelet-band spectral screen (card
signal-geom-spectral-screen / MED-2574).

Cheap first pass over the edge-exhaust-signal-geometry program: does
any frequency band of SET / MAI / FX / gold carry predictive power
that mom6 (126d lookback) misses?

Method
------
Two decompositions per series, run through the same inference:

  zp     — level-5 DWT (pywt, db4, symmetric padding) of log-price.
           Detail level j covers periods [2^j, 2^(j+1)] trading days
           at daily sampling, so the six reconstruction bands map 1:1
           onto the spec grid:
               d1 2-4d | d2 4-8d | d3 8-16d | d4 16-32d | d5 32-64d
               | a5 64d+
           WARNING: the DWT is zero-phase — each reconstructed value
           at t mixes data from roughly +/- (2^j * 7) bars around t.
           zp results are an IN-SAMPLE UPPER BOUND, not tradeable.

  causal — scipy Butterworth band-pass (order 3, sosfilt = forward
           only) on log-price with edges matched to the same bands.
           Uses only past data; group delay is part of the signal.
           This is the honest tradeable check.

Per band two feature flavors (standardized by trailing 252d std):

  mom — band momentum: b_j(t) - b_j(t - L_j), L_j = band centre
        {3,6,12,24,48,96}d. "Is price rising/falling at this scale?"
  rev — band reversion: -(b_j(t) - mean(b_j, 2*L_j)). "Is price
        stretched away from the band's own cycle mean?"

Inference per (series, band, flavor, horizon {1,5,20,63}d):

  evt_up / evt_dn — event study via clustered_edge: days with
      z > +1 fire long, z < -1 fire short (short side evaluated on
      negated returns vs negated baseline). edge/t/p with
      Newey-West lag h-1, IS/OOS split-half on the daily diffs,
      BH-FDR q=0.05 across the event grid, cost = registry 30bp RT.
  allday — every-day direction timing: signed forward return
      s(t)*ret vs unconditional mean (same clustered stats). No
      cost gate (overlapping holds aren't directly tradeable);
      reported as supporting evidence.

Reference: mom6 (126d price momentum, causal by construction) through
the same evt + allday machinery.

Regime leg: per band, energy e_j = rolling-mean(b_j^2, L_j); high vs
low median split -> mean |fwd ret| edge (volatility forecasting,
not direction). Separate BH grid.

SOPWAV-style leg: per series, one-step-ahead log-return forecast =
sum over components of AR(1) forecasts (phi, component means
estimated on the IS half) vs historical-mean and random-walk
benchmarks; OOS MSE + directional hit rate. Run on BOTH
decompositions — the zp version is lookahead-inflated, the causal
version is the honest number.

Bench leg: SET-EW — equal-weight index of SET50 u SET100 PIT
members (set_pit_stocks/*.csv gated by set_constituents_pit.csv
membership intervals, delisted names included) screened as a 7th
series so index-level findings can be checked against the broad
universe.

Verdicts per band (aggregated across series, driven by the CAUSAL
pass):
  predictive      >=1 causal event cell survives FDR+cost+IS/OOS
  regime-feature  no return edge but causal volatility leg survives
  dead            neither (zp-only survivors are flagged lookahead)

Data is gitignored lab data — pass --data-dir at a checkout that has
it (e.g. the tony-dell exec checkout).

Usage:
    ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/.venv/bin/python \
        experiments/trading-strategy-eval/spectral_screen.py \
        --data-dir ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
        --out-json docs/reports/edge-exhaust/spectral-screen-2026-12-15.json
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
import pywt
from scipy import signal as spsig

ROOT = Path(__file__).resolve().parent

HORIZONS = (1, 5, 20, 63)
BAND_NAMES = ["2-4d", "4-8d", "8-16d", "16-32d", "32-64d", "64d+"]
CENTER_D = [3, 6, 12, 24, 48, 96]        # band centre periods (days)
# causal band edges in cycles/day (fs = 1/day, Nyquist = 0.5)
BAND_FREQS = [(0.25, 0.499), (0.125, 0.25), (0.0625, 0.125),
              (0.03125, 0.0625), (0.015625, 0.03125), (0.0, 0.015625)]
WAVELET = "db4"
LEVEL = 5
TRIM = 64                                # zp: bars dropped each end
CAUSAL_TRIM_L = 252                      # causal: startup transient
CAUSAL_TRIM_R = 64
Z_THRESH = 1.0
Z_WIN = 252
Z_MIN = 126
COST_RT = 0.003                          # registry 0.15%/side -> 30bp RT
FDR_Q = 0.05
MOM6_LB = 126
MIN_EVENTS = 30
BUTTER_ORDER = 3


def _load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ce = _load_module("clustered_edge", ROOT / "clustered_edge.py")


# ------------------------------------------------------------ data --

def _close_series(csv_path, col="close"):
    df = pd.read_csv(csv_path, parse_dates=["date"])
    df = df.set_index("date").sort_index()
    df = df[~df.index.duplicated(keep="last")]
    return df[col].astype(float)


def load_series(data_dir):
    """Return {name: pd.Series close} for the screen universe."""
    d = Path(data_dir)
    out = {}
    for name, fn in [("SET", "set.csv"), ("MAI", "mai.csv"),
                     ("XAUUSD", "xau_usd.csv"), ("USDTHB", "usd_thb.csv"),
                     ("DXY", "dxy.csv")]:
        out[name] = _close_series(d / fn)
    xau = out.pop("XAUUSD")
    thb = out.pop("USDTHB")
    j = pd.concat([xau.rename("x"), thb.rename("t")], axis=1,
                  join="inner", sort=False).dropna()
    out["XAUUSD"] = j["x"]
    out["USDTHB"] = j["t"]
    out["XAUTHB"] = j["x"] * j["t"]
    out["SET-EW"] = build_set_ew_bench(d)
    return {k: v.sort_index() for k, v in out.items()}


def _member_intervals(symbol, pit_df):
    """Merged (valid_from, valid_to) membership intervals for one
    symbol across SET50 u SET100, as np.datetime64 pairs."""
    sub = pit_df[pit_df["symbol"] == symbol]
    iv = sorted(zip(pd.to_datetime(sub["valid_from"]).values,
                    pd.to_datetime(sub["valid_to"]).values))
    merged = []
    for a, b in iv:
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged


def build_set_ew_bench(data_dir):
    """Equal-weight daily-return index over PIT SET50 u SET100
    members. Delisted names included; a stock contributes a return
    only on days inside its membership intervals."""
    d = Path(data_dir)
    pit_csv = d / "set_constituents_pit.csv"
    stock_dir = d / "set_pit_stocks"
    pit_df = pd.read_csv(pit_csv)
    frames = []
    for f in sorted(stock_dir.glob("*.csv")):
        sym = f.stem
        try:
            df = pd.read_csv(f, parse_dates=["date"])
        except Exception:
            continue
        if not {"date", "close"} <= set(df.columns):
            continue
        df = df.set_index("date").sort_index()
        df = df[~df.index.duplicated(keep="last")]
        if len(df) < 2 * MIN_EVENTS:
            continue
        iv = _member_intervals(sym, pit_df)
        if not iv:
            continue
        dates = df.index.values
        mask = np.zeros(len(df), dtype=bool)
        for a, b in iv:
            mask |= (dates >= np.datetime64(a)) & (dates <= np.datetime64(b))
        ret = df["close"].astype(float).pct_change()
        frames.append(ret.where(mask).rename(sym))
    if not frames:
        return pd.Series(dtype=float)
    panel = pd.concat(frames, axis=1, sort=False)
    ew_ret = panel.mean(axis=1, skipna=True)
    ew_ret = ew_ret.dropna().sort_index()   # union index is unsorted
    bench = (1.0 + ew_ret).cumprod()
    bench.name = "SET-EW"
    return bench


# -------------------------------------------------------- wavelets --

def decompose_bands_zp(close):
    """Zero-phase DWT bands. Returns (bands dict, comps list ordered
    a5,d5,d4,d3,d2,d1). NON-CAUSAL — upper bound only."""
    s = close.dropna().astype(float)
    logp = np.log(s.values)
    coeffs = pywt.wavedec(logp, WAVELET, level=LEVEL, mode="symmetric")
    bands = {}
    comps = []
    order = ["a"] + list(range(LEVEL, 0, -1))   # a5,d5,d4,d3,d2,d1
    for i, key in enumerate(order):
        kept = [np.zeros_like(c) for c in coeffs]
        kept[i] = coeffs[i]
        rec = pywt.waverec(kept, WAVELET, mode="symmetric")
        if len(rec) < len(logp):
            rec = np.pad(rec, (0, len(logp) - len(rec)))
        rec = rec[: len(logp)]
        name = "64d+" if key == "a" else f"{2 ** key}-{2 ** (key + 1)}d"
        bands[name] = pd.Series(rec, index=s.index)
        comps.append(pd.Series(rec, index=s.index))
    return bands, comps


def decompose_bands_causal(close):
    """Causal Butterworth band-pass of log-price. Returns (bands dict,
    comps list in BAND_NAMES order). Uses only past data."""
    s = close.dropna().astype(float)
    x = np.log(s.values)
    bands = {}
    comps = []
    for name, (lo, hi) in zip(BAND_NAMES, BAND_FREQS):
        if lo == 0.0:
            sos = spsig.butter(BUTTER_ORDER, hi, btype="low",
                               fs=1.0, output="sos")
        else:
            sos = spsig.butter(BUTTER_ORDER, [lo, hi], btype="band",
                               fs=1.0, output="sos")
        y = spsig.sosfilt(sos, x)
        ser = pd.Series(y, index=s.index)
        bands[name] = ser
        comps.append(ser)
    # comps order: 2-4d..64d+ — reorder to a5..d1 equivalent not needed;
    # SOPWAV sums all comps so order is irrelevant.
    return bands, comps


# --------------------------------------------------------- features --

def band_features(band_series, center_d):
    """Return DataFrame with mom/rev raw features for one band."""
    b = band_series
    mom = b - b.shift(center_d)
    loc_mean = b.rolling(2 * center_d, min_periods=center_d).mean()
    rev = -(b - loc_mean)
    return pd.DataFrame({"mom": mom, "rev": rev})


def zscore_causal(x, win=Z_WIN, minp=Z_MIN):
    sd = x.rolling(win, min_periods=minp).std()
    return x / sd.replace(0, np.nan)


def fwd_returns(close, h):
    """close(t) -> close(t+h) simple return, indexed by signal date."""
    return close.shift(-h) / close - 1.0


# ---------------------------------------------------------- inference --

def _nw_stats(diffs, nw_lag):
    n = len(diffs)
    if n < 3:
        return dict(edge=float("nan"), t=float("nan"), n_days=n,
                    p=float("nan"))
    mean = sum(diffs) / n
    u = [x - mean for x in diffs]
    s2 = sum(v * v for v in u) / n
    for lag in range(1, min(nw_lag, n - 1) + 1):
        w = 1.0 - lag / (nw_lag + 1.0)
        cov = sum(u[i] * u[i - lag] for i in range(lag, n)) / n
        s2 += 2.0 * w * cov
    var_mean = s2 / n
    if var_mean <= 0:
        return dict(edge=mean, t=0.0, n_days=n, p=1.0)
    t = mean / math.sqrt(var_mean)
    return dict(edge=mean, t=float(t), n_days=n,
                p=math.erfc(abs(t) / math.sqrt(2.0)))


def _split_half(diffs):
    n = len(diffs)
    if n < 6:
        return None, None
    mid = n // 2
    return diffs[:mid], diffs[mid:]


def _bh_flags(pvals, q=FDR_Q):
    m = len(pvals)
    if m == 0:
        return []
    order = np.argsort(pvals)
    ps = np.asarray(pvals, dtype=float)[order]
    thresh = np.arange(1, m + 1) / m * q
    below = ps <= thresh
    rejected = np.zeros(m, dtype=bool)
    if below.any():
        rejected[order[: int(np.max(np.nonzero(below))) + 1]] = True
    return rejected.tolist()


def cell_stats(signal_pairs, base_pairs, h):
    """clustered_edge + IS/OOS for one cell. signal_pairs/base_pairs:
    lists of (date_str, ret)."""
    if len(signal_pairs) < MIN_EVENTS:
        return None
    baselines = ce.day_baselines(base_pairs)
    r = ce.daily_collapsed_edge(signal_pairs, baselines, nw_lag=h - 1)
    if not r["daily_diffs"]:
        return None
    is_d, oos_d = _split_half(r["daily_diffs"])
    is_s = _nw_stats(is_d, h - 1) if is_d else None
    oos_s = _nw_stats(oos_d, h - 1) if oos_d else None

    def _edge(x):
        return x if x else {}

    is_e, oos_e = _edge(is_s), _edge(oos_s)
    return dict(
        n_sig=len(signal_pairs), n_days=r["n_days"],
        edge=r["edge"], t=r["t"], p=r["p"],
        mean_sig=r["mean_sig"], mean_base=r["mean_base"],
        mean_net=(r["mean_sig"] - COST_RT
                  if r["mean_sig"] == r["mean_sig"] else None),
        is_edge=is_e.get("edge"), is_t=is_e.get("t"),
        is_n=is_e.get("n_days", 0),
        oos_edge=oos_e.get("edge"), oos_t=oos_e.get("t"),
        oos_n=oos_e.get("n_days", 0))


def cell_stats_excess(signal_pairs, base_mean, h):
    """Event-study edge vs a SCALAR unconditional-mean baseline.

    Needed for single-series screens: clustered_edge.day_baselines
    collapses to the same observation per day on one series, which
    would zero out every diff. Here baseline_by_date is pinned to
    base_mean for every signal day, so diff = sig_ret - base_mean.
    """
    if len(signal_pairs) < MIN_EVENTS:
        return None
    baselines = {d: base_mean for d, _ in signal_pairs}
    r = ce.daily_collapsed_edge(signal_pairs, baselines, nw_lag=h - 1)
    if not r["daily_diffs"]:
        return None
    is_d, oos_d = _split_half(r["daily_diffs"])
    is_s = _nw_stats(is_d, h - 1) if is_d else None
    oos_s = _nw_stats(oos_d, h - 1) if oos_d else None

    def _edge(x):
        return x if x else {}

    is_e, oos_e = _edge(is_s), _edge(oos_s)
    return dict(
        n_sig=len(signal_pairs), n_days=r["n_days"],
        edge=r["edge"], t=r["t"], p=r["p"],
        mean_sig=r["mean_sig"], mean_base=base_mean,
        mean_net=(r["mean_sig"] - COST_RT
                  if r["mean_sig"] == r["mean_sig"] else None),
        is_edge=is_e.get("edge"), is_t=is_e.get("t"),
        is_n=is_e.get("n_days", 0),
        oos_edge=oos_e.get("edge"), oos_t=oos_e.get("t"),
        oos_n=oos_e.get("n_days", 0))


def _pairs(dates, rets):
    return [(d.strftime("%Y-%m-%d"), float(r))
            for d, r in zip(dates, rets) if r == r]


def _apply_fdr_and_flags(cells, is_vol=False):
    """Attach bh_reject + survives to every cell in a dict."""
    keys = sorted(cells)
    rej = _bh_flags([cells[k]["p"] for k in keys])
    survivors = []
    for k, flag in zip(keys, rej):
        v = cells[k]
        v["bh_reject"] = bool(flag)
        edge_ok = v["edge"] == v["edge"]
        same_sign = edge_ok and all(
            x is not None and x == x and x != 0
            and math.copysign(1, x) == math.copysign(1, v["edge"])
            for x in (v["is_edge"], v["oos_edge"]))
        if is_vol:
            v["survives"] = bool(flag and edge_ok and v["edge"] > 0
                                 and same_sign)
        else:
            v["survives"] = bool(
                flag and v["mean_net"] is not None and v["mean_net"] > 0
                and v["edge"] > 0 and same_sign)
        if v["survives"]:
            survivors.append({"cell": k, **v})
    return survivors


def run_band_pass(close, bands, idx_t, fwd, tag):
    """All band cells for one decomposition. Returns
    (evt_grid, allday, vol_cells)."""
    grid, allday, vol_cells = {}, {}, {}
    for bname, L in zip(BAND_NAMES, CENTER_D):
        bser = bands[bname]
        feats = band_features(bser, L)
        for flavor in ("mom", "rev"):
            z = zscore_causal(feats[flavor])
            zt = z.loc[idx_t]
            zv = zt.values
            for h in HORIZONS:
                fr = fwd[h].loc[idx_t]
                all_pairs = _pairs(idx_t, fr.values)
                fr_v = fr.values
                mu = float(np.nanmean(fr_v))
                mu_abs = float(np.nanmean(np.abs(fr_v)))
                # allday signed direction vs unconditional mean
                sgn = np.sign(zv)
                signed = sgn * fr_v
                mask = np.isfinite(signed) & (sgn != 0)
                ad = cell_stats(_pairs(idx_t[mask], signed[mask]),
                                all_pairs, h)
                if ad:
                    ad["kind"] = "allday"
                    allday[f"{tag}|{bname}|{flavor}|h{h}"] = ad
                # event cells — scalar unconditional-mean baseline
                for side, m in (("up", zv > Z_THRESH),
                                ("dn", zv < -Z_THRESH)):
                    vv = fr_v.copy()
                    bmu = mu
                    if side == "dn":
                        vv = -vv
                        bmu = -mu
                    ok = m & np.isfinite(vv)
                    st = cell_stats_excess(_pairs(idx_t[ok], vv[ok]),
                                           bmu, h)
                    if st:
                        st["kind"] = "evt"
                        st["side"] = side
                        grid[f"{tag}|{bname}|{flavor}-evt-{side}"
                             f"|h{h}"] = st
        # regime leg: band energy -> |fwd ret|
        energy = (bser ** 2).rolling(
            L, min_periods=max(1, L // 2)).mean()
        e_med = energy.loc[idx_t].median()
        hi = (energy.loc[idx_t] > e_med).values
        for h in HORIZONS:
            fr = fwd[h].loc[idx_t]
            absret = fr.abs().values
            mu_abs = float(np.nanmean(absret))
            st = cell_stats_excess(_pairs(idx_t[hi], absret[hi]),
                                   mu_abs, h)
            if st:
                st["kind"] = "vol"
                st["side"] = "hiE"
                vol_cells[f"{tag}|{bname}|vol|h{h}"] = st
    return grid, allday, vol_cells


def run_mom6(close, idx_t, fwd):
    """mom6 reference cells (causal). Returns (evt_grid, allday)."""
    grid, allday = {}, {}
    logp = np.log(close)
    m6 = logp - logp.shift(MOM6_LB)
    m6z = zscore_causal(m6)
    for h in HORIZONS:
        fr = fwd[h]
        fr_v = fr.loc[idx_t].values
        all_pairs = _pairs(idx_t, fr_v)
        mu = float(np.nanmean(fr_v))
        sig = np.sign(m6z.loc[idx_t].values)
        signed = sig * fr_v
        mask = np.isfinite(signed)
        ad = cell_stats(_pairs(idx_t[mask], signed[mask]), all_pairs, h)
        if ad:
            ad["kind"] = "allday"
            allday[f"mom6|allday|h{h}"] = ad
        zv = m6z.loc[idx_t].values
        for side, m in (("up", zv > Z_THRESH),
                        ("dn", zv < -Z_THRESH)):
            vv = fr_v.copy()
            bmu = mu
            if side == "dn":
                vv = -vv
                bmu = -mu
            ok = m & np.isfinite(vv)
            st = cell_stats_excess(_pairs(idx_t[ok], vv[ok]), bmu, h)
            if st:
                st["kind"] = "evt"
                st["side"] = side
                grid[f"mom6|evt-{side}|h{h}"] = st
    return grid, allday


# ------------------------------------------------------ SOPWAV ------

def sopwav_eval(close, comps, split_frac=0.6):
    """One-step-ahead log-return forecast = sum of per-component AR(1)
    forecasts vs historical-mean and random-walk. comps: list of
    component Series covering the full close index (any order — the
    forecast sums them)."""
    logp = np.log(close.dropna().astype(float))
    s = close.dropna().astype(float)
    comp_mat = np.column_stack(
        [c.reindex(s.index).ffill().bfill().values for c in comps])
    lp = logp.values
    n = len(lp)
    if n < 500 or comp_mat.shape[0] != n:
        return None
    split = int(n * split_frac)
    k = comp_mat.shape[1]
    phi = np.zeros(k)
    mu_c = np.zeros(k)
    for j in range(k):
        x = comp_mat[:split, j]
        x0, x1 = x[:-1], x[1:]
        vx = np.var(x0)
        phi[j] = (np.cov(x0, x1)[0, 1] / vx) if vx > 0 else 0.0
        phi[j] = float(np.clip(phi[j], -0.99, 0.999))
        denom = 1 - phi[j]
        mu_c[j] = (float(np.mean(x1 - phi[j] * x0)) / denom
                   if abs(denom) > 1e-6 else 0.0)
    dlog = np.diff(lp)
    mu_ret_is = float(np.mean(dlog[:split]))
    errs_band, errs_mean, errs_rw = [], [], []
    hits_band = hits_mean = 0
    cnt = 0
    for t in range(split, n - 1):
        pred_comp = phi * comp_mat[t] + mu_c * (1 - phi)
        pred_ret_band = float(np.sum(pred_comp)) - lp[t]
        actual = lp[t + 1] - lp[t]
        errs_band.append((pred_ret_band - actual) ** 2)
        errs_mean.append((mu_ret_is - actual) ** 2)
        errs_rw.append((0.0 - actual) ** 2)
        if pred_ret_band * actual > 0:
            hits_band += 1
        if mu_ret_is * actual > 0:
            hits_mean += 1
        cnt += 1
    if cnt < 50:
        return None
    return dict(
        n_oos=cnt, split_date=str(s.index[split].date()),
        mse_band_sum=float(np.mean(errs_band)),
        mse_hist_mean=float(np.mean(errs_mean)),
        mse_random_walk=float(np.mean(errs_rw)),
        band_beats_mean=bool(np.mean(errs_band) < np.mean(errs_mean)),
        band_beats_rw=bool(np.mean(errs_band) < np.mean(errs_rw)),
        hit_band=hits_band / cnt, hit_mean=hits_mean / cnt,
        phi=[round(float(p), 4) for p in phi])


# ------------------------------------------------------------- main --

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--out-json", required=True)
    ap.add_argument("--out-md", default=None)
    ap.add_argument("--skip-bench", action="store_true")
    ap.add_argument("--decomp", choices=["both", "zp", "causal"],
                    default="both")
    args = ap.parse_args()

    series = load_series(args.data_dir)
    if args.skip_bench:
        series.pop("SET-EW", None)

    passes = {"zp": {}, "causal": {}}
    allday_all = {"zp": {}, "causal": {}}
    vol_all = {"zp": {}, "causal": {}}
    mom6_evt, mom6_ad = {}, {}
    sopwav = {"zp": {}, "causal": {}}

    for sname, close in series.items():
        if len(close) < 400:
            continue
        fwd = {h: fwd_returns(close, h) for h in HORIZONS}

        idx_full = close.dropna().index
        idx_c = idx_full[CAUSAL_TRIM_L: -CAUSAL_TRIM_R]
        idx_z = idx_full[TRIM: -TRIM]

        # mom6 reference — causal, computed once
        g6, a6 = run_mom6(close, idx_c, fwd)
        for k, v in g6.items():
            mom6_evt[f"{sname}|{k}"] = v
        for k, v in a6.items():
            mom6_ad[f"{sname}|{k}"] = v

        if args.decomp in ("both", "zp"):
            bands_z, comps_z = decompose_bands_zp(close)
            g, a, v = run_band_pass(close, bands_z, idx_z, fwd, "zp")
            for k2, v2 in g.items():
                passes["zp"][f"{sname}|{k2}"] = v2
            for k2, v2 in a.items():
                allday_all["zp"][f"{sname}|{k2}"] = v2
            for k2, v2 in v.items():
                vol_all["zp"][f"{sname}|{k2}"] = v2
            sw = sopwav_eval(close, comps_z)
            if sw:
                sopwav["zp"][sname] = sw

        if args.decomp in ("both", "causal"):
            bands_c, comps_c = decompose_bands_causal(close)
            g, a, v = run_band_pass(close, bands_c, idx_c, fwd,
                                    "causal")
            for k2, v2 in g.items():
                passes["causal"][f"{sname}|{k2}"] = v2
            for k2, v2 in a.items():
                allday_all["causal"][f"{sname}|{k2}"] = v2
            for k2, v2 in v.items():
                vol_all["causal"][f"{sname}|{k2}"] = v2
            sw = sopwav_eval(close, comps_c)
            if sw:
                sopwav["causal"][sname] = sw

    # ------------------------------------------------ FDR + verdicts --
    summary = {}
    for tag in ("zp", "causal"):
        evt_surv = _apply_fdr_and_flags(passes[tag], is_vol=False)
        vol_surv = _apply_fdr_and_flags(vol_all[tag], is_vol=True)
        m_surv = []
        mkeys = sorted(mom6_evt)
        mrej = _bh_flags([mom6_evt[k]["p"] for k in mkeys])
        for k, flag in zip(mkeys, mrej):
            vv = mom6_evt[k]
            vv["bh_reject"] = bool(flag)
            edge_ok = vv["edge"] == vv["edge"]
            same_sign = edge_ok and all(
                x is not None and x == x and x != 0
                and math.copysign(1, x) == math.copysign(1, vv["edge"])
                for x in (vv["is_edge"], vv["oos_edge"]))
            vv["survives"] = bool(
                flag and vv["mean_net"] is not None
                and vv["mean_net"] > 0 and vv["edge"] > 0 and same_sign)
            if vv["survives"]:
                m_surv.append({"cell": k, **vv})
        summary[tag] = dict(
            n_evt=len(passes[tag]), survivors=evt_surv,
            n_vol=len(vol_all[tag]), vol_survivors=vol_surv,
            mom6_survivors=m_surv)

    # band verdicts — driven by the causal pass
    band_verdicts = {}
    for bname in BAND_NAMES:
        # cells are keyed "<sname>|<tag>|<band>|..."
        c_evt = {k: v for k, v in passes["causal"].items()
                 if f"|causal|{bname}|" in k}
        c_vol = {k: v for k, v in vol_all["causal"].items()
                 if f"|causal|{bname}|" in k}
        z_evt = {k: v for k, v in passes["zp"].items()
                 if f"|zp|{bname}|" in k}
        c_ad = {k: v for k, v in allday_all["causal"].items()
                if f"|causal|{bname}|" in k}
        z_ad = {k: v for k, v in allday_all["zp"].items()
                if f"|zp|{bname}|" in k}
        surv = [k for k, v in c_evt.items() if v.get("survives")]
        vsurv = [k for k, v in c_vol.items() if v.get("survives")]
        zsurv = [k for k, v in z_evt.items() if v.get("survives")]
        ad_strong = [k for k, v in c_ad.items()
                     if v["t"] == v["t"] and abs(v["t"]) > 2.5
                     and v["edge"] == v["edge"] and v["edge"] > 0]
        zad_strong = [k for k, v in z_ad.items()
                      if v["t"] == v["t"] and abs(v["t"]) > 2.5
                      and v["edge"] == v["edge"] and v["edge"] > 0]
        if surv:
            verdict = "predictive"
        elif vsurv:
            verdict = "regime-feature"
        elif zsurv:
            verdict = "dead"          # zp-only = lookahead artifact
        else:
            verdict = "dead"
        band_verdicts[bname] = dict(
            verdict=verdict,
            causal=dict(n_evt=len(c_evt), n_surv=len(surv),
                        surv_cells=surv[:8],
                        n_allday=len(c_ad), n_allday_strong=len(ad_strong),
                        n_vol=len(c_vol), n_vol_surv=len(vsurv),
                        vol_cells=vsurv[:8]),
            zp=dict(n_evt=len(z_evt), n_surv=len(zsurv),
                    surv_cells=zsurv[:8],
                    n_allday=len(z_ad), n_allday_strong=len(zad_strong)),
            lookahead_only=bool(zsurv and not surv))

    result = dict(
        card="signal-geom-spectral-screen",
        generated=pd.Timestamp.now(tz="Asia/Bangkok").isoformat(),
        params=dict(wavelet=WAVELET, level=LEVEL, trim=TRIM,
                    causal_trim=(CAUSAL_TRIM_L, CAUSAL_TRIM_R),
                    butter_order=BUTTER_ORDER,
                    band_freqs_cyc_per_day=BAND_FREQS,
                    bands=BAND_NAMES, center_d=CENTER_D,
                    z_thresh=Z_THRESH, z_win=Z_WIN,
                    horizons=list(HORIZONS), cost_rt=COST_RT,
                    fdr_q=FDR_Q, mom6_lookback=MOM6_LB,
                    decomp=args.decomp),
        series={k: dict(n=len(v),
                        first=str(v.index[0].date()),
                        last=str(v.index[-1].date()))
                for k, v in series.items()},
        passes={tag: dict(
            n_evt=summary[tag]["n_evt"],
            n_survivors=len(summary[tag]["survivors"]),
            survivors=summary[tag]["survivors"],
            n_vol=summary[tag]["n_vol"],
            n_vol_survivors=len(summary[tag]["vol_survivors"]),
            vol_survivors=summary[tag]["vol_survivors"],
            n_mom6_survivors=len(summary[tag]["mom6_survivors"]),
            mom6_survivors=summary[tag]["mom6_survivors"],
            evt_cells=passes[tag],
            allday_cells=allday_all[tag],
            vol_cells=vol_all[tag]) for tag in ("zp", "causal")
            if args.decomp in ("both", tag)},
        mom6_allday_cells=mom6_ad,
        band_verdicts=band_verdicts,
        sopwav=sopwav)

    out_json = Path(args.out_json)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(result, indent=1, default=str))
    print(f"wrote {out_json}")
    for tag in ("zp", "causal"):
        if tag in result["passes"]:
            p = result["passes"][tag]
            print(f"[{tag}] evt={p['n_evt']} surv={p['n_survivors']} "
                  f"vol={p['n_vol']} vol_surv={p['n_vol_survivors']} "
                  f"mom6_surv={p['n_mom6_survivors']}")
    for b, v in band_verdicts.items():
        c, z = v["causal"], v["zp"]
        print(f"  {b:>7}: {v['verdict']:<14} "
              f"causal evt={c['n_evt']} surv={c['n_surv']} "
              f"ad_strong={c['n_allday_strong']} vol_surv={c['n_vol_surv']}"
              f" | zp surv={z['n_surv']} ad_strong={z['n_allday_strong']}")
    for tag in sopwav:
        for s, v in sopwav[tag].items():
            print(f"  sopwav[{tag}] {s:>7}: band<mean={v['band_beats_mean']}"
                  f" band<rw={v['band_beats_rw']} "
                  f"hit={v['hit_band']:.3f}/{v['hit_mean']:.3f}")


if __name__ == "__main__":
    main()
