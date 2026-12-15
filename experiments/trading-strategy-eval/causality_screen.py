#!/usr/bin/env python3
"""causality_screen.py — transfer-entropy + wavelet-coherence lead-lag
screen across the gold/THB/DXY/SET/MAI complex.

Card signal-geom-causality (OPS-2577), program
edge-exhaust-signal-geometry. Question: does THB weakness LEAD
gold-in-THB returns? does DXY lead XAU? is any of it nonlinear, or is
the "edge" just linear comovement / gold beta?

Series (daily close -> log returns, pairwise inner-joined on dates):

  xau      XAU/USD spot            data/xau_usd.csv
  thb      USD/THB (extended 1991) data/usd_thb_extended.csv
  dxy      Dollar index            data/dxy.csv
  set      SET index (^SET.BK)     data/set.csv
  mai      MAI index               data/mai.csv
  goldthb  gold-in-THB = xau*thb   derived (log returns add exactly;
           pairs involving it are flagged `mechanical` — goldthb_ret
           = xau_ret + thb_ret, so component->composite TE partly
           reflects shared variance, not new information)

Transfer entropy (IDTxl-style histogram estimator, sklearn-free):

  TE_{X->Y}(L,H) = I( yFwd_H[t] ; x[t-L] | y[t] )

  yFwd_H[t] = sum of Y log-returns over t+1..t+H  (H-day fwd return)
  x[t-L]     = X log-return L days stale (L=0 = contemporaneous)
  y[t]       = Y log-return on day t (1-obs condition, ky=1)

  All three variables quantile-binned into BINS=4 bins on the aligned
  sample. TE = sum p(t,c,s) log2[ p(t|c,s) / p(t|c) ].

Grid: LAGS x HORIZONS per directed pair (6 nodes -> 30 directed pairs).
Every cell is predictive — the target is always a FORWARD return — so
all cells are lead cells of varying staleness. Max-statistic subsets:
FRESH (L<=5, near-term leads), STALE (L>=10, long-lag comovement),
LAG0 (L==0 only, freshest: x_t -> y_{t+1..}), ALL. The same-day
(contemporaneous) coupling is measured separately as corr(x_t, y_t)
with a Newey-West t — it is NOT a TE cell by construction.

Significance — two surrogate nulls per directed pair, max-statistic
over each cell subset (family-wise within pair x direction):

  shift  circular roll of the SOURCE return series: preserves both
         marginals + autocorrelation exactly, destroys all
         cross-dependence -> p_* ("is there ANY directed info").
  linear FIR(K=63) fit y~x + AR(5) residuals; x' and e' are fresh AR(5)
         sims -> y' = h*x' + e' reproduces the observed LINEAR
         cross-correlation function but contains no nonlinear coupling
         -> p_lin_fresh ("does nonlinearity add anything beyond linear",
         tested on the FRESH cells). A pair significant vs shift but
         not vs linear is a LINEAR lead — the cross-correlation
         baseline should already see it.

Cross-correlation baseline: Pearson corr(x[t-L], yFwd_H[t]) with a
Newey-West t (lag=H for overlapping forward windows) — the
single-series analog of clustered_edge's cluster-robust stat
(daily_collapsed_edge degenerates on one-obs-per-day panels, same as
determinism_screen.py).

Wavelet coherence (manual Morlet CWT + separable boxcar smoothing,
pycwt-free): WTC(s,t) = |S(s^-1-weighted smooth of Wx conj Wy)|^2 /
(S|Wx|^2 S|Wy|^2) on the same aligned returns. Significance: AR(1)
surrogate pairs, per-scale 95th-percentile threshold inside the cone
of influence. Phase of the smoothed cross-spectrum gives the lead:
phi = arg Wx - arg Wy; lead_days = phi * period / (2 pi), positive =
first-named series leads (|lead| <= period/2, wrapped).

Verdicts per unordered pair: `X leads Y` / `Y leads X` /
`coincident` / `none`. "leads" requires the direction's FRESH-cell
max-stat q-value (BH across the 30 directed pairs) < 0.05, with a
`(long-lag)` qualifier when only STALE cells are significant;
`(bidirectional)` when both directions fire; `[nonlin]` when the
linear-surrogate p is also < 0.05. With no lead evidence, a
significant same-day correlation (BH across the 15 pairs) reads as
`coincident`; otherwise `none`.

Usage:
    experiments/gold-thb-usd-causality/.venv/bin/python \
        experiments/trading-strategy-eval/causality_screen.py \
        --data ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
        --out docs/reports/edge-exhaust
"""
from __future__ import annotations

import argparse
import itertools
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.signal import lfilter

HERE = Path(__file__).resolve().parent

BINS = 4
LAGS = (0, 1, 2, 5, 10, 21, 42, 63)
HORIZONS = (1, 5, 21)
FIR_K = 63          # linear-surrogate FIR length (covers max lag)
AR_P = 5            # AR order for surrogate simulation
NS_SHIFT = 99
NS_LIN = 99
NS_WT = 48
PERIODS = np.geomspace(2.0, 256.0, 56)   # wavelet Fourier periods (days)
MORLET_W0 = 6.0
MORLET_T_OVER_S = 4 * np.pi / (MORLET_W0 + np.sqrt(2 + MORLET_W0 ** 2))
ALPHA = 0.05

RAW_FILES = {
    "xau": "xau_usd.csv",
    "thb": "usd_thb_extended.csv",
    "dxy": "dxy.csv",
    "set": "set.csv",
    "mai": "mai.csv",
}
NODES = ["xau", "thb", "dxy", "set", "mai", "goldthb"]


# ------------------------------------------------------------------ data

def load_nodes(data: Path) -> dict[str, pd.Series]:
    """Close series per node; goldthb = xau*thb (constant FX scale is
    irrelevant for returns but keeps levels interpretable)."""
    out = {}
    for name, fn in RAW_FILES.items():
        df = pd.read_csv(data / fn, parse_dates=["date"])
        s = df.set_index("date")["close"].astype(float).sort_index()
        out[name] = s[~s.index.duplicated(keep="last")]
    out["goldthb"] = out["xau"] * out["thb"]
    return out


def log_returns(px: pd.Series) -> pd.Series:
    return np.log(px.astype(float)).diff().dropna()


def align_pair(rx: pd.Series, ry: pd.Series):
    """Inner-join two return series on dates -> (x, y, dates)."""
    d = pd.concat([rx.rename("x"), ry.rename("y")], axis=1,
                  sort=False).dropna()
    return d["x"].to_numpy(float), d["y"].to_numpy(float), d.index


# ------------------------------------------------------- transfer entropy

def qdigit(v: np.ndarray) -> np.ndarray:
    """Quantile-bin a 1-D array into BINS integer codes (0..BINS-1)."""
    edges = np.quantile(v, np.linspace(0, 1, BINS + 1)[1:-1])
    return np.digitize(v, edges).astype(np.int64)


def te_value(cnt: np.ndarray) -> float:
    """Histogram TE from a (target, cond, src) count tensor.

    TE = sum p(t,c,s) log2[ p(t|c,s) / p(t|c) ]
      = sum p(t,c,s) log2[ p(t,c,s) p(c) / (p(t,c) p(c,s)) ]
    """
    n = int(cnt.sum())
    if n < 30:
        return float("nan")
    p = cnt.astype(float) / n
    pt_c = p.sum(axis=2)              # (t, c)
    pc_s = p.sum(axis=0)              # (c, s)
    pc = p.sum(axis=(0, 2))           # (c)
    # cells with cnt>0 have all marginals >0, so ratio is finite there;
    # evaluate the log only on those cells to avoid 0/0 warnings
    term = np.zeros_like(p)
    m = cnt > 0
    ratio = p[m] * pc[np.nonzero(m)[1]] / \
        (pt_c[np.nonzero(m)[0], np.nonzero(m)[1]] *
         pc_s[np.nonzero(m)[1], np.nonzero(m)[2]])
    term[m] = p[m] * np.log2(ratio)
    return float(term.sum())


def te_grid(xb: np.ndarray, ycond: np.ndarray,
            ytgt: dict[int, np.ndarray], n: int):
    """TE over the LAGS x HORIZONS grid for one aligned pair.

    xb     : source (X) return bins, length n
    ycond  : condition (Y_t) bins, length n
    ytgt   : {H: target bins for Y's H-day fwd return, indexed by t,
              defined for t = 0..n-H-1}
    Returns dict (L, H) -> TE.
    """
    out = {}
    for L in LAGS:
        for H in HORIZONS:
            m = n - H - L
            if m < 30:
                out[(L, H)] = float("nan")
                continue
            tgt = ytgt[H][L:n - H]
            cnd = ycond[L:n - H]
            src = xb[0:m]
            cnt = np.bincount(
                tgt * (BINS * BINS) + cnd * BINS + src,
                minlength=BINS ** 3).reshape(BINS, BINS, BINS)
            out[(L, H)] = te_value(cnt)
    return out


def fwd_returns(r: np.ndarray, h: int) -> np.ndarray:
    """h-day forward sum of returns: fwd[t] = sum r[t+1..t+h],
    defined for t = 0..n-1-h (length n-h)."""
    c = np.concatenate([[0.0], np.cumsum(r)])
    return c[h + 1:] - c[1:len(c) - h]


# ------------------------------------------------------- linear baseline

def _nw_t(x: np.ndarray, lag: int):
    """Newey-West t for mean(x) — same math as clustered_edge's core."""
    x = np.asarray(x, dtype=float)
    x = x[np.isfinite(x)]
    n = len(x)
    if n < 8:
        return np.nan, n
    m = float(x.mean())
    u = x - m
    s2 = float(np.dot(u, u)) / n
    for l in range(1, min(lag, n - 1) + 1):
        w = 1.0 - l / (lag + 1.0)
        cov = float(np.dot(u[l:], u[:-l])) / n
        s2 += 2.0 * w * cov
    if s2 <= 0:
        return (0.0 if m == 0 else np.nan), n
    return float(m / np.sqrt(s2 / n)), n


def corr_grid(rx: np.ndarray, ry: np.ndarray, n: int):
    """Pearson corr + NW-t for x[t-L] vs y's H-day fwd return.

    Also returns the same-day (contemporaneous) corr x[t] vs y[t] —
    the TE grid is purely predictive (target always forward), so the
    coincident-coupling evidence lives here.
    """
    m0 = n
    xs0 = rx - rx.mean()
    ys0 = ry - ry.mean()
    if xs0.std() > 0 and ys0.std() > 0:
        xz0 = xs0 / xs0.std()
        yz0 = ys0 / ys0.std()
        c0_r = float(np.mean(xz0 * yz0))
        c0_t, _ = _nw_t(xz0 * yz0, lag=5)
        c0_p = float(math.erfc(abs(c0_t) / math.sqrt(2.0))) \
            if np.isfinite(c0_t) else np.nan
    else:
        c0_r = c0_t = c0_p = np.nan
    out = {"__contemp__": dict(r=c0_r, t=c0_t, p=c0_p)}
    for H in HORIZONS:
        fy = fwd_returns(ry, H)          # indexed by t, len n-H
        for L in LAGS:
            m = n - H - L
            if m < 30:
                out[(L, H)] = dict(r=np.nan, t=np.nan, p=np.nan)
                continue
            xs = rx[0:m]
            ys = fy[L:L + m]
            xs = xs - xs.mean()
            ys = ys - ys.mean()
            sx, sy = xs.std(), ys.std()
            if sx == 0 or sy == 0:
                out[(L, H)] = dict(r=np.nan, t=np.nan, p=np.nan)
                continue
            xz = xs / sx
            yz = ys / sy
            r = float(np.mean(xz * yz))
            t, _ = _nw_t(xz * yz, lag=H)
            p = float(math.erfc(abs(t) / math.sqrt(2.0))) if np.isfinite(t) \
                else np.nan
            out[(L, H)] = dict(r=r, t=t, p=p)
    return out


# ------------------------------------------------------------- surrogates

def ar_fit(r: np.ndarray, p: int = AR_P):
    """OLS AR(p) fit -> (phi, sigma)."""
    r = np.asarray(r, float)
    if len(r) <= p + 10:
        return np.zeros(p), float(r.std() or 1e-8)
    Y = r[p:]
    X = np.column_stack([r[p - i - 1:len(r) - i - 1] for i in range(p)])
    phi, *_ = np.linalg.lstsq(X, Y, rcond=None)
    e = Y - X @ phi
    return phi, float(e.std() or 1e-8)


def ar_sim(phi: np.ndarray, sigma: float, n: int, rng) -> np.ndarray:
    """Gaussian AR(p) simulation via lfilter, 200-step burn-in."""
    burn = 200
    e = rng.normal(0.0, sigma, n + burn)
    a = np.concatenate([[1.0], -np.asarray(phi, float)])
    y = lfilter([1.0], a, e)
    return y[burn:]


def lin_surrogate_pair(x: np.ndarray, y: np.ndarray, rng,
                       K: int = FIR_K):
    """Linear-coupling surrogate for direction X->Y.

    y' = FIR_{y~x}(x') + AR(residuals)', x' = AR sim of x.
    Preserves x's spectrum, y's spectrum (approx) and the observed
    LINEAR cross-correlation function; contains no nonlinear coupling.
    """
    n = len(x)
    K = min(K, n // 4)
    from numpy.lib.stride_tricks import sliding_window_view
    W = sliding_window_view(x, K + 1)          # W[j] = x[j..j+K]
    X = W[:, ::-1]                             # row j -> time t=K+j
    yv = y[K:]
    h, *_ = np.linalg.lstsq(X, yv, rcond=None)
    e = yv - X @ h
    phi_x, sig_x = ar_fit(x)
    phi_e, sig_e = ar_fit(e)
    xs = ar_sim(phi_x, sig_x, n, rng)
    es = ar_sim(phi_e, sig_e, n, rng)
    ys = np.convolve(xs, h)[:n] + es
    return xs, ys


# -------------------------------------------------------- wavelet coherence

def cwt_morlet(x: np.ndarray, scales: np.ndarray,
               omega0: float = MORLET_W0) -> np.ndarray:
    """FFT-based Morlet CWT. Returns W[scale, time] complex.

    psi_hat(s*omega) = pi^-1/4 * exp(-(s*omega - omega0)^2/2), omega>0.
    Per-scale amplitude normalization is irrelevant for coherence
    (it cancels in the ratio) and phase is unaffected.
    """
    n = len(x)
    xw = np.asarray(x, float) - np.mean(x)
    f = np.fft.fft(xw)
    w = 2 * np.pi * np.fft.fftfreq(n)          # rad/sample, [-pi, pi]
    pos = w > 0
    W = np.empty((len(scales), n), dtype=complex)
    norm = np.pi ** -0.25
    for i, s in enumerate(scales):
        psi = np.where(pos, norm * np.exp(-0.5 * (s * w - omega0) ** 2), 0.0)
        W[i] = np.fft.ifft(f * psi)
    return W


def _boxcar_axis(a: np.ndarray, width: int, axis: int) -> np.ndarray:
    """Uniform boxcar smoothing along one axis, edge-padded."""
    from scipy.ndimage import uniform_filter1d
    width = max(1, int(width))
    return uniform_filter1d(a, size=width, axis=axis, mode="nearest")


def wavelet_coherence(rx: np.ndarray, ry: np.ndarray,
                      periods: np.ndarray = PERIODS):
    """Wavelet coherence + phase for one aligned return pair.

    Returns dict with coh[s,t], phase[s,t] (arg Wx - arg Wy; positive
    means x leads y), scales, valid-time mask (cone of influence).
    """
    n = len(rx)
    scales = periods / MORLET_T_OVER_S      # s = T / (T/s factor)
    Wx = cwt_morlet(rx, scales)
    Wy = cwt_morlet(ry, scales)
    Wxy = Wx * np.conj(Wy)
    Pxx = np.abs(Wx) ** 2
    Pyy = np.abs(Wy) ** 2
    # separable smoothing: time window ~ wavelet footprint (scale),
    # scale window fixed ~5 bins
    ns = len(scales)
    wsc = max(3, ns // 12)

    def smooth2(a):
        a = _boxcar_axis(a, wsc, axis=0)
        out = np.empty_like(a)
        for i, s in enumerate(scales):
            out[i] = _boxcar_axis(a[i:i + 1], max(3, int(round(s))), axis=1)[0]
        return out

    Sxy = smooth2(Wxy)
    Sxx = smooth2(Pxx)
    Syy = smooth2(Pyy)
    with np.errstate(divide="ignore", invalid="ignore"):
        coh = np.abs(Sxy) ** 2 / (Sxx * Syy)
    coh = np.clip(np.nan_to_num(coh, nan=0.0), 0.0, 1.0)
    phase = np.angle(Sxy)
    # cone of influence: Morlet e-folding time = sqrt(2) * scale
    t = np.arange(n)
    coi = np.sqrt(2.0) * scales
    valid = (t[None, :] >= coi[:, None]) & (t[None, :] <= n - 1 - coi[:, None])
    return dict(coh=coh, phase=phase, periods=periods, scales=scales,
                valid=valid, n=n)


def ar1_pair(r: np.ndarray, rng) -> np.ndarray:
    """One AR(1) surrogate of a return series (phi from lag-1 autocorr)."""
    r = np.asarray(r, float)
    if len(r) > 2:
        phi = float(np.corrcoef(r[1:], r[:-1])[0, 1])
        phi = min(max(phi, -0.95), 0.95)
    else:
        phi = 0.0
    sig = float(r.std() * np.sqrt(max(1e-8, 1 - phi * phi)))
    return ar_sim(np.array([phi]), sig, len(r), rng)


def wavelet_pair_full(rx, ry, rng, ns=NS_WT):
    obs = wavelet_coherence(rx, ry)
    coh, valid = obs["coh"], obs["valid"]
    nscl, nt = coh.shape
    per_scale = [[] for _ in range(nscl)]
    for _ in range(ns):
        xs = ar1_pair(rx, rng)
        ys = ar1_pair(ry, rng)
        c = wavelet_coherence(xs, ys)["coh"]
        for i in range(nscl):
            per_scale[i].append(c[i][valid[i]])
    thr = np.array([np.percentile(np.concatenate(v), 95)
                    if v else np.nan for v in per_scale])
    sig = coh > thr[:, None]
    sig &= valid
    # metrics
    best_i = int(np.nanargmax(np.where(valid, coh, -1)))
    bi, bt = np.unravel_index(best_i, coh.shape)
    # scale with max fraction of significant time
    frac_t = sig.sum(axis=1) / np.maximum(valid.sum(axis=1), 1)
    top_i = int(np.argmax(frac_t))
    # circular-mean phase over significant times at top scale
    ph = obs["phase"][top_i][sig[top_i]]
    T = float(obs["periods"][top_i])
    if len(ph):
        z = np.exp(1j * ph).mean()
        phase_mean = float(np.angle(z))
        phase_R = float(abs(z))
    else:
        phase_mean, phase_R = np.nan, np.nan
    lead_days = phase_mean * T / (2 * np.pi) if np.isfinite(phase_mean) \
        else np.nan
    return dict(
        max_coh=round(float(coh[bi, bt]), 3),
        max_coh_period_d=round(float(obs["periods"][bi]), 1),
        sig_frac=round(float(sig.sum() / max(valid.sum(), 1)), 4),
        top_scale_period_d=round(T, 1),
        top_scale_sig_frac=round(float(frac_t[top_i]), 3),
        phase_deg=round(float(np.degrees(phase_mean)), 1)
        if np.isfinite(phase_mean) else None,
        phase_R=round(phase_R, 3) if np.isfinite(phase_R) else None,
        lead_days_x_over_y=round(lead_days, 1)
        if np.isfinite(lead_days) else None,
        n=int(len(rx)),
    )


# ----------------------------------------------------------------- stats

def bh_qvalues(pvals):
    """Benjamini-Hochberg q-values for a list of p-values."""
    p = np.asarray(pvals, float)
    n = len(p)
    order = np.argsort(p)
    q = np.empty(n)
    prev = 1.0
    for rank in range(n, 0, -1):
        i = order[rank - 1]
        val = p[i] * n / rank
        prev = min(prev, val)
        q[i] = min(prev, 1.0)
    return q


def cell_subsets():
    """Grid partitions for max-statistics.

    Every TE cell is predictive (target is always a FORWARD return),
    so all cells are "lead" cells of varying staleness:
      FRESH  L in {0,1,2,5}   — near-term leads (most tradeable)
      STALE  L in {10..63}    — long-lag comovement
      LAG0   L == 0 only      — freshest possible: x_t -> y_{t+1..}
      ALL    the full 24-cell grid
    The contemporaneous (same-day) coupling is NOT a TE cell — it is
    measured separately in corr_grid["__contemp__"].
    """
    fresh = [(L, H) for L in LAGS if L <= 5 for H in HORIZONS]
    stale = [(L, H) for L in LAGS if L >= 10 for H in HORIZONS]
    lag0 = [(L, H) for L in LAGS if L == 0 for H in HORIZONS]
    allc = [(L, H) for L in LAGS for H in HORIZONS]
    return fresh, stale, lag0, allc


FRESH_CELLS, STALE_CELLS, LAG0_CELLS, ALL_CELLS = cell_subsets()


def max_over(grid, cells):
    vals = [grid[c] for c in cells if np.isfinite(grid.get(c, np.nan))]
    return max(vals) if vals else np.nan


def best_cell(grid, cells):
    best, bv = None, -np.inf
    for c in cells:
        v = grid.get(c, np.nan)
        if np.isfinite(v) and v > bv:
            best, bv = c, v
    return best, (bv if np.isfinite(bv) else np.nan)


# ------------------------------------------------------------------ main

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--ns-shift", type=int, default=NS_SHIFT)
    ap.add_argument("--ns-lin", type=int, default=NS_LIN)
    ap.add_argument("--ns-wt", type=int, default=NS_WT)
    ap.add_argument("--no-wavelet", action="store_true")
    ap.add_argument("--seed", type=int, default=20261215)
    a = ap.parse_args()

    data, outdir = Path(a.data).expanduser(), Path(a.out)
    outdir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(a.seed)

    closes = load_nodes(data)
    rets = {k: log_returns(v) for k, v in closes.items()}

    result = {
        "generated": pd.Timestamp.now().isoformat(timespec="seconds"),
        "params": dict(bins=BINS, lags=list(LAGS), horizons=list(HORIZONS),
                       fir_k=FIR_K, ar_p=AR_P, ns_shift=a.ns_shift,
                       ns_lin=a.ns_lin, ns_wt=a.ns_wt,
                       periods=[round(float(p), 1) for p in PERIODS],
                       alpha=ALPHA, seed=a.seed),
        "nodes": {},
        "directed": {},
        "pairs": {},
    }
    for name, px in closes.items():
        r = rets[name]
        result["nodes"][name] = dict(
            span=[str(px.index[0].date()), str(px.index[-1].date())],
            n_close=int(len(px)), n_ret=int(len(r)))

    # ---------------- directed TE + corr grids ----------------
    dirs = [(x, y) for x, y in itertools.permutations(NODES, 2)]
    grids = {}
    for x, y in dirs:
        rx, ry, dates = align_pair(rets[x], rets[y])
        n = len(rx)
        key = f"{x}->{y}"
        if n < 200:
            result["directed"][key] = {"error": f"only {n} aligned obs"}
            continue
        xb = qdigit(rx)
        ycond = qdigit(ry)
        ytgt = {H: qdigit(fwd_returns(ry, H)) for H in HORIZONS}
        te_obs = te_grid(xb, ycond, ytgt, n)
        corr_obs = corr_grid(rx, ry, n)
        grids[key] = dict(x=x, y=y, n=n, te=te_obs, corr=corr_obs,
                          dates=(str(dates[0].date()), str(dates[-1].date())))
        print(f"{key}: n={n} grid done", file=sys.stderr)

    # ---------------- surrogates ----------------
    for x, y in dirs:
        key = f"{x}->{y}"
        g = grids.get(key)
        if g is None:
            continue
        rx, ry, _ = align_pair(rets[x], rets[y])
        n = len(rx)
        xb = qdigit(rx)
        ycond = qdigit(ry)
        ytgt = {H: qdigit(fwd_returns(ry, H)) for H in HORIZONS}

        # shift surrogates
        s_max = {k: np.empty(a.ns_shift)
                 for k in ("all", "fresh", "stale", "lag0")}
        for s in range(a.ns_shift):
            sh = int(rng.integers(1, n))
            xbs = np.roll(xb, sh)
            tg = te_grid(xbs, ycond, ytgt, n)
            s_max["all"][s] = max_over(tg, ALL_CELLS)
            s_max["fresh"][s] = max_over(tg, FRESH_CELLS)
            s_max["stale"][s] = max_over(tg, STALE_CELLS)
            s_max["lag0"][s] = max_over(tg, LAG0_CELLS)

        # linear surrogates — null for the FRESH cells (near-term lead)
        l_max_fresh = np.empty(a.ns_lin)
        for s in range(a.ns_lin):
            xs, ys = lin_surrogate_pair(rx, ry, rng)
            xbs = qdigit(xs)
            yconds = qdigit(ys)
            ytgts = {H: qdigit(fwd_returns(ys, H)) for H in HORIZONS}
            tg = te_grid(xbs, yconds, ytgts, n)
            l_max_fresh[s] = max_over(tg, FRESH_CELLS)

        obs = {k: max_over(g["te"], cells)
               for k, cells in (("all", ALL_CELLS), ("fresh", FRESH_CELLS),
                                ("stale", STALE_CELLS), ("lag0", LAG0_CELLS))}
        obs_fresh = obs["fresh"]

        def pval(null, ob):
            return float((1 + np.sum(null >= ob)) / (len(null) + 1))

        stats = {}
        for k in ("all", "fresh", "stale", "lag0"):
            bc, bv = best_cell(g["te"],
                               {"all": ALL_CELLS, "fresh": FRESH_CELLS,
                                "stale": STALE_CELLS,
                                "lag0": LAG0_CELLS}[k])
            stats[f"te_max_{k}"] = obs[k]
            stats[f"best_{k}_cell"] = list(bc) if bc else None
            stats[f"best_{k}_te"] = bv
            stats[f"p_{k}"] = pval(s_max[k], obs[k])
        stats["p_lin_fresh"] = pval(l_max_fresh, obs_fresh)
        # corr summary (exclude the __contemp__ pseudo-cell)
        corr_cells = {k2: v for k2, v in g["corr"].items()
                      if k2 != "__contemp__"}
        c0 = g["corr"]["__contemp__"]
        best_corr = max(corr_cells.items(),
                        key=lambda kv: abs(kv[1]["t"]) if np.isfinite(kv[1]["t"]) else -1)
        n_corr_sig = sum(1 for v in corr_cells.values()
                         if np.isfinite(v["p"]) and v["p"] < ALPHA)
        g.update(dict(
            **stats,
            corr0_r=c0["r"], corr0_t=c0["t"], corr0_p=c0["p"],
            corr_best_cell=list(best_corr[0]),
            corr_best_t=best_corr[1]["t"], corr_best_r=best_corr[1]["r"],
            corr_n_sig=n_corr_sig,
        ))
        result["directed"][key] = {k2: v for k2, v in g.items()
                                   if k2 not in ("te", "corr")}
        result["directed"][key]["te_grid"] = {
            f"{L},{H}": round(g["te"][(L, H)], 4)
            for (L, H) in ALL_CELLS}
        result["directed"][key]["corr_grid"] = {
            f"{L},{H}": dict(r=round(v["r"], 4) if np.isfinite(v["r"]) else None,
                             t=round(v["t"], 2) if np.isfinite(v["t"]) else None,
                             p=v["p"] if np.isfinite(v["p"]) else None)
            for (L, H), v in corr_cells.items()}
        result["directed"][key]["contemp_corr"] = {
            "r": c0["r"], "t": c0["t"], "p": c0["p"]}
        print(f"{key}: surrogates done", file=sys.stderr)

    # ---------------- BH across directed pairs ----------------
    keys = [k for k in result["directed"] if "p_fresh" in result["directed"][k]]
    for stat in ("fresh", "stale", "lag0"):
        qs = bh_qvalues([result["directed"][k][f"p_{stat}"] for k in keys])
        for k, q in zip(keys, qs):
            result["directed"][k][f"q_{stat}"] = float(q)
    # same-day (contemporaneous) corr — one value per unordered pair
    upairs = [f"{x}-{y}" for x, y in itertools.combinations(NODES, 2)
              if f"{x}->{y}" in result["directed"]]
    c0_ps = [result["directed"][f"{k.split('-')[0]}->{k.split('-')[1]}"]
             ["contemp_corr"]["p"] for k in upairs]
    c0_qs = bh_qvalues(c0_ps)
    for k, q in zip(upairs, c0_qs):
        result["pairs"][k] = dict(result["pairs"].get(k, {}),
                                  q_contemp=float(q))

    # ---------------- wavelet coherence per unordered pair -------
    if not a.no_wavelet:
        for x, y in itertools.combinations(NODES, 2):
            rx, ry, dates = align_pair(rets[x], rets[y])
            n = len(rx)
            key = f"{x}-{y}"
            if n < 400:
                result["pairs"][key] = {"error": f"only {n} obs"}
                continue
            w = wavelet_pair_full(rx, ry, rng, ns=a.ns_wt)
            # phase sign flips under swap; report lead of x over y
            result["pairs"][key] = dict(result["pairs"].get(key, {}), **w)
            print(f"{key}: wavelet done", file=sys.stderr)

    # ---------------- verdicts ----------------------------------
    mech = {"goldthb"}
    for x, y in itertools.combinations(NODES, 2):
        key = f"{x}-{y}"
        kxy, kyx = f"{x}->{y}", f"{y}->{x}"
        dxy, dyx = result["directed"].get(kxy, {}), result["directed"].get(kyx, {})
        # near-term (fresh) lead test first, then long-lag (stale)
        lead_xy = dxy.get("q_fresh", 1) < ALPHA
        lead_yx = dyx.get("q_fresh", 1) < ALPHA
        stale_xy = dxy.get("q_stale", 1) < ALPHA
        stale_yx = dyx.get("q_stale", 1) < ALPHA
        q_c0 = result["pairs"].get(key, {}).get("q_contemp", 1)
        te_xy = dxy.get("te_max_fresh", np.nan)
        te_yx = dyx.get("te_max_fresh", np.nan)
        nonlin = ""
        if lead_xy and not lead_yx:
            verdict = f"{x} leads {y}"
            if dxy.get("p_lin_fresh", 1) < ALPHA:
                nonlin = "nonlin"
        elif lead_yx and not lead_xy:
            verdict = f"{y} leads {x}"
            if dyx.get("p_lin_fresh", 1) < ALPHA:
                nonlin = "nonlin"
        elif lead_xy and lead_yx:
            if np.isfinite(te_xy) and np.isfinite(te_yx) and \
                    max(te_xy, te_yx) >= 2 * min(te_xy, te_yx):
                verdict = (f"{x} leads {y} (bidirectional)" if te_xy > te_yx
                           else f"{y} leads {x} (bidirectional)")
            else:
                verdict = "coincident (bidirectional TE)"
        elif stale_xy != stale_yx:
            verdict = (f"{x} leads {y} (long-lag)" if stale_xy
                       else f"{y} leads {x} (long-lag)")
        elif stale_xy and stale_yx:
            verdict = "coincident (long-lag bidirectional)"
        elif q_c0 < ALPHA:
            verdict = "coincident"
        else:
            verdict = "none"
        if nonlin:
            verdict += f" [{nonlin}]"
        result["pairs"][key] = dict(
            result["pairs"].get(key, {}),
            mechanical=bool({x, y} & mech),
            verdict=verdict,
            span_xy=dxy.get("span") or grids.get(kxy, {}).get("dates"),
            span_yx=dyx.get("span") or grids.get(kyx, {}).get("dates"),
            n_xy=dxy.get("n"), n_yx=dyx.get("n"),
            te={
                f"{x}->{y}": dict(
                    te_max_fresh=dxy.get("te_max_fresh"),
                    best_fresh_cell=dxy.get("best_fresh_cell"),
                    p_fresh=dxy.get("p_fresh"), q_fresh=dxy.get("q_fresh"),
                    p_lin_fresh=dxy.get("p_lin_fresh"),
                    te_max_stale=dxy.get("te_max_stale"),
                    best_stale_cell=dxy.get("best_stale_cell"),
                    p_stale=dxy.get("p_stale"), q_stale=dxy.get("q_stale"),
                    te_max_lag0=dxy.get("te_max_lag0"),
                    best_lag0_cell=dxy.get("best_lag0_cell"),
                    p_lag0=dxy.get("p_lag0"), q_lag0=dxy.get("q_lag0"),
                    corr_best_t=dxy.get("corr_best_t"),
                    corr_best_cell=dxy.get("corr_best_cell"),
                    corr_n_sig=dxy.get("corr_n_sig")),
                f"{y}->{x}": dict(
                    te_max_fresh=dyx.get("te_max_fresh"),
                    best_fresh_cell=dyx.get("best_fresh_cell"),
                    p_fresh=dyx.get("p_fresh"), q_fresh=dyx.get("q_fresh"),
                    p_lin_fresh=dyx.get("p_lin_fresh"),
                    te_max_stale=dyx.get("te_max_stale"),
                    best_stale_cell=dyx.get("best_stale_cell"),
                    p_stale=dyx.get("p_stale"), q_stale=dyx.get("q_stale"),
                    te_max_lag0=dyx.get("te_max_lag0"),
                    best_lag0_cell=dyx.get("best_lag0_cell"),
                    p_lag0=dyx.get("p_lag0"), q_lag0=dyx.get("q_lag0"),
                    corr_best_t=dyx.get("corr_best_t"),
                    corr_best_cell=dyx.get("corr_best_cell"),
                    corr_n_sig=dyx.get("corr_n_sig")),
            },
            contemp_corr_r=dxy.get("corr0_r"),
            contemp_corr_t=dxy.get("corr0_t"),
        )

    tag = f"causality-screen-{pd.Timestamp.now():%Y-%m-%d}"
    (outdir / f"{tag}.json").write_text(json.dumps(result, indent=1,
                                                 default=str))
    # flat grid CSV for inspection
    rows = []
    for key, g in grids.items():
        for (L, H), v in g["te"].items():
            c = g["corr"][(L, H)]
            rows.append(dict(pair=key, lag=L, horizon=H, te=v,
                             corr_r=c["r"], corr_t=c["t"], corr_p=c["p"]))
    pd.DataFrame(rows).to_csv(outdir / f"{tag}-grid.csv", index=False)
    print(json.dumps({"wrote": str(outdir / f"{tag}.json"),
                      "grid_csv": str(outdir / f"{tag}-grid.csv")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
