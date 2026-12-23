#!/usr/bin/env python3
"""Determinism/entropy feature screen — card signal-geom-determinism-screen
(MED-2575), program edge-exhaust-signal-geometry.

Nonlinear-dynamics features on rolling windows, tested as predictors of
forward returns and realized vol on three instruments:

  set     — SET index (^SET.BK), <data>/set.csv
  mai     — MAI index,           <data>/mai.csv
  xau_thb — gold-in-THB bar price, xau_usd*usd_thb*0.4729 (paper_trade
            convention, THB per baht-weight bar)

Features (per eval date, window of W observations ending that date):

  pe_w{W}    permutation entropy of the W log returns (ordpy,
             dx=3, normalized 0..1; 1 = maximally random)
  det_w{W}   RQA determinism (pyunicorn RecurrencePlot.rqa_summary,
             euclidean metric, normalize, dim=3, tau=1,
             recurrence_rate=0.1, l_min=v_min=2)
  lam_w{W}   RQA laminarity (same RP)
  rr_w{W}    recurrence rate (diagnostic; ~0.1 by construction)
  lbar_w{W}  mean diagonal line length (same RP)
  vg_h_w{W}  visibility-graph Hurst proxy: natural VisibilityGraph
             (pyunicorn) on the W log prices; power-law exponent gamma
             of the degree distribution fitted by OLS on log-log
             frequencies for k>=2, mapped H=(3-gamma)/2 (Lacasa 2009
             fBm relation). Heuristic — gamma on n<=252 nodes is noisy.
  vg_g_w{W}  raw degree-distribution exponent gamma (unmapped)
  vg_deg_w{W} mean VG degree (cheap determinism proxy)

Targets (all forward-looking, no look-ahead — features use data <= t):

  ret5/ret20/ret63  close-to-close forward returns
  rv21/rv63         realized vol = std of daily log returns over the
                    next 21/63 sessions

Benchmark: mtf_score (live/mtf.py) computed per asset on its own close —
the same multi-timeframe trend vote used by the gold strategy — plus
its 4-bucket regime conditioning (<=-2 / (-2,0] / (0,2] / >2).

Statistics:
  IC      Spearman rank correlation feature_t vs target_t over eval
          dates, with Newey-West t (lag ~ horizon/step to cover the
          overlapping forward windows).
  edge    top- vs bottom-quintile forward-return spread with a
          Newey-West t (lag scaled to horizon/eval-spacing) — the
          single-series analog of clustered_edge's cluster-robust
          event-study stat (daily_collapsed_edge degenerates to zero
          on one-observation-per-day panels).
  regime  IC recomputed inside each lagged-mtf_score bucket.

Usage:
    experiments/gold-thb-usd-causality/.venv/bin/python \
        experiments/trading-strategy-eval/determinism_screen.py \
        --data ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
        --out docs/reports/edge-exhaust
"""
import argparse
import contextlib
import io
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT / "experiments" / "gold-thb-usd-causality" / "live"))

import mtf as mtf_mod  # noqa: E402

BG_OZ = 0.4729  # Thai 96.5% baht-weight bar, oz fine gold (paper_trade.py)

RET_HS = (5, 20, 63)
RV_HS = (21, 63)
MS_BINS = [-np.inf, -2, 0, 2, np.inf]
MS_LABELS = ["<=-2", "(-2,0]", "(0,2]", ">2"]


# ------------------------------------------------------------------ data

def load_asset(data: Path, asset: str) -> pd.Series:
    """Daily close series for one asset."""
    if asset == "xau_thb":
        xau = pd.read_csv(data / "xau_usd.csv", parse_dates=["date"]
                          ).set_index("date")["close"].astype(float)
        thb = pd.read_csv(data / "usd_thb.csv", parse_dates=["date"]
                          ).set_index("date")["close"].astype(float)
        px = (xau * thb * BG_OZ).dropna().sort_index()
        px = px[~px.index.duplicated(keep="last")]
        return px
    df = pd.read_csv(data / f"{asset}.csv", parse_dates=["date"])
    s = df.set_index("date")["close"].astype(float).sort_index()
    return s[~s.index.duplicated(keep="last")]


# ---------------------------------------------------------------- features

def _fit_vg_gamma(deg: np.ndarray):
    """Power-law exponent of the VG degree distribution.

    OLS on log-log frequencies for degrees k>=2 (k=0/1 are boundary
    dominated). Returns (gamma, n_points_used) or (nan, 0).
    """
    deg = np.asarray(deg, dtype=float)
    deg = deg[np.isfinite(deg)]
    if len(deg) < 30:
        return np.nan, 0
    kmax = int(deg.max())
    if kmax < 4:
        return np.nan, 0
    counts = np.bincount(deg.astype(int), minlength=kmax + 1)
    ks = np.arange(2, kmax + 1)
    c = counts[ks].astype(float)
    ok = c > 0
    if ok.sum() < 4:
        return np.nan, 0
    slope = np.polyfit(np.log(ks[ok]), np.log(c[ok]), 1)[0]
    return float(-slope), int(ok.sum())


def window_features(w_ret: np.ndarray, w_px: np.ndarray):
    """All nonlinear features for one window. Returns dict (NaN-safe)."""
    out = {}
    try:
        import ordpy
        out["pe"] = float(ordpy.permutation_entropy(
            w_ret, dx=3, dy=1, taux=1, tauy=1, base="e",
            normalized=True))
    except Exception:
        out["pe"] = np.nan
    try:
        from pyunicorn.timeseries import RecurrencePlot
        rp = RecurrencePlot(w_ret, metric="euclidean", normalize=True,
                            dim=3, tau=1, recurrence_rate=0.1,
                            silence_level=50)
        s = rp.rqa_summary(l_min=2, v_min=2)
        out["det"] = float(s["DET"])
        out["lam"] = float(s["LAM"])
        out["rr"] = float(s["RR"])
        out["lbar"] = float(s["L"])
    except Exception:
        out.update(det=np.nan, lam=np.nan, rr=np.nan, lbar=np.nan)
    try:
        from pyunicorn.timeseries import VisibilityGraph
        vg = VisibilityGraph(w_px)
        deg = np.asarray(vg.degree(), dtype=float)
        gamma, npts = _fit_vg_gamma(deg)
        out["vg_g"] = gamma
        out["vg_h"] = (3.0 - gamma) / 2.0 if np.isfinite(gamma) else np.nan
        out["vg_deg"] = float(np.nanmean(deg))
    except Exception:
        out.update(vg_g=np.nan, vg_h=np.nan, vg_deg=np.nan)
    return out


def build_panel(px: pd.Series, window: int, step: int) -> pd.DataFrame:
    """Feature + target panel sampled every `step` trading days."""
    px = px.astype(float).replace(0, np.nan).dropna().sort_index()
    logp = np.log(px)
    rets = logp.diff()
    n = len(px)
    rows = []
    # eval at price index i needs returns[i-W+1..i] -> i >= W
    for i in range(window, n, step):
        w_ret = rets.iloc[i - window + 1: i + 1].to_numpy(dtype=float)
        w_px = logp.iloc[i - window + 1: i + 1].to_numpy(dtype=float)
        if not (np.isfinite(w_ret).all() and np.isfinite(w_px).all()):
            continue
        feats = window_features(w_ret, w_px)
        row = {"date": px.index[i], "px": float(px.iloc[i])}
        row.update(feats)
        for h in RET_HS:
            j = i + h
            row[f"ret{h}"] = (float(px.iloc[j]) / float(px.iloc[i]) - 1.0
                              if j < n else np.nan)
        for h in RV_HS:
            seg = rets.iloc[i + 1: i + h + 1].to_numpy(dtype=float)
            seg = seg[np.isfinite(seg)]
            row[f"rv{h}"] = float(np.std(seg, ddof=1)) if len(seg) > 5 \
                else np.nan
        rows.append(row)
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["date"] = pd.to_datetime(df["date"])
    return df.set_index("date").sort_index()


# ------------------------------------------------------------------ stats

def _nw_t(x: np.ndarray, lag: int):
    """Newey-West t-stat for mean(x)."""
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


def spearman_ic(x: pd.Series, y: pd.Series, nw_lag: int = 0):
    """Spearman IC + NW t. Returns dict(ic, t, n)."""
    d = pd.concat([x.rename("x"), y.rename("y")], axis=1).dropna()
    n = len(d)
    if n < 20:
        return dict(ic=np.nan, t=np.nan, n=n)
    rx = d["x"].rank().to_numpy()
    ry = d["y"].rank().to_numpy()
    rx = rx - rx.mean()
    ry = ry - ry.mean()
    sx = rx.std()
    sy = ry.std()
    if sx == 0 or sy == 0:
        return dict(ic=np.nan, t=np.nan, n=n)
    u = rx * ry
    t, _ = _nw_t(u / (sx * sy), nw_lag)
    ic = float(np.corrcoef(rx, ry)[0, 1])
    return dict(ic=round(ic, 4), t=(round(t, 2) if np.isfinite(t)
                                    else None), n=int(n))


def edge_stats(feat: pd.Series, target: pd.Series, nw_lag: int):
    """Top/bottom-quintile forward-return spread, NW-t adjusted.

    Single-series analog of clustered_edge: daily_collapsed_edge is
    degenerate here (one obs per day -> signal ret minus its own
    baseline = 0), so we test mean(ret|top) - mean(ret|bot) directly.
    u_t = +(ret_t - mean_ret) on top-quintile days, -(ret_t - mean_ret)
    on bottom-quintile days, 0 otherwise; E[u] = 0.2*spread and the NW
    t on u is scale-free, so it tests the spread. nw_lag covers the
    overlapping forward windows across eval dates.
    """
    d = pd.concat([feat.rename("f"), target.rename("y")], axis=1).dropna()
    if len(d) < 60:
        return {}
    qlo, qhi = d["f"].quantile([0.2, 0.8])
    top = (d["f"] >= qhi).to_numpy()
    bot = (d["f"] <= qlo).to_numpy()
    r = d["y"].to_numpy(dtype=float)
    rbar = float(np.nanmean(r))
    u = np.where(top, r - rbar, np.where(bot, -(r - rbar), 0.0))
    t, n = _nw_t(u, nw_lag)
    mt = float(np.nanmean(r[top])) if top.any() else np.nan
    mb = float(np.nanmean(r[bot])) if bot.any() else np.nan
    return {"spread": round(mt - mb, 6) if np.isfinite(mt - mb) else None,
            "mean_top": round(mt, 6) if np.isfinite(mt) else None,
            "mean_bot": round(mb, 6) if np.isfinite(mb) else None,
            "mean_all": round(rbar, 6),
            "t": round(t, 2) if np.isfinite(t) else None,
            "n_top": int(top.sum()), "n_bot": int(bot.sum()), "n": int(n)}


def regime_ics(feat: pd.Series, targets: dict, score: pd.Series):
    """Spearman IC of feat vs each target inside each mtf_score bucket."""
    regime = pd.cut(pd.to_numeric(score, errors="coerce"),
                    bins=MS_BINS, labels=MS_LABELS)
    out = {}
    for lab in MS_LABELS:
        m = (regime == lab).fillna(False)
        if m.sum() < 30:
            continue
        sub_f = feat[m]
        cell = {"n": int(m.sum())}
        for tname, y in targets.items():
            r = spearman_ic(sub_f, y[m], nw_lag=0)
            cell[tname] = {"ic": r["ic"], "t": r["t"], "n": r["n"]}
        out[lab] = cell
    return out


# -------------------------------------------------------------------- main

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", required=True,
                    help="dir with <asset>.csv (+ xau_usd/usd_thb for "
                         "xau_thb)")
    ap.add_argument("--assets", nargs="+", default=["set", "mai", "xau_thb"])
    ap.add_argument("--windows", nargs="+", type=int, default=[126, 252])
    ap.add_argument("--step", type=int, default=5,
                    help="trading-day spacing between eval dates")
    ap.add_argument("--out", required=True)
    ap.add_argument("--panel-csv", default=None,
                    help="optional path for the pooled feature panel CSV")
    a = ap.parse_args()

    data, outdir = Path(a.data).expanduser(), Path(a.out)
    outdir.mkdir(parents=True, exist_ok=True)

    # pyunicorn prints progress lines per call — silence them
    devnull = io.StringIO()
    result = {"generated": pd.Timestamp.now().isoformat(timespec="seconds"),
              "params": dict(windows=a.windows, step=a.step,
                             ret_hs=RET_HS, rv_hs=RV_HS),
              "assets": {}}
    panels = []

    for asset in a.assets:
        px = load_asset(data, asset)
        if px.empty:
            print(f"{asset}: NO DATA", file=sys.stderr)
            continue
        # mtf_score benchmark on this asset's own close
        mdf = pd.DataFrame({"close": px})
        feats_mtf = mtf_mod.mtf_features(mdf, col="close")
        mtf_score = feats_mtf["mtf_score"].reindex(px.index)

        asset_res = {"span": [str(px.index[0].date()),
                              str(px.index[-1].date())],
                     "n_days": int(len(px)), "windows": {}}
        for W in a.windows:
            with contextlib.redirect_stdout(devnull):
                panel = build_panel(px, W, a.step)
            if panel.empty:
                asset_res["windows"][str(W)] = {"error": "empty panel"}
                continue
            panel["mtf_score"] = mtf_score.reindex(panel.index)
            panel["asset"] = asset
            panel["window"] = W
            panels.append(panel.reset_index())

            feat_cols = [c for c in panel.columns
                         if c not in ("px", "mtf_score", "asset", "window",
                                      "rr")  # rr ~ fixed by construction
                         and not c.startswith(("ret", "rv"))]
            targets = {f"ret{h}": panel[f"ret{h}"] for h in RET_HS}
            targets.update({f"rv{h}": panel[f"rv{h}"] for h in RV_HS})

            # eval-date calendar spacing for NW lags
            spacing = float(panel.index.to_series().diff().dt.days
                            .median())
            wres = {"n_eval": int(len(panel)),
                    "first": str(panel.index[0].date()),
                    "last": str(panel.index[-1].date()),
                    "spacing_days": spacing,
                    "ic": {}, "edge": {}, "regime_ic": {},
                    "feat_vs_mtf": {}}

            for f in feat_cols:
                fv = panel[f]
                # benchmark + collinearity vs mtf_score
                bench = spearman_ic(fv, panel["mtf_score"], nw_lag=0)
                wres["feat_vs_mtf"][f] = bench["ic"]
                wres["ic"][f] = {}
                wres["edge"][f] = {}
                for tname, y in targets.items():
                    h = int(tname[3:])
                    lag_entries = max(1, int(round(h / max(spacing, 1))))
                    wres["ic"][f][tname] = spearman_ic(
                        fv, y, nw_lag=lag_entries)
                    if tname.startswith("ret"):
                        wres["edge"][f][tname] = edge_stats(
                            fv, y, nw_lag=lag_entries)
                wres["regime_ic"][f] = regime_ics(
                    fv, targets, panel["mtf_score"])

            # mtf_score's own IC as the benchmark row
            wres["ic"]["mtf_score"] = {}
            for tname, y in targets.items():
                h = int(tname[3:])
                lag_entries = max(1, int(round(h / max(spacing, 1))))
                wres["ic"]["mtf_score"][tname] = spearman_ic(
                    panel["mtf_score"], y, nw_lag=lag_entries)

            asset_res["windows"][str(W)] = wres
            print(f"{asset} W={W}: {len(panel)} eval rows "
                  f"({panel.index[0].date()} -> {panel.index[-1].date()})",
                  file=sys.stderr)

        result["assets"][asset] = asset_res

    if panels:
        pooled = pd.concat(panels, ignore_index=True)
        pcsv = Path(a.panel_csv) if a.panel_csv else \
            outdir / f"determinism-screen-{pd.Timestamp.now():%Y-%m-%d}-panel.csv.gz"
        pooled.to_csv(pcsv, index=False, compression="gzip"
                      if str(pcsv).endswith(".gz") else "infer")
        result["panel_csv"] = str(pcsv)

    tag = f"determinism-screen-{pd.Timestamp.now():%Y-%m-%d}"
    (outdir / f"{tag}.json").write_text(json.dumps(result, indent=1,
                                                 default=str))
    print(json.dumps({"wrote": str(outdir / f"{tag}.json")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
