#!/usr/bin/env python3
"""Rolling Hurst exponent (R/S + DFA) regime detector.

Card hurst-regime-detector (OPS-2476). Computes a per-date Hurst
exponent over log returns with two estimators:

  R/S : rescaled-range analysis. For each lag n the window is split
        into contiguous n-length chunks; R/S(n) = mean over chunks of
        (peak-to-trough range of the demeaned cumsum) / (chunk std).
        H = slope of log R/S vs log n.
  DFA : detrended fluctuation analysis. The return series is integrated
        into a profile; for each window size n the profile is split
        into n-length segments, each detrended linearly; F(n) is the
        pooled RMS residual. H = slope of log F vs log n.

Regime labels (card spec): H < 0.45 mean_reverting, 0.45-0.55 random,
H > 0.55 trending. Both estimators are reported per date. The headline
`regime` column is DFA-based: on iid noise at window<=252 the R/S
estimator is upward-biased (~+0.08-0.12, see report) while DFA is
calibrated (~0.49), so DFA carries the label; `regime_rs` and
`regime` (mean-of-methods H) are kept for cross-checks.

Data convention matches the gold lab: CSVs with `date,close` (or
OHLC — `close` is used). Log returns are simple close-to-close.

Usage:
    uv run --no-project --with pandas --with numpy \
        python experiments/trading-strategy-eval/hurst.py \
        --data experiments/gold-thb-usd-causality/data \
        --assets xau_usd usd_thb set set50 set100 mai \
        --window 126 --out experiments/trading-strategy-eval/data/hurst
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

H_LO = 0.45
H_HI = 0.55


def _lag_grid(window: int) -> list[int]:
    """Estimation lags for a rolling window: ~7 geometric sizes from
    window/16 up to window/2 (need >=2 chunks/segments per estimate)."""
    hi = max(8, window // 2)
    lo = max(4, window // 16)
    raw = np.geomspace(lo, hi, num=7)
    lags = sorted({int(round(v)) for v in raw})
    return [n for n in lags if 4 <= n <= hi]


def hurst_rs(x: np.ndarray, lags: list[int] | None = None) -> float:
    """R/S Hurst exponent of a 1-D return series. NaN if degenerate."""
    x = np.asarray(x, dtype=float)
    x = x[np.isfinite(x)]
    n_tot = len(x)
    if n_tot < 32:
        return np.nan
    if lags is None:
        lags = _lag_grid(n_tot)
    lags = [n for n in lags if n <= n_tot // 2]
    if len(lags) < 3:
        return np.nan
    rs_vals, log_n = [], []
    for n in lags:
        m = n_tot // n
        if m < 2:
            continue
        chunks = x[: m * n].reshape(m, n)
        z = np.cumsum(chunks - chunks.mean(axis=1, keepdims=True), axis=1)
        r = z.max(axis=1) - z.min(axis=1)
        s = chunks.std(axis=1, ddof=1)
        ok = s > 0
        if ok.sum() < 2:
            continue
        rs_vals.append(float(np.mean(r[ok] / s[ok])))
        log_n.append(np.log(n))
    if len(rs_vals) < 3 or min(rs_vals) <= 0:
        return np.nan
    slope = np.polyfit(log_n, np.log(rs_vals), 1)[0]
    return float(slope)


def hurst_dfa(x: np.ndarray, sizes: list[int] | None = None) -> float:
    """DFA Hurst exponent of a 1-D return series. NaN if degenerate."""
    x = np.asarray(x, dtype=float)
    x = x[np.isfinite(x)]
    n_tot = len(x)
    if n_tot < 32:
        return np.nan
    if sizes is None:
        sizes = _lag_grid(n_tot)
    sizes = [n for n in sizes if n <= n_tot // 2]
    if len(sizes) < 3:
        return np.nan
    profile = np.cumsum(x - x.mean())
    f_vals, log_n = [], []
    t = np.arange(n_tot)
    for n in sizes:
        m = n_tot // n
        if m < 2:
            continue
        seg = profile[: m * n].reshape(m, n)
        tt = t[:n]
        # least-squares linear detrend per segment, vectorized:
        # slope = cov(t, y) / var(t); intercept via means
        tm = tt.mean()
        denom = ((tt - tm) ** 2).sum()
        slopes = ((seg - seg.mean(axis=1, keepdims=True))
                  * (tt - tm)).sum(axis=1) / denom
        fitted = (seg.mean(axis=1, keepdims=True)
                  + slopes[:, None] * (tt - tm))
        resid = seg - fitted
        f_vals.append(float(np.sqrt(np.mean(resid ** 2))))
        log_n.append(np.log(n))
    if len(f_vals) < 3 or min(f_vals) <= 0:
        return np.nan
    slope = np.polyfit(log_n, np.log(f_vals), 1)[0]
    return float(slope)


def regime(h: float, lo: float = H_LO, hi: float = H_HI) -> str:
    if not np.isfinite(h):
        return "unknown"
    if h < lo:
        return "mean_reverting"
    if h > hi:
        return "trending"
    return "random"


def rolling_hurst(prices: pd.Series, window: int = 126,
                  methods=("rs", "dfa")) -> pd.DataFrame:
    """Per-date rolling Hurst on log returns of a price series.

    prices: pd.Series indexed by date (or any sorted order) of closes.
    Returns DataFrame indexed like prices with columns h_rs, h_dfa,
    h (mean of available methods), regime_rs, regime_dfa, regime.
    First `window` rows are NaN/unknown (min history respected).
    """
    px = prices.astype(float).replace(0, np.nan).dropna()
    logp = np.log(px)
    rets = logp.diff().to_numpy()
    dates = px.index
    lags = _lag_grid(window)
    n = len(px)
    out = {k: np.full(n, np.nan) for k in
           ("h_rs", "h_dfa", "h", "regime_rs", "regime_dfa", "regime")}
    for i in range(window, n):
        w = rets[i - window + 1: i + 1]  # window log returns ending at i
        vals = []
        if "rs" in methods:
            h_rs = hurst_rs(w, lags)
            out["h_rs"][i] = h_rs
            vals.append(h_rs)
        if "dfa" in methods:
            h_dfa = hurst_dfa(w, lags)
            out["h_dfa"][i] = h_dfa
            vals.append(h_dfa)
        good = [v for v in vals if np.isfinite(v)]
        if good:
            out["h"][i] = float(np.mean(good))
    df = pd.DataFrame(out, index=dates)
    for m in methods:
        df[f"regime_{m}"] = [regime(v) for v in df[f"h_{m}"]]
    # headline regime: DFA where available (calibrated), else R/S, else mean
    primary = df["h_dfa"].where(df["h_dfa"].notna(), df["h_rs"])
    primary = primary.where(primary.notna(), df["h"])
    df["regime"] = [regime(v) for v in primary]
    return df


def load_close(data_dir: Path, asset: str) -> pd.Series:
    """Load date,close from <data_dir>/<asset>.csv (OHLC tolerated)."""
    df = pd.read_csv(data_dir / f"{asset}.csv", parse_dates=["date"])
    return df.set_index("date")["close"].astype(float).sort_index()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", required=True, help="data dir with <asset>.csv")
    ap.add_argument("--assets", nargs="+", required=True)
    ap.add_argument("--window", type=int, default=126,
                    help="rolling window in trading days (default 126)")
    ap.add_argument("--out", required=True, help="output dir for CSVs")
    ap.add_argument("--methods", nargs="+", default=["rs", "dfa"],
                    choices=["rs", "dfa"])
    a = ap.parse_args()

    data, outdir = Path(a.data), Path(a.out)
    outdir.mkdir(parents=True, exist_ok=True)
    summary = {"window": a.window, "assets": {}}
    for asset in a.assets:
        px = load_close(data, asset)
        h = rolling_hurst(px, window=a.window, methods=tuple(a.methods))
        h.insert(0, "asset", asset)
        h.insert(0, "date", h.index.strftime("%Y-%m-%d"))
        h.to_csv(outdir / f"hurst_{asset}_w{a.window}.csv", index=False)
        valid = h.dropna(subset=["h"])
        summary["assets"][asset] = {
            "n_rows": int(len(h)),
            "n_valid": int(len(valid)),
            "first_valid": str(valid.index[0].date()) if len(valid) else None,
            "last": str(h.index[-1].date()),
            "h_mean": float(valid["h"].mean()) if len(valid) else None,
            "h_std": float(valid["h"].std()) if len(valid) else None,
            "regime_counts": valid["regime"].value_counts().to_dict(),
        }
        print(f"{asset}: {len(valid)} valid H rows "
              f"({summary['assets'][asset]['first_valid']} -> "
              f"{summary['assets'][asset]['last']}), "
              f"H mean={summary['assets'][asset]['h_mean']:.3f}")
    (outdir / f"hurst_summary_w{a.window}.json").write_text(
        json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
