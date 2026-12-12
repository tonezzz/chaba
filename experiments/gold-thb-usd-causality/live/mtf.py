#!/usr/bin/env python3
"""MTF trend overlay — multi-timeframe trend state for the daily gold strategy.

Resamples the daily traded instrument (default xau_thb_bg) to weekly
(W-FRI), monthly (ME), quarterly (QE) and yearly (YE) bars; computes a
canonical trend state per timeframe; combines into a weighted vote
score. Practitioner pattern: HTF trend filter / confluence vote
(card mtf-trend-overlay-gold-strategy, OPS-2214; lesson
Education:Multi-Timeframe Trend Analysis (MTFA)).

Per-TF state = mean of two canonical signals, each in {-1, 0, +1}:
  ma_state  — close vs SMA(sma) with a +/-band dead-zone (0 inside)
  mom_state — momentum over `look` bars ending `lag` bars back, same band
Yearly is a regime flag (only ~11 bars) — it votes but is too coarse to
gate on alone.

CORRECTNESS: a resampled bar is only known AFTER its period closes, so
every HTF value is ffilled onto the daily index then shifted one
trading day — Monday's decision sees last week's completed W-FRI bar,
never the still-forming one. (The naive resample+merge leak inflated a
published Sharpe ~6x; see lesson.)

Columns added to the daily df:
  mtf_w, mtf_m, mtf_q, mtf_y — per-TF state in [-1, 1] (NaN = warmup)
  mtf_score  — weighted vote, sum(w_i * state_i) over voting TFs,
               weights {w:1, m:1.5, q:2, y:3} -> [-7.5, +7.5]
  mtf_voters — how many TFs have a live state that day
"""
import numpy as np
import pandas as pd

# rule, sma_len, mom_look (bars), mom_lag (bars back from latest),
# dead-band, vote weight
TF = {
    "w": dict(rule="W-FRI", sma=40, look=13, lag=0, band=0.02, weight=1.0),
    "m": dict(rule="ME",    sma=10, look=13, lag=1, band=0.02, weight=1.5),
    "q": dict(rule="QE",    sma=6,  look=4,  lag=0, band=0.03, weight=2.0),
    "y": dict(rule="YE",    sma=3,  look=3,  lag=0, band=0.05, weight=3.0),
}


def _state(x, band):
    """Map returns-like series to {-1, 0, +1} with a dead-zone; NaN stays NaN."""
    x = np.asarray(x, dtype=float)
    out = np.full(len(x), np.nan)
    out[x > band] = 1.0
    out[x < -band] = -1.0
    out[(x >= -band) & (x <= band)] = 0.0
    return pd.Series(out, index=x.index if hasattr(x, "index") else None)


def _tf_state(px, spec):
    r = px.resample(spec["rule"]).last().dropna()
    sma = r.rolling(spec["sma"]).mean()
    ma_state = _state((r / sma - 1).to_numpy(), spec["band"])
    ma_state.index = r.index
    mom = r.shift(spec["lag"]) / r.shift(spec["lag"] + spec["look"]) - 1
    mom_state = _state(mom.to_numpy(), spec["band"])
    mom_state.index = r.index
    both = pd.concat([ma_state, mom_state], axis=1)
    cnt = both.notna().sum(axis=1)
    state = both.sum(axis=1, min_count=1).div(cnt.where(cnt > 0))
    # usable only after the period's bar closes: ffill to daily, +1 day
    return state.reindex(px.index, method="ffill").shift(1)


def mtf_features(df, col="xau_thb_bg"):
    """Return daily-indexed DataFrame with mtf_* columns for df[col]."""
    px = df[col].astype(float)
    out = pd.DataFrame(index=df.index)
    weights = {}
    for tf, spec in TF.items():
        out[f"mtf_{tf}"] = _tf_state(px, spec)
        weights[tf] = spec["weight"]
    w = pd.Series({f"mtf_{k}": v for k, v in weights.items()})
    out["mtf_score"] = out.mul(w).sum(axis=1, min_count=1)
    out["mtf_voters"] = out[[f"mtf_{t}" for t in TF]].notna().sum(axis=1)
    return out
