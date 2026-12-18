#!/usr/bin/env python3
"""regime_overlay_features.py — feature panel for card
signal-geom-regime-overlay (OPS-1716), program edge-exhaust-signal-geometry.

Builds the DAILY conditioning-feature panel the regime-overlay
integration pass consumes. Every feature is causal (known at close t)
and recomputed exactly per its source screen:

  specE      spectral band-energy composite — causal Butterworth
             band-pass of log-price (spectral_screen.py
             decompose_bands_causal), bands 2-4d..32-64d, energy
             e_b = rolling-mean(b_b^2, L_b); per-band z-score vs
             trailing 252d (min 126), averaged across the 5 detail
             bands. Vol leg only — direction leg died in the screen.
  det252     RQA determinism, W=252 step-5d eval grid, ffilled to
             daily (determinism_screen.py; panel CSV committed at
             docs/reports/edge-exhaust/determinism-screen-2026-12-15-
             panel.csv.gz — the screen's own artifact, not a re-run).
  vg_h252    visibility-graph Hurst proxy, same panel/window.
  vg_deg252  mean VG degree, same panel/window.
  ord_pid    ordinal-grammar pattern id, alphabet a=3, n=3, letters
             from trailing-252d z-score Gaussian buckets
             (ordinal_grammar.py letters_for/pattern_ids). The per-book
             eval fits pattern -> rv20 on its own IS slice (the
             mapping is book-specific, so only the raw pid is stored).
  mtf_score  live/mtf.py multi-timeframe trend vote, recomputed on
             the full daily close (the benchmark to beat).

Assets: set, mai, xau_thb (xau_usd*usd_thb*0.4729 — paper_trade
convention), xauthb (xau_usd*usd_thb — spectral screen convention;
identical returns to xau_thb up to the constant), dxy.

TE-channel features are NOT in this panel — they are lag-1 source
returns that must be aligned onto each book's own calendar; the eval
script builds them per book (causality_screen.py convention: source
ret at t-1 -> target ret at t on the joined calendar).

Usage:
    <lab-venv>/bin/python experiments/trading-strategy-eval/\
        regime_overlay_features.py \
        --data ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
        --panel docs/reports/edge-exhaust/determinism-screen-2026-12-15-panel.csv.gz \
        --out docs/reports/edge-exhaust/regime-overlay-features-2026-12-19.csv.gz
"""
import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT / "experiments" / "gold-thb-usd-causality" / "live"))
sys.path.insert(0, str(HERE))

import spectral_screen as ss          # noqa: E402
import ordinal_grammar as og          # noqa: E402
import mtf as mtf_mod                 # noqa: E402

BG_OZ = 0.4729
Z_WIN, Z_MIN = 252, 126


def load_close(data: Path, asset: str) -> pd.Series:
    """Daily close for one feature asset (det_screen load_asset)."""
    if asset == "xau_thb":
        xau = pd.read_csv(data / "xau_usd.csv", parse_dates=["date"]
                          ).set_index("date")["close"].astype(float)
        thb = pd.read_csv(data / "usd_thb.csv", parse_dates=["date"]
                          ).set_index("date")["close"].astype(float)
        px = (xau * thb * BG_OZ).dropna().sort_index()
        return px[~px.index.duplicated(keep="last")]
    if asset == "xauthb":
        xau = pd.read_csv(data / "xau_usd.csv", parse_dates=["date"]
                          ).set_index("date")["close"].astype(float)
        thb = pd.read_csv(data / "usd_thb.csv", parse_dates=["date"]
                          ).set_index("date")["close"].astype(float)
        j = pd.concat([xau.rename("x"), thb.rename("t")], axis=1,
                      join="inner", sort=False).dropna()
        px = (j["x"] * j["t"]).sort_index()
        return px[~px.index.duplicated(keep="last")]
    df = pd.read_csv(data / f"{asset}.csv", parse_dates=["date"])
    s = df.set_index("date")["close"].astype(float).sort_index()
    return s[~s.index.duplicated(keep="last")]


# ------------------------------------------------------------- spectral --

def spec_energy(px: pd.Series) -> pd.Series:
    """Composite band-energy vol score: mean over the 5 causal detail
    bands of per-band z-scores (energy vs trailing-252d mean/std)."""
    bands, _comps = ss.decompose_bands_causal(px)
    zs = []
    for bname in ("2-4d", "4-8d", "8-16d", "16-32d", "32-64d"):
        bser = bands[bname]
        L = ss.CENTER_D[ss.BAND_NAMES.index(bname)]
        e = (bser ** 2).rolling(L, min_periods=max(1, L // 2)).mean()
        mu = e.rolling(Z_WIN, min_periods=Z_MIN).mean()
        sd = e.rolling(Z_WIN, min_periods=Z_MIN).std()
        zs.append((e - mu) / sd.replace(0, np.nan))
    zdf = pd.concat(zs, axis=1)
    comp = zdf.mean(axis=1, skipna=True)
    comp.name = "specE"
    return comp


# --------------------------------------------------------- det panel ----

def det_panel_features(panel_csv: Path, asset: str) -> pd.DataFrame:
    """W=252 det/vg_h/vg_deg + mtf_score rows for one asset, ffilled
    later onto the asset's own daily index by the caller."""
    df = pd.read_csv(panel_csv, parse_dates=["date"])
    sub = df[(df["asset"] == asset) & (df["window"] == 252)] \
        .set_index("date").sort_index()
    return sub[["det", "vg_h", "vg_deg"]]


# ------------------------------------------------------------ ordinal ---

def ord_pids(px: pd.Series, a: int = 3, n: int = 3) -> pd.Series:
    """Ordinal-grammar pattern id per day (ordinal_grammar.py)."""
    logc = np.log(px.astype(float).values)
    r = pd.Series(np.diff(logc), index=px.index[1:])
    let = og.letters_for(r, a)
    pid = og.pattern_ids(let, n, a)
    out = pd.Series(pid, index=r.index)
    out.name = "ord_pid"
    return out


# ---------------------------------------------------------------- mtf ----

def mtf_daily(px: pd.Series) -> pd.Series:
    mdf = pd.DataFrame({"close": px.astype(float)})
    feats = mtf_mod.mtf_features(mdf, col="close")
    s = feats["mtf_score"].reindex(px.index)
    s.name = "mtf_score"
    return s


# ---------------------------------------------------------------- main ---

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", required=True)
    ap.add_argument("--panel", required=True,
                    help="determinism-screen panel CSV(.gz)")
    ap.add_argument("--assets", nargs="+",
                    default=["set", "mai", "xau_thb", "xauthb", "dxy"])
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    data, out = Path(a.data).expanduser(), Path(a.out)

    frames = []
    for asset in a.assets:
        px = load_close(data, asset)
        if px.empty:
            print(f"{asset}: NO DATA", file=sys.stderr)
            continue
        f = pd.DataFrame(index=px.index)
        f["close"] = px
        print(f"{asset}: {len(px)} bars {px.index[0].date()} -> "
              f"{px.index[-1].date()}", file=sys.stderr)

        f["specE"] = spec_energy(px).reindex(px.index)

        # det/vg panel exists for set/mai/xau_thb only; xauthb shares
        # xau_thb's returns (constant factor), dxy has no panel rows.
        key = "xau_thb" if asset == "xauthb" else asset
        det = det_panel_features(Path(a.panel), key)
        for c in ("det", "vg_h", "vg_deg"):
            f[f"{c}_252"] = det[c].reindex(px.index).ffill() \
                if c in det.columns else np.nan

        f["ord_pid"] = ord_pids(px).reindex(px.index)
        f["mtf_score"] = mtf_daily(px)
        f["asset"] = asset
        frames.append(f.reset_index().rename(columns={"index": "date"}))

    pooled = pd.concat(frames, ignore_index=True)
    pooled.to_csv(out, index=False, compression="gzip")
    print(f"wrote {out} rows={len(pooled)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
