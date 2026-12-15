#!/usr/bin/env python3
"""set_trail_overlay.py — live shadow tracker for the SET per-name
trailing-stop overlay (BEN-2588 follow-up to set_trail_backtest).

set_trail_backtest found ZT12_stop (BUY_ZONE entry -> 12% close-trail
exit) the best exit-managed variant: +5.41%/trade, +1.82% mean excess
vs SET50, portfolio logret +5.20 vs SET50-bh +1.63. This module
replays the same rules over the stored per-ticker CSVs on each run
and shadows the OPEN trades + finalized trade ledger — live
accumulation starting now, same pattern as live/trail_overlay.py
for gold.

Semantics identical to set_trail_backtest.zt_pos_series(..., "stop"):
  entry  — first close where zone flips INTO BUY_ZONE
           (zone = close>SMA200 AND 5d-ret<=0, set_screen_backtest
           .ticker_frame — the screen's own definition)
  exit   — close <= running_peak*(1-K); one open trade per name;
           a new zone-entry after an exit re-enters
  flat names earn cash. Close-only fills, no costs in state (costs
  applied at trade finalize: COST_RT subtracted once).

Outputs (under ~/gold-eval/forecast/):
  set_trail_state.json   — latest open-trade state per ticker/variant
                           (rewritten whole each run; small)
  set_trail_trades.jsonl — append-only finalized trades
                           (dedupe key ticker|variant|entry_date)

Run standalone: .venv/bin/python live/set_trail_overlay.py
Imported by advisor_emit.py (daily 08:10 chain).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from set_screen_backtest import UNIVERSE, ticker_frame  # noqa: E402
from set_trail_backtest import COST_RT, zt_pos_series  # noqa: E402

OUT_DIR = Path.home() / "gold-eval" / "forecast"
STATE_JSON = OUT_DIR / "set_trail_state.json"
TRADES_JSONL = OUT_DIR / "set_trail_trades.jsonl"

# variant name -> trail width K (stop-only exits — the backtest
# winner; stoz/st21/h63 variants were dominated)
VARIANTS = {"ZT12_stop": 0.12, "ZT8_stop": 0.08}

_CACHE = {}


def _frames():
    """{ticker: frame} cached — ticker_frame is ~ms per name but the
    rolling ops add up over 56 names x daily runs."""
    if _CACHE:
        return _CACHE
    fr = {}
    for t in UNIVERSE:
        f = ticker_frame(t)
        if f is not None:
            fr[t] = f
    _CACHE.update(fr)
    return _CACHE


def open_trade(f, K):
    """Current open trade for one ticker under ZT<K>_stop, or None.

    zt_pos_series marks the still-open trade exit_i=n-1 reason='eod'
    (pos[-1] stays 0 by convention — pos[t-1] earns ret[t]). Returns
    entry/peak/stop detail for the state file."""
    close = f["close"].values.astype(float)
    pos, trades = zt_pos_series(f, K, "stop")
    if not trades:
        return None
    tr = trades[-1]
    if tr["reason"] != "eod" or tr["exit_i"] != len(close) - 1:
        return None                      # last trade already closed
    s = tr["entry_i"]
    entry_px = close[s]
    if not np.isfinite(entry_px):
        return None
    seg = close[s:]
    peak = float(np.nanmax(seg))
    cur = close[-1]
    if not np.isfinite(cur) or not np.isfinite(peak):
        return None
    stop_px = peak * (1 - K)
    stop_below = (1 - stop_px / cur) * 100 if stop_px < cur else None
    return {
        "entry_date": tr["entry_date"],
        "entry_px": round(float(entry_px), 4),
        "peak_px": round(peak, 4),
        "stop_px": round(float(stop_px), 4),
        "stop_below_pct": (round(float(stop_below), 2)
                           if stop_below is not None else None),
        "days_held": int(len(close) - 1 - s),
        "u_pnl_pct": round(float(cur / entry_px - 1) * 100, 2),
        "n_trades": len(trades),
    }


def all_trades(f, K, t):
    """All trades (closed + open) for ledger diffing."""
    _, trades = zt_pos_series(f, K, "stop")
    out = []
    close = f["close"].values.astype(float)
    for tr in trades:
        entry_px = close[tr["entry_i"]]
        exit_px = (close[tr["exit_i"]]
                   if tr["exit_i"] < len(close) else np.nan)
        gross = (float(exit_px / entry_px - 1)
                 if np.isfinite(exit_px) and np.isfinite(entry_px)
                 else None)
        out.append({
            "ticker": t, "variant": None,  # filled by caller
            "entry_date": tr["entry_date"],
            "exit_date": tr["exit_date"],
            "entry_px": (round(float(entry_px), 4)
                         if np.isfinite(entry_px) else None),
            "exit_px": (round(float(exit_px), 4)
                        if np.isfinite(exit_px) else None),
            "ret_gross_pct": (round(gross * 100, 3)
                              if gross is not None else None),
            "ret_net_pct": (round((gross - COST_RT) * 100, 3)
                            if gross is not None else None),
            "reason": tr["reason"],
            "days": int((pd.Timestamp(tr["exit_date"])
                         - pd.Timestamp(tr["entry_date"])).days),
            "open": tr["reason"] == "eod",
        })
    return out


def _load_jsonl_keys(path):
    keys = set()
    if path.exists():
        try:
            for line in path.read_text().splitlines():
                if line.strip():
                    r = json.loads(line)
                    keys.add((r["ticker"], r["variant"],
                              r["entry_date"]))
        except Exception:
            pass
    return keys


def update():
    """Recompute states + finalize new closed trades. Returns
    {variant: {ticker: state}} for emit_lines."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    frames = _frames()
    state = {}
    new_trades = []
    seen_keys = _load_jsonl_keys(TRADES_JSONL)
    for vname, K in VARIANTS.items():
        vstate = {}
        for t, f in frames.items():
            ot = open_trade(f, K)
            if ot is not None:
                ot["variant"] = vname
                vstate[t] = ot
            for tr in all_trades(f, K, t):
                tr["variant"] = vname
                key = (tr["ticker"], vname, tr["entry_date"])
                if not tr["open"] and key not in seen_keys:
                    seen_keys.add(key)
                    new_trades.append(tr)
        state[vname] = vstate
    if new_trades:
        with TRADES_JSONL.open("a") as fh:
            for tr in new_trades:
                fh.write(json.dumps(tr) + "\n")
    STATE_JSON.write_text(json.dumps(state, indent=1))
    return state


def emit_lines():
    """advisor_emit hook — compact per-variant summary."""
    try:
        state = update()
    except Exception as e:
        return [f"set-trail: update failed ({e})"]
    out = []
    for vname, vs in state.items():
        if not vs:
            out.append(f"set-trail {vname}: flat all {len(_frames())}")
            continue
        ranked = sorted(vs.items(),
                        key=lambda kv: -(kv[1].get("u_pnl_pct") or 0))
        top = ", ".join(f"{t} {r['u_pnl_pct']:+.1f}%"
                        for t, r in ranked[:3])
        worst = ranked[-1]
        out.append(
            f"set-trail {vname}: {len(vs)} long | top {top} | "
            f"worst {worst[0]} {worst[1]['u_pnl_pct']:+.1f}%")
    return out


if __name__ == "__main__":
    st = update()
    for v, vs in st.items():
        print(f"{v}: {len(vs)} open trades")
        for t, r in list(vs.items())[:10]:
            print(f"  {t}: u={r['u_pnl_pct']:+.1f}% "
                  f"stop -{r['stop_below_pct']}% "
                  f"held {r['days_held']}d")
