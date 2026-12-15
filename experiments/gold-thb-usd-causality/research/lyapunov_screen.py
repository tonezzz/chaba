#!/usr/bin/env python3
"""signal-geom-lyapunov — predictability-ceiling screen (OPS-2580, card signal-geom-lyapunov).

Largest-Lyapunov (Rosenstein) + Grassberger-Procaccia correlation dimension
on delay-embedded daily log returns of SET / MAI / XAU-THB.

Rolling 500d windows (step 63d); tau per window via mutual-information first
minimum (cap 5); m in {3,5,8}; null = 19 phase-randomized surrogates per window.
A null result (lambda ~ surr, CD ~ surr) kills the deterministic-prediction
direction cheaply.

Usage:
  python3 lyapunov_screen.py --data <lab-data-dir> \
      --out ../../docs/reports/edge-exhaust
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.spatial.distance import cdist

M_VALS = (3, 5, 8)
WIN, STEP, NSURR, TAU_MAX = 500, 63, 19, 8


def mi_tau(x, tau_max=TAU_MAX):
    """First minimum of histogram mutual information over lags 1..tau_max."""
    bins = np.linspace(x.min(), x.max(), 25)
    xi = np.clip(np.digitize(x, bins) - 1, 0, 23)
    mis = []
    for tau in range(1, tau_max + 1):
        a, b = xi[:-tau], xi[tau:]
        joint = np.bincount(a * 24 + b, minlength=24 * 24).reshape(24, 24) / len(a)
        pa, pb = joint.sum(1), joint.sum(0)
        nz = joint > 0
        mi = float((joint[nz] * np.log(joint[nz] / (pa[:, None] * pb[None, :])[nz])).sum())
        mis.append(mi)
    for i in range(1, len(mis) - 1):
        if mis[i] <= mis[i - 1] and mis[i] <= mis[i + 1]:
            return i + 1
    return int(np.argmin(mis)) + 1


def embed(x, m, tau):
    """Delay embedding: rows are [x_i, x_{i+tau}, ..., x_{i+(m-1)tau}]."""
    return np.lib.stride_tricks.sliding_window_view(x, (m - 1) * tau + 1)[:, ::tau]


def lyap_and_dim(X, theiler):
    """Rosenstein lambda + GP correlation dimension from embedding X (N,m)."""
    n = len(X)
    D = cdist(X, X)
    idx = np.arange(n)
    near = np.abs(idx[:, None] - idx[None, :]) <= theiler
    Dm = np.where(near, np.inf, D)
    j = np.argmin(Dm, axis=1)
    d0 = Dm[np.arange(n), j]
    ok = np.isfinite(d0) & (d0 > 0)
    ii, jj = np.where(ok)[0], j[ok]
    d0v = d0[ok]
    # divergence tracking
    ks, ysum, ycnt = [], [], []
    for k in range(1, 26):
        v = (ii + k < n) & (jj + k < n)
        if v.sum() < max(20, n // 10):
            break
        dk = np.linalg.norm(X[ii[v] + k] - X[jj[v] + k], axis=1)
        good = dk > 0
        if good.sum() < 10:
            break
        ks.append(k)
        ysum.append(np.log(dk[good] / d0v[v][good]).sum())
        ycnt.append(good.sum())
    lam = np.nan
    if len(ks) >= 5:
        y = np.array(ysum) / np.array(ycnt)
        lam = float(np.polyfit(ks, y, 1)[0])
    # GP correlation dimension on non-near pairs
    iu = np.triu_indices(n, 1)
    keep = ~near[iu]
    d = D[iu][keep]
    d = d[d > 0]
    cd = np.nan
    if len(d) > 200:
        # r grid where C(r) in [0.005, 0.6] of pairs
        ds = np.sort(d)
        lo = ds[int(0.005 * len(ds))]
        hi = ds[min(int(0.6 * len(ds)), len(ds) - 1)]
        if hi > lo:
            rr = np.logspace(np.log10(lo), np.log10(hi), 30)
            cc = np.searchsorted(ds, rr) / len(ds)
            sel = (cc >= 0.005) & (cc <= 0.5) & (cc > 0)
            if sel.sum() >= 5:
                cd = float(np.polyfit(np.log(rr[sel]), np.log(cc[sel]), 1)[0])
    return lam, cd


def phase_surr(x, rng):
    """Phase-randomized surrogate: same spectrum, randomized phases."""
    n = len(x)
    X = np.fft.rfft(x - x.mean())
    ph = rng.uniform(0, 2 * np.pi, len(X))
    ph[0] = 0.0
    if n % 2 == 0:
        ph[-1] = rng.choice([0.0, np.pi])
    return np.fft.irfft(np.abs(X) * np.exp(1j * ph), n=n)


def load_series(data):
    out = {}
    for name, f, col in [("set", "set.csv", "close"), ("mai", "mai.csv", "close")]:
        df = pd.read_csv(Path(data) / f, parse_dates=["date"])
        out[name] = df.set_index("date")[col].astype(float)
    xau = pd.read_csv(Path(data) / "xau_usd.csv", parse_dates=["date"]).set_index("date")["close"]
    thb = pd.read_csv(Path(data) / "usd_thb.csv", parse_dates=["date"]).set_index("date")["close"]
    out["xau_thb"] = (xau * thb).dropna().sort_index()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(Path.home() / "CascadeProjects/chaba/experiments/gold-thb-usd-causality/data"))
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[3] / "docs/reports/edge-exhaust"))
    ap.add_argument("--seed", type=int, default=2580)
    args = ap.parse_args()
    rng = np.random.default_rng(args.seed)
    series = load_series(args.data)
    rows = []
    for name, px in series.items():
        r = np.log(px).diff().dropna().to_numpy()
        nwin = (len(r) - WIN) // STEP + 1
        for w in range(nwin):
            seg = r[w * STEP: w * STEP + WIN]
            seg = (seg - seg.mean()) / seg.std()
            tau = min(mi_tau(seg), 5)
            sur = [phase_surr(seg, rng) for _ in range(NSURR)]
            for m in M_VALS:
                theiler = m * tau
                X = embed(seg, m, tau)
                lam, cd = lyap_and_dim(X, theiler)
                sl, sc = [], []
                for s in sur:
                    s = (s - s.mean()) / s.std()
                    l2, c2 = lyap_and_dim(embed(s, m, tau), theiler)
                    sl.append(l2); sc.append(c2)
                sl, sc = np.array(sl), np.array(sc)
                ok = np.isfinite(sl)
                p_lam = float((1 + (sl[ok] >= lam).sum()) / (1 + ok.sum())) if np.isfinite(lam) else np.nan
                p_cd = float((1 + (sc[np.isfinite(sc)] <= cd).sum()) / (1 + np.isfinite(sc).sum())) if np.isfinite(cd) else np.nan
                rows.append(dict(asset=name, win=w, start=str(px.index[w * STEP + 1].date()),
                                 tau=tau, m=m, lam=lam, cd=cd,
                                 surr_lam_med=float(np.nanmedian(sl)), surr_lam_p95=float(np.nanpercentile(sl, 95)),
                                 surr_cd_med=float(np.nanmedian(sc)), p_lam=p_lam, p_cd=p_cd))
        print(f"{name}: {nwin} windows done", flush=True)
    df = pd.DataFrame(rows)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    dest = out / "lyapunov-2026-12-15.json"
    df.to_json(dest, orient="records", indent=1)
    summ = (df.groupby(["asset", "m"])
              .agg(lam_med=("lam", "median"), surr_med=("surr_lam_med", "median"),
                   surr_p95=("surr_lam_p95", "median"), frac_sig=("p_lam", lambda s: float((s < 0.05).mean())),
                   cd_med=("cd", "median"), cd_surr_med=("surr_cd_med", "median"),
                   frac_cd_sig=("p_cd", lambda s: float((s < 0.05).mean())))
              .reset_index())
    print(summ.to_string(index=False))
    summ.to_json(out / "lyapunov-2026-12-15-summary.json", orient="records", indent=1)
    print("wrote", dest)


if __name__ == "__main__":
    main()
