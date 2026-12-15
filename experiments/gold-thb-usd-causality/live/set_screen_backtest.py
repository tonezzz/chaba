#!/usr/bin/env python3
"""set_screen_backtest.py — replay the SET buy-zone screen over history
(BEN-2588).

Recomputes zone per ticker per day from data/set50_stocks/<T>.csv with
the SAME rule as set_stock_screen.stock_state (close > SMA200 AND
r5 <= 0 -> BUY_ZONE), detects zone ENTRIES (the economically meaningful
event — a name sitting in-zone for weeks is one idea, not 20), then
resolves each entry through forecast_resolve.daily_outcome at the emit
horizons (5d/10d/21d/63d) — identical outcome logic, identical
close-only -3/-6/-9% bid fills, identical level_pnl_bp_vs_end.

Metrics per horizon: n entries, mean fwd ret vs SET50 index over the
same window (excess return), direction hit, rung fill rates, ladder bp.
Split by index regime (SET50 above/below its SMA200) — buy-zone dips
during index downtrends may be falling knives, and the live card shows
idx_above precisely because it matters.

Caveats (disclosed in report): TICKERS = today's SET50 + HELD (no PIT
constituent history — survivorship: delisted names absent); px CSVs
cover the WATCH universe only; close-only fills miss intra-day wicks.

Run:  .venv/bin/python live/set_screen_backtest.py [--out PATH]
"""
from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import advisor_emit as ae  # noqa: E402
import forecast_ledger as fl  # noqa: E402
import forecast_resolve as fr  # noqa: E402
from fetch_set50_stocks import TICKERS, HELD  # noqa: E402

UTC = timezone.utc
SMA_N = 200
HORIZONS = ["5d", "10d", "21d", "63d"]
COST = {"roundtrip_pct": 0.003,
        "source": "set-fee-estimate-0.15pct-side-plus-slippage"}
UNIVERSE = list(dict.fromkeys(list(TICKERS) + list(HELD)))


def ticker_frame(t):
    p = ae.DATA / "set50_stocks" / f"{t}.csv"
    if not p.exists():
        return None
    df = pd.read_csv(p, parse_dates=["date"]).set_index("date")
    c = df["close"].astype(float).sort_index()
    if len(c) < SMA_N + 10:
        return None
    sma = c.rolling(SMA_N).mean()
    r5 = c.pct_change(5)
    zone = np.where(c > sma, np.where(r5 <= 0, "BUY_ZONE", "ABOVE"),
                    "BELOW")
    zone[pd.isna(sma) | pd.isna(r5)] = ""
    return pd.DataFrame({"close": c, "zone": zone}, index=c.index)


def index_frame():
    df = pd.read_csv(ae.DATA / "set50.csv", parse_dates=["date"]
                     ).set_index("date")
    c = df["close"].astype(float).sort_index()
    sma = c.rolling(SMA_N).mean()
    return pd.DataFrame({"close": c, "above": c > sma}, index=c.index)


def find_entries(frames):
    """zone-entry events: BUY_ZONE today, not BUY_ZONE yesterday."""
    ev = []
    for t, f in frames.items():
        z = f["zone"].values
        for i in range(1, len(z)):
            if z[i] == "BUY_ZONE" and z[i - 1] != "BUY_ZONE":
                ev.append({"t": t, "date": str(f.index[i].date()),
                           "px": float(f["close"].iat[i])})
    return ev


def idx_ret(idx, d0, d1):
    """SET50 close-to-close return over [d0, d1] (nearest sessions)."""
    c = idx["close"]
    s = c.loc[:d0].iloc[-1] if len(c.loc[:d0]) else np.nan
    e = c.loc[d1:].iloc[0] if len(c.loc[d1:]) else np.nan
    if not np.isfinite(s) or not np.isfinite(e) or not s:
        return None
    return float(e / s - 1)


def idx_above(idx, d0):
    a = idx["above"].loc[:d0]
    return bool(a.iloc[-1]) if len(a) else None


def resolve_event(t, ev_date, horizons=HORIZONS):
    """Resolve one entry via forecast_resolve.daily_outcome — same
    outcome path as live predictions."""
    series = fr.set_series(t)
    spec = {"kind": "daily", "series": series,
            "_dates": sorted(series)}
    created = datetime.fromisoformat(ev_date).replace(tzinfo=UTC)
    levels = ae._levels(ae.SET_BID_RUNGS, "buy")
    pred = {"forecast": {"action": "BUY", "direction": "up",
                         "levels": levels},
            "cost_model": COST, "variant_id": "set-screen-backtest"}
    out = []
    for h in horizons:
        rat = created + fl.HORIZONS[h]
        outcome, err = fr.daily_outcome(spec, created, rat, h,
                                        levels=levels)
        if outcome is None:
            continue
        fr._derive_mfe_mae(outcome)
        scores, dbp, obp, hit = fr.score_outcome(pred, outcome)
        out.append({"h": h, "fwd": outcome.get("forward_return_pct"),
                    "dec_bp": outcome.get("decision_value_bp_net"),
                    "hit": scores.get("direction_correct"),
                    "lvl_pnl": outcome.get("level_pnl_bp_vs_end"),
                    "fills": outcome.get("level_fills") or [],
                    "end_date": (outcome.get("end_ts") or "")[:10]})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    frames = {}
    for t in UNIVERSE:
        f = ticker_frame(t)
        if f is not None:
            frames[t] = f
    idx = index_frame()
    events = find_entries(frames)
    print(f"universe {len(frames)}/{len(UNIVERSE)} tickers, "
          f"{len(events)} buy-zone entries", file=sys.stderr)

    # resolve every event
    rows = []
    for i, e in enumerate(events):
        res = resolve_event(e["t"], e["date"])
        for r in res:
            d0 = e["date"]
            d1 = r["end_date"]
            r.update({"t": e["t"], "entry": d0,
                      "idx_ret": idx_ret(idx, d0, d1) if d1 else None,
                      "idx_above": idx_above(idx, d0)})
            rows.append(r)
        if (i + 1) % 200 == 0:
            print(f"  {i + 1}/{len(events)} events", file=sys.stderr)

    # aggregate per horizon (+ index-regime split)
    L = ["# SET buy-zone screen backtest — zone entries vs SET50",
         "",
         f"{len(events)} BUY_ZONE entries across {len(frames)} tickers "
         "(today's SET50+HELD universe — survivorship caveat). Entries "
         "resolved via forecast_resolve at 5d/10d/21d/63d; rungs "
         "-3/-6/-9% close-only. idx_ret = SET50 same-window return; "
         "excess = stock fwd - idx fwd.", ""]
    L += ["| horizon | n | mean fwd% | mean idx% | excess% | hit% | "
          "buy-fill% | ladder bp |", "|---|---|---|---|---|---|---|---|"]
    for h in HORIZONS:
        rs = [r for r in rows if r["h"] == h]
        if not rs:
            continue
        fw = [r["fwd"] for r in rs if r["fwd"] is not None]
        ir = [r["idx_ret"] * 100 for r in rs if r["idx_ret"] is not None]
        pairs = [(r["fwd"], r["idx_ret"] * 100) for r in rs
                 if r["fwd"] is not None and r["idx_ret"] is not None]
        exc = [a - b for a, b in pairs]
        hits = [r["hit"] for r in rs if r["hit"] is not None]
        fills = [f for r in rs for f in r["fills"]]
        bn = [f for f in fills if f.get("side") == "buy"]
        bf = (sum(bool(f.get("filled")) for f in bn) / len(bn)
              if bn else None)
        lp = [r["lvl_pnl"] for r in rs if r["lvl_pnl"] is not None]
        bf_s = f"{bf * 100:.0f}%" if bf is not None else "—"
        lp_s = f"{np.mean(lp):+.1f}" if lp else "—"
        def _m(xs, fmt="{:+.2f}"):
            return fmt.format(float(np.mean(xs))) if xs else "—"
        hr = (f"{np.mean(hits) * 100:.0f}%" if hits else "—")
        L.append(f"| {h} | {len(rs)} | {_m(fw)} | {_m(ir)} | "
                 f"{_m(exc)} | {hr} | {bf_s} | {lp_s} |")
    L.append("")
    # index-regime split at 21d
    L += ["## By index regime (21d horizon)", "",
          "| idx regime | n | mean fwd% | mean idx% | excess% |",
          "|---|---|---|---|---|"]
    for flag in (True, False, None):
        rs = [r for r in rows if r["h"] == "21d"
              and r["idx_above"] == flag]
        if not rs:
            continue
        pairs = [(r["fwd"], r["idx_ret"] * 100) for r in rs
                 if r["fwd"] is not None and r["idx_ret"] is not None]
        lbl = {True: "above", False: "below"}.get(flag, "unknown")
        if pairs:
            exc = [a - b for a, b in pairs]
            L.append(f"| {lbl} | {len(rs)} | "
                     f"{np.mean([a for a, _ in pairs]):+.2f} | "
                     f"{np.mean([b for _, b in pairs]):+.2f} | "
                     f"{np.mean(exc):+.2f} |")
    L.append("")
    # worst/best tickers at 21d
    L += ["## Per-ticker excess (21d, top/bottom 5)", ""]
    by_t = defaultdict(list)
    for r in rows:
        if r["h"] == "21d" and r["fwd"] is not None \
                and r["idx_ret"] is not None:
            by_t[r["t"]].append(r["fwd"] - r["idx_ret"] * 100)
    agg = sorted(((np.mean(v), t, len(v)) for t, v in by_t.items()),
                 key=lambda x: -x[0])
    L.append("best: " + "; ".join(f"{t} {m:+.1f}% (n={n})"
                                  for m, t, n in agg[:5]))
    L.append("worst: " + "; ".join(f"{t} {m:+.1f}% (n={n})"
                                   for m, t, n in agg[-5:]))
    L += ["", "_generated by live/set_screen_backtest.py — zone-entry "
          "replay on production px history; not a trading system._", ""]
    md = "\n".join(L)
    if args.out:
        Path(args.out).write_text(md)
        print(f"wrote {args.out}", file=sys.stderr)
    else:
        print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
