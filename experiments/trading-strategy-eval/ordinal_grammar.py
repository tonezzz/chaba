#!/usr/bin/env python3
"""Ordinal-grammar screen — card signal-geom-ordinal-grammar (OPS-2578),
program edge-exhaust-signal-geometry. Sibling of determinism_screen.py
(MED-2575): nonparametric 'market vocabulary' instead of entropy features.

Daily log-return letters via trailing-252d z-score quantile buckets
(equal-probability Gaussian buckets, alphabet a in {3,4,5}); n-grams
(n in {3,4,5}) over the letter sequence = day-level market states.

For each sufficiently-frequent pattern (count >= 30): does ending a
day in that pattern predict forward returns / forward realized vol vs
the unconditional mean?

Inference: per-pattern OLS  y ~ 1 + I(pattern_end_t)  with Newey-West
HAC (lag=h) on daily data — beta is the pattern's excess vs the
unconditional mean. This is the single-series analog of clustered_edge:
daily_collapsed_edge degenerates to zero on one-observation-per-day
panels (same note as determinism_screen.py); the NW lag covers the
overlapping forward windows, which is the cluster-robustness that
matters here.

Multiple testing: pattern count is large (thousands of cells), so
BH-FDR is applied two ways — within each (asset, a, n, target)
discretization family, and pooled across all (a, n) families per
(asset, target). Holdout: sign(beta) must agree on a first-70% /
last-30% day-order split (each half must itself clear MIN_COUNT).

Also dumps the learned grammar: for every (asset, a, n) the top
patterns by frequency with their empirical next-letter distribution
(P(next letter | pattern)) — the Markov-transition half of the card.

Usage:
    experiments/gold-thb-usd-causality/.venv/bin/python \
        experiments/trading-strategy-eval/ordinal_grammar.py \
        --data ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
        --out docs/reports/edge-exhaust
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

DATA_ASSETS = ["set", "mai", "dxy", "xau_thb"]
MIN_COUNT = 30
Z_WIN = 252
RV_H = 20
ALPHAS = [3, 4, 5]
NS = [3, 4, 5]
GRAMMAR_TOP = 10          # patterns kept per (asset, a, n)
GRAMMAR_SUCC = 3          # successor letters kept per pattern
# (target_name, horizon_days or None for rv, nw_lag)
TARGETS = [("ret1", 1, 1), ("ret5", 5, 5), ("ret20", 20, 20),
           ("rv20", None, RV_H)]


def load_asset(data: Path, asset: str) -> pd.Series:
    if asset == "xau_thb":
        xau = pd.read_csv(data / "xau_usd.csv", parse_dates=["date"]
                          ).set_index("date")["close"].astype(float)
        thb = pd.read_csv(data / "usd_thb.csv", parse_dates=["date"]
                          ).set_index("date")["close"].astype(float)
        px = (xau * thb * 0.4729).dropna().sort_index()
    else:
        df = pd.read_csv(data / f"{asset}.csv", parse_dates=["date"])
        px = df.set_index("date")["close"].astype(float).sort_index()
    return px[~px.index.duplicated()]


def letters_for(r: pd.Series, a: int) -> np.ndarray:
    """Per-day letter 0..a-1 from trailing z-score of daily log return."""
    mu = r.rolling(Z_WIN, min_periods=Z_WIN).mean().shift(1)
    sd = r.rolling(Z_WIN, min_periods=Z_WIN).std().shift(1)
    z = (r - mu) / sd.replace(0, np.nan)
    # equal-probability Gaussian buckets
    from scipy.stats import norm
    qs = norm.ppf(np.linspace(0, 1, a + 1)[1:-1])
    let = np.digitize(z.values, qs)
    let[np.isnan(z.values)] = -1
    return let.astype(int)


def pattern_ids(let: np.ndarray, n: int, a: int) -> np.ndarray:
    """Base-a encoding of last n letters ending at each t; -1 if any missing."""
    T = len(let)
    pid = np.full(T, -1, dtype=np.int64)
    valid = let >= 0
    csum = np.concatenate([[0], np.cumsum(~valid)])
    for t in range(n - 1, T):
        if csum[t + 1] - csum[t + 1 - n] == 0:
            v = 0
            for k in range(n):
                v = v * a + let[t - k]
            pid[t] = v
    return pid


def ols_hac(y: np.ndarray, m: np.ndarray, lag: int):
    """y ~ 1 + m, Newey-West HAC. Returns (beta, t, p, count) or None."""
    ok = np.isfinite(y) & np.isfinite(m)
    y, m = y[ok], m[ok]
    n = len(y)
    if n < 40 or m.sum() < MIN_COUNT or (n - m.sum()) < MIN_COUNT:
        return None
    X = np.column_stack([np.ones(n), m])
    XtX_inv = np.linalg.pinv(X.T @ X)
    beta = XtX_inv @ X.T @ y
    e = y - X @ beta
    # scores s_t = x_t * e_t  (n x 2)
    S = X * e[:, None]
    lag = min(lag, n - 1)
    Omega = S.T @ S
    for l in range(1, lag + 1):
        w = 1.0 - l / (lag + 1.0)
        G = S[l:].T @ S[:-l]
        Omega += w * (G + G.T)
    V = XtX_inv @ Omega @ XtX_inv
    se = np.sqrt(max(V[1, 1], 1e-18))
    t = beta[1] / se
    # normal approx p (fine for screening; tails approximated)
    from scipy.stats import norm as _n
    p = 2 * _n.sf(abs(t))
    return float(beta[1]), float(t), float(p), int(m.sum())


def bh_adjust(pvals):
    """BH-adjusted q-values (monotone), plus reject mask at FDR=0.05."""
    p = np.asarray(pvals, float)
    m = len(p)
    order = np.argsort(p)
    ranked = p[order]
    q_ranked = ranked * m / np.arange(1, m + 1)
    q_ranked = np.minimum.accumulate(q_ranked[::-1])[::-1]
    q = np.empty(m)
    q[order] = np.minimum(q_ranked, 1.0)
    return q, q <= 0.05


def decode(pid: int, n: int, a: int):
    digs = []
    for _ in range(n):
        digs.append(pid % a)
        pid //= a
    return list(reversed(digs))


def grammar_dump(let: np.ndarray, n: int, a: int) -> list:
    """Top-n patterns by frequency + empirical P(next letter | pattern).

    The 'learned Markov grammar': for each frequent n-gram, the
    distribution over the letter that follows it.
    """
    T = len(let)
    pid = pattern_ids(let, n, a)
    nxt = np.full(T, -1, dtype=np.int64)
    nxt[:-1] = let[1:]
    ok = (pid >= 0) & (nxt >= 0)
    if ok.sum() < 200:
        return []
    vals, counts = np.unique(pid[ok], return_counts=True)
    order = np.argsort(-counts)[:GRAMMAR_TOP]
    out = []
    for idx in order:
        p = int(vals[idx])
        mask = ok & (pid == p)
        succ = nxt[mask]
        sc, sn = np.unique(succ, return_counts=True)
        top = np.argsort(-sn)[:GRAMMAR_SUCC]
        out.append(dict(
            pattern="".join(map(str, decode(p, n, a))),
            count=int(counts[idx]),
            successors=[dict(letter=int(sc[i]),
                             p=round(float(sn[i] / mask.sum()), 4))
                        for i in top]))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    data, out = Path(args.data), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    results = []
    grammar = {}
    for asset in DATA_ASSETS:
        px = load_asset(data, asset)
        if len(px) < 600:
            print(f"{asset}: only {len(px)} rows — skip"); continue
        logc = np.log(px.values)
        r = pd.Series(np.diff(logc), index=px.index[1:])
        T = len(r)  # = len(px)-1; r[i] is return into close index i+1
        # fwd h-day log return at r-position i: lc[i+1+h] - lc[i+1]
        fwd = {}
        for name, h, _lag in TARGETS:
            if h is None:
                continue
            v = np.full(T, np.nan)
            v[:T - h] = logc[1 + h:T + 1] - logc[1:T + 1 - h]
            fwd[name] = v
        # realized vol: std of the next RV_H daily log returns
        rv_fwd = np.full(T, np.nan)
        rvals = r.values
        for i in range(T - RV_H):
            rv_fwd[i] = np.std(rvals[i + 1:i + 1 + RV_H])
        fwd["rv20"] = rv_fwd

        for a in ALPHAS:
            let = letters_for(r, a)
            for n in NS:
                pid = pattern_ids(let, n, a)
                valid_days = int((pid >= 0).sum())
                if valid_days < 200:
                    continue
                grammar[f"{asset}|a{a}|n{n}"] = grammar_dump(let, n, a)
                # candidate patterns by count (same for every target)
                vals, counts = np.unique(pid[pid >= 0], return_counts=True)
                cands = vals[counts >= MIN_COUNT]
                if len(cands) == 0:
                    continue
                daypos = np.where(pid >= 0)[0]
                cut = daypos[int(len(daypos) * 0.7)]
                dayidx = np.arange(T)
                for name, _h, lag in TARGETS:
                    y = fwd[name]
                    rows = []
                    for p in cands:
                        m = (pid == p).astype(float)
                        res = ols_hac(y, m, lag)
                        if res is None:
                            continue
                        beta, t, pval, cnt = res
                        # IS/OOS sign consistency (70/30 on day order)
                        m_is = ((pid == p) & (dayidx <= cut)).astype(float)
                        m_oos = ((pid == p) & (dayidx > cut)).astype(float)
                        b_is = ols_hac(y, m_is, lag)
                        b_oos = ols_hac(y, m_oos, lag)
                        consist = bool(b_is and b_oos and
                                       np.sign(b_is[0]) == np.sign(b_oos[0])
                                       and abs(b_is[0]) > 0)
                        rows.append(dict(asset=asset, a=a, n=n,
                                         pattern="".join(
                                             map(str, decode(int(p), n, a))),
                                         target=name, beta=beta, t=t,
                                         p=pval, count=int(cnt),
                                         is_beta=b_is[0] if b_is else None,
                                         oos_beta=b_oos[0] if b_oos else None,
                                         consistent=consist))
                    if not rows:
                        continue
                    df = pd.DataFrame(rows)
                    q, rej = bh_adjust(df["p"].values)
                    df["q"] = q
                    df["fdr_pass"] = rej
                    for _, rr in df.iterrows():
                        results.append(rr.to_dict())
        print(f"{asset}: done", flush=True)

    R = pd.DataFrame(results)
    # pooled BH across all (a, n) families per (asset, target) — the
    # stricter read of "pattern count is large"
    R["fdr_pass_pooled"] = False
    for (asset, tgt), idx in R.groupby(["asset", "target"]).groups.items():
        sub = R.loc[idx]
        _q, rej = bh_adjust(sub["p"].values)
        R.loc[idx, "fdr_pass_pooled"] = rej
    R.to_csv(out / "ordinal-grammar-grid.csv", index=False)
    R.to_json(out / "ordinal-grammar-2026-12-15.json", orient="records",
              indent=1)
    (out / "ordinal-grammar-grammar.json").write_text(
        json.dumps(grammar, indent=1))
    # summary
    summ = {}
    for (asset, tgt), g in R.groupby(["asset", "target"]):
        summ[f"{asset}|{tgt}"] = dict(
            cells=len(g),
            fdr_family=int(g.fdr_pass.sum()),
            fdr_family_consistent=int((g.fdr_pass & g.consistent).sum()),
            fdr_pooled=int(g.fdr_pass_pooled.sum()),
            fdr_pooled_consistent=int(
                (g.fdr_pass_pooled & g.consistent).sum()),
            best_t=float(g.t.abs().max()) if len(g) else 0.0)
    (out / "ordinal-grammar-summary.json").write_text(
        json.dumps(summ, indent=1))
    print(json.dumps(summ, indent=1))


if __name__ == "__main__":
    main()
