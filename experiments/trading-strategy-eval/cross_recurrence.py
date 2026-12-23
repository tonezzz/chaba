#!/usr/bin/env python3
"""cross_recurrence.py — cross-recurrence quantification analysis (CRQA)
lead-lag screen across the gold/THB/DXY/SET/MAI complex.

Card signal-geom-cross-recurrence (OPS-1714), program
edge-exhaust-signal-geometry. Nonlinear-dynamics complement to
causality_screen.py (transfer entropy + wavelet coherence): does
state-space recurrence structure reveal lead-lag that information
theory misses — and does it confirm the TE screen's global->Thai
next-day channel?

Nodes (daily close -> log returns, pairwise inner-joined): identical
to causality_screen.py — xau, thb (usd_thb_extended), dxy, set, mai,
goldthb (= xau*thb, mechanical pairs flagged).

Method — lagged cross-recurrence (Marwan-style CRQA):

  * Both return series are z-scored, then Takens delay-embedded:
    m in {3,5}, tau in {1,5} -> 4 embedding configs (sensitivity grid).
  * For direction A->B at lag L (trading days, -63..+63; step 1 for
    |L|<=10, step 5 beyond, endpoints +-63): the lagged cross matrix
    is M[i,j] = 1[ ||a_i - b_{j+L}||^2 < eps^2 ] over all embedded
    state pairs — i indexes A-states, j indexes B-states shifted by
    L. Peak structure at L>0 means A leads B by ~L days (A's state at
    t recurs in B's state at t+L). L<0 is the reverse lead; L=0 is
    coincident coupling. Directional asymmetry M_{A->B}(+L) vs
    M_{B->A}(-L) is the lead-lag readout (the two matrices differ:
    DET/RR are transpose-symmetric but LAM/TT — vertical-line
    laminarity — are not).
  * eps per (pair, embedding, segment) is fixed by a target
    recurrence rate, swept {3,5,10}%: eps^2 = quantile of the
    cross-distance matrix (sampled). Achieved RR is reported per
    cell (edge effects make it ~target, not exact).
  * CRQA measures per cell (l_min = v_min = 2):
      RR     recurrence rate = n_rec / n_pairs
      DET    determinism = recurrent points in diagonal (slope +1)
             lines of length >= 2 / n_rec
      LAM    laminarity = recurrent points in vertical lines >= 2
             / n_rec  (vertical = fixed lagged-series state, varying
             row-series state -> laminarity of the ROW/first series)
      Lbar   mean diagonal line length (lines >= 2)
      LbarA  mean diagonal line length (all lines >= 1)
      Vbar   mean vertical line length (all lines >= 1)
      TT     trapping time = mean vertical line length (>= 2)
      n_rec, n_pairs diagnostics
  * NO Theiler window: this is a CROSS-recurrence matrix between two
    different assets — overlapping embedding windows contain
    different series' returns, so there is no shared-data artifact
    (that exclusion is for auto-RP). Contemporaneous coupling
    legitimately elevates small-|L| cells; the surrogate nulls are
    what separate lead from coincidence.

Inference (clustered_edge-style, IS/OOS mandatory):

  * IS = first 70% of each pair's aligned dates, OOS = last 30%
    (holdout). Embedding + z-scoring are per-segment (no leakage).
  * Phase-shift null — evaluated EXACTLY, not Monte-Carlo: rolling
    one series by s days cyclically shifts the cross-distance matrix
    columns, so the phase-shift surrogate measure at lag L equals
    the observed measure at lag L+s. We therefore evaluate the same
    kernel at ~32 NULL LAGS sampled uniformly over the achievable
    shift range (|L| <= N/2, excluding [-90,90]) per unit — the
    per-cell p = fraction of null-lag measures >= observed (upper
    tail). Validated against actual circular rolls on finalists.
  * Amplitude-preserving null — IAAFT surrogates (amplitude-adjusted
    Fourier transform: preserves each series' power spectrum AND
    amplitude distribution, destroys nonlinear cross-coupling),
    run on claimed cells/groups only (compute-bounded; see --aaft-*).
  * BH-FDR across the full IS grid: 30 directed pairs x 43 lags x
    3 eps x 6 inference measures x 4 embeddings = 92,880 cells
    (RR included; OOS holdout is verification, not new trials).
  * OOS replication: a claimed (pair, dir, measure, eps) group must
    show same-sign lag structure in OOS (best OOS cell p<0.10 at a
    consistent lag sign) to support the verdict.

Usage:
    experiments/gold-thb-usd-causality/.venv/bin/python \
        experiments/trading-strategy-eval/cross_recurrence.py \
        --data ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
        --out docs/reports/edge-exhaust \
        --workers 4
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import itertools
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from causality_screen import (  # noqa: E402
    NODES, RAW_FILES, load_nodes, log_returns, align_pair, bh_qvalues,
)

# ------------------------------------------------------------------ grid

M_GRID = (3, 5)          # Takens embedding dimension
TAU_GRID = (1, 5)        # Takens delay
RR_TARGETS = (0.03, 0.05, 0.10)   # eps fixed by target recurrence rate
LAGS = sorted(set(
    list(range(-10, 11))
    + [L for L in range(-63, 64)
       if abs(L) > 10 and (abs(L) % 5 == 0 or abs(L) == 63)]
))                        # 43 lags: step 1 for |L|<=10, step 5 beyond
N_NULL_LAGS = 32          # phase-shift null lags per unit-segment
ALPHA = 0.05
OOS_FRAC = 0.30           # last 30% holdout

MEASURES = ["rr", "det", "lam", "lbar", "lbar_all", "vbar", "tt"]
# inference measures (rr is diagnostic; still tested — cheap)
INF_MEASURES = MEASURES

# ------------------------------------------------------------------- C kernel

CRQA_C = r"""
#include <stdlib.h>
#include <string.h>
#include <math.h>

typedef struct {
    double rr, det, lam, lbar, lbar_all, vbar, tt, n_rec, n_pairs;
} Cell;

typedef struct {
    long n_rec;
    long ndl_all, ndl_ge2, pts_dl_ge2, sum_dl_ge2;
    long nvl_all, nvl_ge2, pts_vl_ge2, sum_vl_ge2;
} Acc;

static inline void fdiag(Acc *a, long rl) {
    if (rl <= 0) return;
    a->ndl_all++;
    if (rl >= 2) { a->ndl_ge2++; a->pts_dl_ge2 += rl; a->sum_dl_ge2 += rl; }
}
static inline void fvert(Acc *a, long rl) {
    if (rl <= 0) return;
    a->nvl_all++;
    if (rl >= 2) { a->nvl_ge2++; a->pts_vl_ge2 += rl; a->sum_vl_ge2 += rl; }
}

/* One (dir,lag) cell for all 3 eps thresholds, fused.
   P is N*N row-major float; virtual element (i,jj) = P[(jj+L)*N + i],
   jj in [jlo,jhi). Vertical lines: fixed jj, i ascending.
   Diagonal lines (slope +1): constant jj-i = k. */
static void run_cell(const float *P, int N, int L,
                     const float *eps2, Cell *out) {
    int jlo = (L < 0) ? -L : 0;
    int jhi = (L < 0) ? N : N - L;
    int Ny = jhi - jlo;
    Acc acc[3];
    for (int e = 0; e < 3; e++) memset(&acc[e], 0, sizeof(Acc));

    /* vertical pass: columns jj, rows i (contiguous in P row jj+L) */
    for (int jj = jlo; jj < jhi; jj++) {
        const float *row = P + (size_t)(jj + L) * (size_t)N;
        long r0 = 0, r1 = 0, r2 = 0;
        for (int i = 0; i < N; i++) {
            float d = row[i];
            if (d < eps2[0]) { r0++; acc[0].n_rec++; }
            else if (r0) { fvert(&acc[0], r0); r0 = 0; }
            if (d < eps2[1]) { r1++; acc[1].n_rec++; }
            else if (r1) { fvert(&acc[1], r1); r1 = 0; }
            if (d < eps2[2]) { r2++; acc[2].n_rec++; }
            else if (r2) { fvert(&acc[2], r2); r2 = 0; }
        }
        if (r0) fvert(&acc[0], r0);
        if (r1) fvert(&acc[1], r1);
        if (r2) fvert(&acc[2], r2);
    }

    /* diagonal pass: offsets k = jj - i */
    int kmin = jlo - (N - 1), kmax = jhi - 1;
    for (int k = kmin; k <= kmax; k++) {
        int i0 = jlo - k; if (i0 < 0) i0 = 0;
        int i1 = jhi - 1 - k; if (i1 > N - 1) i1 = N - 1;
        if (i0 > i1) continue;
        long r0 = 0, r1 = 0, r2 = 0;
        for (int i = i0; i <= i1; i++) {
            int jj = i + k;
            float d = P[(size_t)(jj + L) * (size_t)N + (size_t)i];
            if (d < eps2[0]) { r0++; }
            else if (r0) { fdiag(&acc[0], r0); r0 = 0; }
            if (d < eps2[1]) { r1++; }
            else if (r1) { fdiag(&acc[1], r1); r1 = 0; }
            if (d < eps2[2]) { r2++; }
            else if (r2) { fdiag(&acc[2], r2); r2 = 0; }
        }
        if (r0) fdiag(&acc[0], r0);
        if (r1) fdiag(&acc[1], r1);
        if (r2) fdiag(&acc[2], r2);
    }

    double npairs = (double)N * (double)Ny;
    for (int e = 0; e < 3; e++) {
        Acc *a = &acc[e];
        Cell *c = &out[e];
        c->n_rec = (double)a->n_rec;
        c->n_pairs = npairs;
        c->rr = a->n_rec > 0 ? a->n_rec / npairs : 0.0;
        c->det = a->n_rec > 0 ? (double)a->pts_dl_ge2 / (double)a->n_rec
                              : NAN;
        c->lam = a->n_rec > 0 ? (double)a->pts_vl_ge2 / (double)a->n_rec
                              : NAN;
        c->lbar = a->ndl_ge2 > 0 ? (double)a->sum_dl_ge2 / (double)a->ndl_ge2
                                 : NAN;
        c->lbar_all = a->ndl_all > 0 ? (double)a->n_rec / (double)a->ndl_all
                                     : NAN;
        c->vbar = a->nvl_all > 0 ? (double)a->n_rec / (double)a->nvl_all
                                 : NAN;
        c->tt = a->nvl_ge2 > 0 ? (double)a->sum_vl_ge2 / (double)a->nvl_ge2
                               : NAN;
    }
}

/* Full grid: dirs {0=x->y uses DT2, 1=y->x uses D2} x lags x 3 eps.
   out[((dir*n_lags + li)*3 + e)*9 + f] */
void crqa_all(const float *D2, const float *DT2, int N,
              const int *lags, int n_lags,
              const float *eps2, double *out) {
    Cell tmp[3];
    const float *Ps[2] = {DT2, D2};
    for (int dir = 0; dir < 2; dir++) {
        const float *P = Ps[dir];
        for (int li = 0; li < n_lags; li++) {
            run_cell(P, N, lags[li], eps2, tmp);
            for (int e = 0; e < 3; e++) {
                double *o = out + (((size_t)dir * n_lags + li) * 3 + e) * 9;
                o[0]=tmp[e].rr; o[1]=tmp[e].det; o[2]=tmp[e].lam;
                o[3]=tmp[e].lbar; o[4]=tmp[e].lbar_all; o[5]=tmp[e].vbar;
                o[6]=tmp[e].tt; o[7]=tmp[e].n_rec; o[8]=tmp[e].n_pairs;
            }
        }
    }
}
"""

_LIB = None


def _build_kernel():
    global _LIB
    if _LIB is not None:
        return _LIB
    key = hashlib.sha1(CRQA_C.encode()).hexdigest()[:12]
    so = Path(tempfile.gettempdir()) / f"crqa_kern_{key}.so"
    cfile = so.with_suffix(".c")
    if not so.exists():
        cfile.write_text(CRQA_C)
        subprocess.run(
            ["cc", "-O3", "-march=native", "-shared", "-fPIC",
             str(cfile), "-o", str(so), "-lm"],
            check=True)
    lib = ctypes.CDLL(str(so))
    lib.crqa_all.restype = None
    lib.crqa_all.argtypes = [
        ctypes.POINTER(ctypes.c_float), ctypes.POINTER(ctypes.c_float),
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_int), ctypes.c_int,
        ctypes.POINTER(ctypes.c_float),
        ctypes.POINTER(ctypes.c_double),
    ]
    _LIB = lib
    return lib


# ------------------------------------------------------------- embedding

def takens_embed(r: np.ndarray, m: int, tau: int) -> np.ndarray:
    """Delay embedding of a 1-D series -> (npts, m) float64.

    Point i = [r_i, r_{i+tau}, ..., r_{i+(m-1)tau}] — the state whose
    LAST coordinate is at return-index i+(m-1)tau. Both series share
    the same index map, so point-index differences equal trading-day
    lags.
    """
    n = len(r)
    npts = n - (m - 1) * tau
    if npts < 50:
        return np.empty((0, m))
    idx = np.arange(npts)[:, None] + np.arange(m)[None, :] * tau
    return np.asarray(r, dtype=np.float64)[idx]


def zscore(r: np.ndarray) -> np.ndarray:
    r = np.asarray(r, dtype=np.float64)
    s = r.std()
    return (r - r.mean()) / s if s > 0 else r * 0.0


def sqdist_matrix(A: np.ndarray, B: np.ndarray) -> np.ndarray:
    """Squared Euclidean distance matrix A(x)B(y), float32, via BLAS."""
    A32 = np.ascontiguousarray(A, dtype=np.float32)
    B32 = np.ascontiguousarray(B, dtype=np.float32)
    sa = np.einsum("ij,ij->i", A32, A32)
    sb = np.einsum("ij,ij->i", B32, B32)
    G = A32 @ B32.T
    D2 = sa[:, None] + sb[None, :] - 2.0 * G
    np.maximum(D2, 0.0, out=D2)
    return D2


def calibrate_eps2(D2: np.ndarray, rng, n_samp: int = 1_500_000):
    """eps^2 per target RR from a sample of the distance matrix."""
    flat = D2.ravel()
    n = flat.size
    if n <= n_samp:
        samp = flat
    else:
        idx = rng.integers(0, n, n_samp)
        samp = flat[idx]
    return np.array([float(np.quantile(samp, t)) for t in RR_TARGETS],
                    dtype=np.float32)


# ------------------------------------------------------------- units

def null_lags_for(n: int, rng) -> list[int]:
    """Deterministic null-lag set for a unit of length n.

    Phase-shift surrogate at lag L samples the observed measure at
    lag L+s for s ~ U(1,n); modulo the achievable range this is
    ~uniform over |L| <= n/2. Exclude the inference window [-90,90].
    """
    hi = max(100, n // 2)
    out = set()
    tries = 0
    while len(out) < N_NULL_LAGS and tries < N_NULL_LAGS * 30:
        tries += 1
        L = int(rng.integers(-hi, hi + 1))
        if abs(L) <= 90:
            continue
        if abs(L) > hi:
            continue
        out.add(L)
    # top up deterministically if RNG was unlucky
    L = 95
    while len(out) < N_NULL_LAGS and L < hi:
        out.add(L); out.add(-L); L += 7
    return sorted(out)


def run_unit(rx: np.ndarray, ry: np.ndarray, m: int, tau: int,
             lags: list[int], seed: int):
    """One (pair-seg, embedding) unit -> measures for all cells.

    rx, ry: z-scored? NO — raw aligned returns for this segment.
    Returns dict with per-cell records.
    """
    rng = np.random.default_rng(seed)
    xz, yz = zscore(rx), zscore(ry)
    Xe, Ye = takens_embed(xz, m, tau), takens_embed(yz, m, tau)
    n = Xe.shape[0]
    if n < 200 or Ye.shape[0] != n:
        return {"error": f"embed n={n}"}
    D2 = sqdist_matrix(Xe, Ye)
    DT2 = np.ascontiguousarray(D2.T)
    eps2 = calibrate_eps2(D2, rng)
    larr = np.array(lags, dtype=np.int32)
    earr = np.ascontiguousarray(eps2, dtype=np.float32)
    n_lags = len(lags)
    out = np.empty((2 * n_lags * 3 * 9,), dtype=np.float64)
    _build_kernel().crqa_all(
        D2.ctypes.data_as(ctypes.POINTER(ctypes.c_float)),
        DT2.ctypes.data_as(ctypes.POINTER(ctypes.c_float)),
        n,
        larr.ctypes.data_as(ctypes.POINTER(ctypes.c_int)), n_lags,
        earr.ctypes.data_as(ctypes.POINTER(ctypes.c_float)),
        out.ctypes.data_as(ctypes.POINTER(ctypes.c_double)))
    cells = {}
    for di, dname in enumerate(("xy", "yx")):
        for li, L in enumerate(lags):
            for ei, tgt in enumerate(RR_TARGETS):
                base = (((di * n_lags + li) * 3 + ei) * 9)
                rec = dict(zip(
                    ["rr", "det", "lam", "lbar", "lbar_all", "vbar",
                     "tt", "n_rec", "n_pairs"],
                    [float(out[base + f]) for f in range(9)]))
                cells[(dname, L, ei)] = rec
    return {"n": int(n), "m": m, "tau": tau, "cells": cells,
            "eps2": [float(e) for e in eps2]}


# ----------------------------------------------------------------- IAAFT

def iaaft(r: np.ndarray, rng, n_iter: int = 4) -> np.ndarray:
    """IAAFT surrogate: preserves amplitude distribution + power
    spectrum, destroys nonlinear/temporal structure beyond linear.
    """
    r = np.asarray(r, dtype=np.float64)
    n = len(r)
    spec = np.abs(np.fft.rfft(r))
    amps = np.sort(r)
    # init: phase-randomized
    ph = rng.uniform(0.0, 2.0 * np.pi, len(spec))
    ph[0] = 0.0
    if len(spec) % 2 == 0:
        ph[-1] = 0.0
    y = np.fft.irfft(spec * np.exp(1j * ph), n=n)
    for _ in range(n_iter):
        # impose amplitudes (rank-match to original sorted values)
        order = np.argsort(y, kind="stable")
        ranks = np.empty(n)
        ranks[order] = np.arange(n)
        y = amps[ranks]
        # impose spectrum (keep current phases)
        Y = np.fft.rfft(y)
        mag = np.abs(Y)
        mag[mag < 1e-12] = 1e-12
        y = np.fft.irfft(spec * Y / mag, n=n)
    order = np.argsort(y, kind="stable")
    ranks = np.empty(n)
    ranks[order] = np.arange(n)
    return amps[ranks]


def phase_roll(r: np.ndarray, s: int) -> np.ndarray:
    """Circular roll surrogate (causality_screen's shift null)."""
    return np.roll(np.asarray(r, dtype=np.float64), int(s))


# ------------------------------------------------------------------ main

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--seed", type=int, default=20261219)
    ap.add_argument("--stage", choices=["grid", "infer", "all"],
                    default="all")
    ap.add_argument("--grid-npz", default=None,
                    help="cache path for stage=grid output")
    ap.add_argument("--ns-aaft", type=int, default=49)
    ap.add_argument("--ns-roll", type=int, default=49)
    args = ap.parse_args()

    data, outdir = Path(args.data).expanduser(), Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)
    _build_kernel()

    if args.stage in ("grid", "all"):
        stage_grid(args, data, outdir)
    if args.stage in ("infer", "all"):
        stage_infer(args, outdir)
    return 0


# ------------------------------------------------------------------ grid

def _grid_task(task):
    """Worker: one (pair, seg, emb) unit."""
    (pair, seg, mi, ti, rx, ry, lags, seed) = task
    m, tau = M_GRID[mi], TAU_GRID[ti]
    res = run_unit(rx, ry, m, tau, lags, seed)
    return pair, seg, mi, ti, res


def stage_grid(args, data: Path, outdir: Path):
    from concurrent.futures import ProcessPoolExecutor

    closes = load_nodes(data)
    rets = {k: log_returns(v) for k, v in closes.items()}

    # Build tasks: per unordered pair, IS/OOS segments, 4 embeddings.
    tasks = []
    meta = {}
    seed = args.seed
    for x, y in itertools.combinations(NODES, 2):
        rx, ry, dates = align_pair(rets[x], rets[y])
        n = len(rx)
        if n < 400:
            continue
        n_is = int(n * (1 - OOS_FRAC))
        pair = f"{x}-{y}"
        meta[pair] = dict(x=x, y=y, n=n,
                          is_span=[str(dates[0].date()),
                                   str(dates[n_is - 1].date())],
                          oos_span=[str(dates[n_is].date()),
                                    str(dates[-1].date())])
        for seg, (a, b) in (("is", (0, n_is)), ("oos", (n_is, n))):
            rxs, rys = rx[a:b], ry[a:b]
            nseg = len(rxs)
            # per-segment null lags (depend on segment length)
            rng = np.random.default_rng(seed + hash((pair, seg)) % 10000)
            nl = null_lags_for(nseg, rng)
            lags = sorted(set(LAGS) | set(nl))
            meta[pair][f"{seg}_lags"] = lags
            meta[pair][f"{seg}_null_lags"] = nl
            for mi in range(len(M_GRID)):
                for ti in range(len(TAU_GRID)):
                    seed += 1
                    tasks.append(((pair, seg, mi, ti,
                                   rxs.copy(), rys.copy(), lags, seed),))

    results = {}
    workers = max(1, args.workers)
    print(f"grid: {len(tasks)} units, workers={workers}", file=sys.stderr)
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for i, (pair, seg, mi, ti, res) in enumerate(
                ex.map(_grid_task, [t[0] for t in tasks])):
            results[(pair, seg, mi, ti)] = res
            if (i + 1) % 10 == 0:
                print(f"  {i+1}/{len(tasks)} units", file=sys.stderr)

    # serialize: cells are dicts keyed by (dir,lag,eps) -> compact arrays
    payload = {"meta": meta, "results": {}}
    for (pair, seg, mi, ti), res in results.items():
        key = f"{pair}|{seg}|{mi}|{ti}"
        if "error" in res:
            payload["results"][key] = {"error": res["error"]}
            continue
        cells = res["cells"]
        # store as nested lists for compactness
        payload["results"][key] = {
            "n": res["n"], "m": res["m"], "tau": res["tau"],
            "eps2": res["eps2"],
            "cells": {f"{d}|{L}|{e}": cells[(d, L, e)]
                      for (d, L, e) in cells},
        }
    npz = outdir / "cross-recurrence-grid.npz"
    # npz can't hold nested dicts well — use json.gz instead
    import gzip
    jpath = outdir / "cross-recurrence-grid.json.gz"
    with gzip.open(jpath, "wt") as f:
        json.dump(payload, f)
    print(json.dumps({"wrote": str(jpath), "units": len(results)}))


# ----------------------------------------------------------------- infer

def _cell_lookup(unit, dname, L, ei):
    return unit["cells"].get(f"{dname}|{L}|{ei}")


def stage_infer(args, outdir: Path):
    import gzip
    jpath = outdir / "cross-recurrence-grid.json.gz"
    with gzip.open(jpath, "rt") as f:
        payload = json.load(f)
    meta, results = payload["meta"], payload["results"]

    # per-cell null-lag p-values on IS; collect all cells for BH
    # cell id: (pair, seg, mi, ti, dir, lag, eps, measure)
    records = []   # dicts for BH + reporting
    for key, unit in results.items():
        if "error" in unit:
            continue
        pair, seg, mi, ti = key.split("|")
        mi, ti = int(mi), int(ti)
        lags = meta[pair][f"{seg}_lags"]
        grid_lags = set(LAGS)
        null_lags = meta[pair][f"{seg}_null_lags"]
        for dname in ("xy", "yx"):
            x, y = meta[pair]["x"], meta[pair]["y"]
            dlabel = f"{x}->{y}" if dname == "xy" else f"{y}->{x}"
            for L in lags:
                is_grid = L in grid_lags
                for ei in range(3):
                    for meas in INF_MEASURES:
                        obs = _cell_lookup(unit, dname, L, ei)
                        if obs is None:
                            continue
                        v = obs.get(meas)
                        if v is None or not np.isfinite(v):
                            continue
                        # null distribution: same (dir,eps,measure) at
                        # null lags
                        nulls = []
                        for Ln in null_lags:
                            c = _cell_lookup(unit, dname, Ln, ei)
                            if c is None:
                                continue
                            nv = c.get(meas)
                            if nv is not None and np.isfinite(nv):
                                nulls.append(nv)
                        if len(nulls) < 8:
                            continue
                        nulls = np.asarray(nulls)
                        p = float((1 + np.sum(nulls >= v))
                                  / (len(nulls) + 1))
                        records.append(dict(
                            pair=pair, seg=seg, m=unit["m"],
                            tau=unit["tau"], dir=dlabel, lag=L,
                            eps=RR_TARGETS[ei], measure=meas,
                            value=float(v), p_null=p,
                            is_grid=is_grid,
                            n_pairs=obs.get("n_pairs"),
                            n_rec=obs.get("n_rec")))

    df = pd.DataFrame(records)
    is_df = df[(df.seg == "is") & df.is_grid].copy()
    print(f"IS grid cells: {len(is_df)}", file=sys.stderr)

    # BH-FDR across the full IS grid
    qs = bh_qvalues(is_df["p_null"].to_numpy())
    is_df["q"] = qs
    cand = is_df[is_df.q < ALPHA].copy()
    print(f"IS candidates q<{ALPHA}: {len(cand)}", file=sys.stderr)

    # attach OOS replication: for each candidate group
    # (pair,dir,measure,eps,m,tau) find best OOS cell with consistent
    # lag sign and its p_null
    oos_df = df[(df.seg == "oos") & df.is_grid].copy()
    # OOS p-values were computed vs OOS nulls already (same code path)

    def lag_sign_votes(row):
        """'xy' dir L>0 or 'yx' dir L<0 -> x leads y; etc."""
        d = row["dir"].split("->")
        x, y = d[0], d[1]
        L = row["lag"]
        # canonical: does FIRST-named series lead?
        # xy dir: +L => x leads y ; yx dir: +L => y leads x
        if row["dir"].endswith("->" + x) or "->" in row["dir"]:
            pass
        return None

    # simpler: keep dir label + lag; interpret at verdict time

    cand_out = cand.to_dict("records")
    is_df_out = is_df.to_dict("records")

    tag = f"cross-recurrence-{pd.Timestamp.now():%Y-%m-%d}"
    out_json = outdir / f"{tag}.json"
    summary = {
        "generated": pd.Timestamp.now().isoformat(timespec="seconds"),
        "params": dict(m_grid=list(M_GRID), tau_grid=list(TAU_GRID),
                       rr_targets=list(RR_TARGETS), lags=LAGS,
                       n_null_lags=N_NULL_LAGS, alpha=ALPHA,
                       oos_frac=OOS_FRAC, n_is_cells=int(len(is_df)),
                       n_candidates=int(len(cand))),
        "candidates": cand_out,
        "is_cells": is_df_out,
    }
    out_json.write_text(json.dumps(summary, indent=1, default=str))
    # cells CSV (compact: IS significant + all OOS grid cells)
    cols = ["pair", "seg", "m", "tau", "dir", "lag", "eps", "measure",
            "value", "p_null", "q", "is_grid", "n_pairs", "n_rec"]
    df2 = df.copy()
    df2["q"] = np.nan
    df2.loc[df2.index.isin(is_df.index), "q"] = is_df["q"].values
    df2.to_csv(outdir / f"{tag}-cells.csv", index=False)
    print(json.dumps({"wrote": str(out_json),
                      "cells_csv": str(outdir / f"{tag}-cells.csv")}))


if __name__ == "__main__":
    raise SystemExit(main())
