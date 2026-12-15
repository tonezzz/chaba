#!/usr/bin/env python3
"""trail_overlay.py — live shadow tracker for regime-gated trailing-stop
overlays (BEN-2588).

The advisor ledger scores per-day directional suggestions; a position
state machine doesn't fit that shape. This module recomputes the
overlay position series from the production hazard CSVs on each run
and shadows the cumulative equity — live accumulation of what
jh_trail_sweep / jh_trade_eval measured historically, starting now.

Variants (pre-registered — theories.json gold-jump-hazard-trail-overlay):
  trail3_hot   K=3% trail armed when score_ensx_h5>=0.9 AND
               score_ext_h5>=0.9; stopped -> re-enter when price
               reclaims the stop-time peak          [sweep USD +0.175]
  trail3_cool  same arm; stopped -> re-enter ONLY when the regime
               cools (gate off)                      [sweep: positive
               in BOTH sample halves — most era-stable]

Position convention identical to jh_trade_eval: pos[t-1] earns ret[t]
(no lookahead). px is the cumprod return index — stop distances are
stored as ratios/percent-below, price-source independent.

Outputs (under ~/gold-eval/forecast/):
  trail_shadow.jsonl — one row per leg/variant/hazard-date, rewritten
                       whole each run (small file, dedupe by key)
  trail_state.json   — latest snapshot per leg/variant for pulse/TG

Run standalone: .venv/bin/python live/trail_overlay.py
Imported by advisor_emit.py (daily 08:10 chain).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
LAB = HERE.parent
DATA = LAB / "data"
OUT_DIR = Path.home() / "gold-eval" / "forecast"
SHADOW_JSONL = OUT_DIR / "trail_shadow.jsonl"
STATE_JSON = OUT_DIR / "trail_state.json"

HOT = 0.9
PERSIST_MIN = 5        # evt&ext_perst gate: streak_evt must persist
LEGS = {  # leg -> (hazard csv, return col)
    "usd": ("jump_hazard_abs2.csv", "xau_ret"),
    "thb": ("jump_hazard_thb_abs2.csv", "xaut_ret"),
}
VARIANTS = {  # name -> (K, reentry, gate_kind)
    # gate_kind: "ensx" = ensx&ext@.9 (production, == ext alone since
    # ensx=max(evt,ext) >= ext pointwise — jh_gate_eval finding);
    # "perst" = evt&ext@.9 AND streak_evt>=5 — best sweep gate:
    # USD +0.277 (both halves +), THB +0.077 (rescues ext-only -0.120)
    "trail3_hot": (0.03, "peak", "ensx"),
    "trail3_cool": (0.03, "cool", "ensx"),
    "trail3_perst": (0.03, "cool", "perst"),
}

_CACHE = {}


def load_leg(leg):
    """hazard CSV -> DataFrame with parsed date index (cached)."""
    if leg in _CACHE:
        return _CACHE[leg]
    fname, ret_col = LEGS[leg]
    p = DATA / fname
    if not p.exists():
        _CACHE[leg] = None
        return None
    df = pd.read_csv(p, parse_dates=["date"]).set_index("date")
    df = df.sort_index()
    _CACHE[leg] = (df, ret_col)
    return _CACHE[leg]


def _gate(df):
    return ((df["score_ensx_h5"] >= HOT) & (df["score_ext_h5"] >= HOT))


def _gate_perst(df):
    """evt&ext@.9 AND streak_evt>=5 — jh_gate_eval best gate:
    genuine evt∩ext conjunction (not ensx's redundant max),
    anti-flicker via persistence. USD +0.277 / THB +0.077 Δbh."""
    return ((df["score_evt_h5"] >= HOT) & (df["score_ext_h5"] >= HOT)
            & (df["streak_evt_h5"].fillna(0) >= PERSIST_MIN))


def bear_comp(df, ret_col):
    """Cold-grind bear-regime score (jh_bear_score.py): PIT 5y rank of
    drawdown-from-252d-high, -ret_126d, and 60d fraction below SMA200,
    averaged. corr(bear,ensx) = -0.37/-0.51 — orthogonal to jump
    risk: saw the 2026 grind ~3 months early while jump scores
    stayed cold. Regime LABEL, not an exit trigger (off-rules mostly
    lose to bh; bear_sma@.9 USD +0.096 marginal)."""
    px = np.exp(df[ret_col].fillna(0.0).cumsum())
    dd = px / px.rolling(252).max() - 1.0
    b_dd = (-dd).rolling(1260, min_periods=250).rank(pct=True)
    b_tr = (-(px.pct_change(126))).rolling(
        1260, min_periods=250).rank(pct=True)
    sma = px.rolling(200).mean()
    b_sma = (px < sma).astype(float).rolling(60).mean().rolling(
        1260, min_periods=250).rank(pct=True)
    return pd.concat([b_dd, b_tr, b_sma], axis=1).mean(axis=1)


def trail_frame(df, ret_col, K, reentry, gate=None, gate_kind="ensx"):
    """Position series + diagnostics, indexed like df.

    Returns DataFrame[pos, state, peak_ratio] where peak_ratio is
    running_peak/current_px (armed) — stop sits at peak_ratio*(1-K)
    of current price; state in {long, armed, stopped}.
    gate: optional boolean Series override (default production
    ensx&ext@0.9) — used by research/jh_gate_eval.py to A/B gates
    without touching production. gate_kind selects the built-in
    gate when gate is None: "ensx" (production) or "perst"."""
    n = len(df)
    if gate is None:
        gate = _gate(df) if gate_kind == "ensx" else _gate_perst(df)
    px = (1.0 + df[ret_col]).cumprod().astype(float)
    pos = np.ones(n)
    state = np.array(["long"] * n, dtype=object)
    peak_ratio = np.full(n, np.nan)
    st = "long"
    peak = stop_peak = np.nan
    pxv = px.values
    gv = gate.values
    for i in range(n):
        if not gv[i]:
            st, peak, stop_peak = "long", np.nan, np.nan
            pos[i] = 1.0
            state[i] = "long"
            continue
        p = pxv[i]
        if st == "long":
            st, peak = "armed", p
        elif st == "armed":
            if not np.isnan(peak) and p > peak:
                peak = p
            if p <= peak * (1 - K):
                st, stop_peak = "stopped", peak
                pos[i] = 0.0
        else:  # stopped
            if reentry == "peak":
                re = p > stop_peak
            else:  # cool — only the gate-off branch re-arms
                re = False
            if re:
                st, peak = "armed", p
        pos[i] = 0.0 if st == "stopped" else 1.0
        state[i] = st
        if st == "armed" and not np.isnan(peak):
            peak_ratio[i] = peak / p
    return pd.DataFrame({"pos": pos, "state": state,
                         "peak_ratio": peak_ratio}, index=df.index)


def leg_shadow(leg):
    """Per-variant shadow rows for one leg (full history)."""
    loaded = load_leg(leg)
    if loaded is None:
        return {}
    df, ret_col = loaded
    ret = df[ret_col]
    bear_last = _f(bear_comp(df, ret_col).iat[-1])
    rows = {}
    for name, (K, reentry, gk) in VARIANTS.items():
        fr = trail_frame(df, ret_col, K, reentry, gate_kind=gk)
        gser = _gate(df) if gk == "ensx" else _gate_perst(df)
        p = fr["pos"].fillna(1.0).clip(0, 1)
        strat = (p.shift(1).fillna(1.0) * ret).dropna()
        bh = ret.loc[strat.index]
        cum_strat = float(strat.sum())
        cum_bh = float(bh.sum())
        last = fr.iloc[-1]
        stop_below = None
        if last["state"] == "armed" and np.isfinite(last["peak_ratio"]):
            stop_px_ratio = last["peak_ratio"] * (1 - K)
            if stop_px_ratio < 1:
                stop_below = round((1 - stop_px_ratio) * 100, 2)
        rows[name] = {
            "leg": leg, "variant": name,
            "date": str(df.index[-1].date()),
            "n_rows": int(len(df)),
            "pos": int(last["pos"]),
            "state": str(last["state"]),
            "hot": bool(gser.iat[-1]),
            "ensx": _f(df["score_ensx_h5"].iat[-1]),
            "ext": _f(df["score_ext_h5"].iat[-1]),
            "peak_ratio": (round(float(last["peak_ratio"]), 4)
                           if np.isfinite(last["peak_ratio"]) else None),
            "stop_below_pct": stop_below,
            "bear": bear_last,
            "cum_strat_logret": round(cum_strat, 4),
            "cum_bh_logret": round(cum_bh, 4),
            "delta_vs_bh": round(cum_strat - cum_bh, 4),
            "exposure": round(float(p.mean()), 3),
            "n_stop_days": int((fr["state"] == "stopped").sum()),
        }
    return rows


def _f(x):
    try:
        v = float(x)
        return v if v == v else None
    except Exception:
        return None


def update() -> dict:
    """Recompute shadows, rewrite trail_shadow.jsonl + trail_state.json.
    Returns {leg: {variant: row}} for the latest hazard dates."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    # merge with existing rows (other dates persist)
    existing = {}
    if SHADOW_JSONL.exists():
        try:
            for line in SHADOW_JSONL.read_text().splitlines():
                if line.strip():
                    r = json.loads(line)
                    existing[(r["leg"], r["variant"], r["date"])] = r
        except Exception:
            existing = {}
    latest = {}
    for leg in LEGS:
        for name, row in leg_shadow(leg).items():
            existing[(leg, name, row["date"])] = row
            latest.setdefault(leg, {})[name] = row
    rows = [existing[k] for k in sorted(existing)]
    SHADOW_JSONL.write_text(
        "".join(json.dumps(r) + "\n" for r in rows))
    STATE_JSON.write_text(json.dumps(
        {leg: {v: {k: r[k] for k in
                   ("date", "pos", "state", "hot", "ensx", "ext",
                    "peak_ratio", "stop_below_pct", "bear",
                    "delta_vs_bh", "exposure")}
               for v, r in vs.items()}
         for leg, vs in latest.items()}, indent=1))
    return latest


def emit_lines() -> list[str]:
    """advisor_emit hook — refresh shadows, return summary lines."""
    try:
        latest = update()
    except Exception as e:
        return [f"trail: shadow update failed ({e})"]
    out = []
    for leg, vs in latest.items():
        bear = next((r.get("bear") for r in vs.values()
                     if r.get("bear") is not None), None)
        bear_s = f" bear={bear:.2f}" if bear is not None else ""
        parts = []
        for name, r in vs.items():
            pos_s = "LONG" if r["pos"] else "FLAT"
            stop = (f" stop -{r['stop_below_pct']:.1f}%"
                    if r.get("stop_below_pct") else "")
            parts.append(f"{name} {pos_s}/{r['state']}{stop}"
                         f" d={r['delta_vs_bh']:+.2f}")
        out.append(f"trail {leg.upper()}{bear_s}: "
                   + " | ".join(parts))
    return out


if __name__ == "__main__":
    latest = update()
    for leg, vs in latest.items():
        for name, r in vs.items():
            print(f"{leg} {name}: pos={r['pos']} state={r['state']} "
                  f"delta_vs_bh={r['delta_vs_bh']:+.3f} "
                  f"exposure={r['exposure']}")
