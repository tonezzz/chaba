#!/usr/bin/env python3
"""set_posrange_backtest.py — tradable test of the OPS-3580 findings.

The direction-feature scan found pos_range (close location in daily
range) positively predicts fwd returns every year 2000-2026, and volume
surprises (vol_z/turn_z) negatively predict them. This script tests
whether either survives realistic execution:

  - entry at NEXT DAY'S OPEN (not same close — removes the overnight
    piece the scan's close-to-close fwd returns included)
  - exit at open H trading days later (open-to-open)
  - 30bp round-trip cost per trade
  - liquid universe only (top half by median dollar volume)
  - event-study style: every qualifying signal-day is one trade

Variants:
  long_hi   pos_range >= 0.90          -> long
  short_lo  pos_range <= 0.10          -> short
  long_ls   long_hi + short_lo combined spread
  fade_vol  vol_z >= 3.0               -> short (volume-spike fade)
  mom_rev   mom20 <= bottom decile     -> long (weekly reversal)

Baselines: unconditional open-open H-day returns for the same names.

Card: OPS-3582. Advisory only.

Usage:
  python3 research/set_posrange_backtest.py --data <tier>/data \
      --out-json <tier>/data/set_posrange_backtest.json \
      --out-md docs/reports/trading-strategy-eval/pos-range-backtest-2026-12-28.md
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import set_jump_hazard as sjh  # noqa: E402

COST_RT = 0.003          # 30bp round-trip, matches live assumption order
HOLD = 5                 # trading days open-to-open
HOLD10 = 10
LIQ_QUANTILE = 0.5       # top half by median dollar volume
MIN_TRADES = 200


def symbol_frame(f, cal):
    df = pd.read_csv(f, parse_dates=["date"])
    df = df.dropna(subset=["close"]).sort_values("date")
    df = df.drop_duplicates("date").set_index("date")
    for col in ("open", "high", "low", "volume"):
        if col not in df.columns:
            df[col] = np.nan
    df = df.reindex(cal)
    c = df["close"].astype(float)
    if c.notna().sum() < 300:
        return None
    o, h, l, v = (df["open"].astype(float), df["high"].astype(float),
                  df["low"].astype(float), df["volume"].astype(float))
    ret = np.log(c).diff()
    ret = ret.where(ret.abs() <= sjh.SPLIT_SCREEN)
    out = pd.DataFrame(index=cal)
    out["open"] = o
    out["close"] = c
    out["pos_range"] = (c - l) / (h - l).replace(0, np.nan)
    out["vol_z"] = v / v.rolling(252, min_periods=120).median()
    lg = np.log(c)
    out["mom20"] = lg - lg.shift(20)
    out["ret"] = ret
    out["dvol"] = c * v
    out["_sym"] = f.stem
    return out


def fwd_open_ret(p, h):
    """open-to-open return entering next day, exiting h days later.

    Signal at day t (uses close_t). Entry open at t+1. Exit open at t+1+h.
    Calendar-day based on the trading calendar index.
    """
    o = p["open"]
    entry = o.shift(-1)                 # next trading day's open
    exitp = o.shift(-(1 + h))           # h trading days after entry
    return exitp / entry - 1.0


def trades_for(p, mask, h, direction):
    """mask True at signal day t -> trade ret = dir * (exit/entry - 1)."""
    r = fwd_open_ret(p, h)
    m = mask & r.notna() & p["open"].shift(-1).notna()
    rets = direction * r[m]
    return rets


def stats(rets, name):
    rets = rets.dropna()
    n = len(rets)
    if n < MIN_TRADES:
        return {"name": name, "n": int(n), "note": "insufficient"}
    net = rets - COST_RT
    t = net.mean() / (net.std() / np.sqrt(n)) if net.std() > 0 else np.nan
    return {"name": name, "n": int(n),
            "gross_bp": float(rets.mean() * 1e4),
            "net_bp": float(net.mean() * 1e4),
            "hit": float((net > 0).mean()),
            "t_net": float(t),
            "per_year": {int(y): float(g.mean() * 1e4)
                         for y, g in net.groupby(net.index.year)
                         if len(g) >= 10}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out-json", required=True)
    ap.add_argument("--out-md", required=True)
    args = ap.parse_args()
    data = Path(args.data)

    idx = sjh.load_index_close(data, "set.csv")
    cal = idx.index.sort_values()

    panels = []
    for f in sorted((data / "set_pit_stocks").glob("*.csv")):
        try:
            p = symbol_frame(f, cal)
            if p is not None:
                panels.append(p)
        except Exception as e:
            print(f"  skip {f.stem}: {e}", file=sys.stderr)
    print(f"  panels: {len(panels)}", file=sys.stderr)

    # liquidity split: median dollar volume per symbol
    med = pd.Series({p["_sym"].iloc[0]: float(p["dvol"].median())
                     for p in panels}).dropna()
    cut = med.quantile(LIQ_QUANTILE)
    liquid = set(med[med >= cut].index)
    up = [p for p in panels if p["_sym"].iloc[0] in liquid]
    print(f"  liquid universe: {len(up)} (median dvol cut "
          f"{cut / 1e6:.1f}M THB)", file=sys.stderr)

    results = {"cost_rt": COST_RT, "hold": HOLD, "universe": len(up),
               "variants": {}, "baseline": {}}

    # baseline: unconditional open-open returns, all liquid names
    base5, base10 = [], []
    for p in up:
        base5.append(fwd_open_ret(p, HOLD))
        base10.append(fwd_open_ret(p, HOLD10))
    b5 = pd.concat(base5).dropna()
    b10 = pd.concat(base10).dropna()
    results["baseline"] = {
        "fwd5_open_open_bp": float(b5.mean() * 1e4),
        "fwd10_open_open_bp": float(b10.mean() * 1e4)}

    # decile thresholds pooled across liquid names (per-day cross-section
    # would be more correct; use pooled quantiles as approximation and
    # note it). Better: per-day rank. Implement per-day decile mask.
    pos = pd.DataFrame({p["_sym"].iloc[0]: p["pos_range"] for p in up})
    vz = pd.DataFrame({p["_sym"].iloc[0]: p["vol_z"] for p in up})
    m20 = pd.DataFrame({p["_sym"].iloc[0]: p["mom20"] for p in up})
    hi_mask = pos.ge(pos.quantile(0.9, axis=1), axis=0)   # per-day d9+
    lo_mask = pos.le(pos.quantile(0.1, axis=1), axis=0)
    vz_hi = vz.ge(vz.quantile(0.99, axis=1), axis=0)      # top-1% vol spike
    m20_lo = m20.le(m20.quantile(0.1, axis=1), axis=0)    # weekly losers

    variants = [
        ("long_hi_posrange", hi_mask, 1, HOLD),
        ("short_lo_posrange", lo_mask, -1, HOLD),
        ("long_ls_posrange", hi_mask, 1, HOLD),   # placeholder
        ("fade_volz_p99", vz_hi, -1, HOLD10),
        ("long_mom20_rev", m20_lo, 1, HOLD),
    ]

    for name, mask_df, direction, h in variants:
        if name == "long_ls_posrange":
            continue
        all_r = []
        for p in up:
            sym = p["_sym"].iloc[0]
            if sym not in mask_df.columns:
                continue
            all_r.append(trades_for(p, mask_df[sym], h, direction))
        rets = pd.concat(all_r).dropna()
        results["variants"][name] = stats(rets, name)

    # long-short decile spread per day (equal-weight d9 long, d1 short)
    r5_by_sym = {p["_sym"].iloc[0]: fwd_open_ret(p, HOLD) for p in up}
    sym_of = {p["_sym"].iloc[0]: p for p in up}
    ls_daily = []
    for d in pos.index:
        row = pos.loc[d].dropna()
        if len(row) < 20:
            continue
        hi = set(row[row >= row.quantile(0.9)].index)
        lo = set(row[row <= row.quantile(0.1)].index)
        if not hi or not lo:
            continue
        longs = [r5_by_sym[s].get(d, np.nan) for s in hi]
        shorts = [-r5_by_sym[s].get(d, np.nan) for s in lo]
        l_ = pd.Series(longs).mean()
        s_ = pd.Series(shorts).mean()
        if np.isfinite(l_) and np.isfinite(s_):
            ls_daily.append(l_ + s_)
    ls = pd.Series(ls_daily).dropna()
    if len(ls):
        net = ls - COST_RT
        results["variants"]["long_short_posrange_deciles"] = {
            "n_days": int(len(net)),
            "gross_bp": float(ls.mean() * 1e4),
            "net_bp": float(net.mean() * 1e4),
            "hit": float((net > 0).mean()),
            "t_net": float(net.mean() / (net.std() / np.sqrt(len(net)))
                         if net.std() > 0 else np.nan)}

    Path(args.out_json).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out_json).write_text(json.dumps(results, indent=1,
                                             default=str))

    lines = ["# pos_range conditioned backtest — OPS-3582", "",
             f"Generated {pd.Timestamp.now():%Y-%m-%d %H:%M}",
             f"Universe: {len(up)} liquid names (top-half median dollar "
             f"vol); entry next open, exit open +{HOLD}d; cost "
             f"{COST_RT * 100:.0f}bp RT; per-day cross-sectional deciles.",
             "",
             f"Baseline open-open fwd{HOLD}: {results['baseline']['fwd5_open_open_bp']:+.1f}bp | "
             f"fwd{HOLD10}: {results['baseline']['fwd10_open_open_bp']:+.1f}bp",
             "",
             "| variant | n | gross bp | net bp | hit | t |",
             "|---|---|---|---|---|---|"]
    for k, v in results["variants"].items():
        if "net_bp" in v:
            lines.append(f"| {k} | {v.get('n', v.get('n_days'))} | "
                         f"{v['gross_bp']:+.1f} | {v['net_bp']:+.1f} | "
                         f"{v['hit']:.2f} | {v['t_net']:+.2f} |")
        else:
            lines.append(f"| {k} | {v.get('n', v.get('n_days'))} | — | — | — | — |")
    for k, v in results["variants"].items():
        py = v.get("per_year")
        if py:
            lines += ["", f"### {k} net bp by year",
                      " ".join(f"{y}:{x:+.0f}" for y, x in sorted(py.items()))]
    Path(args.out_md).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out_md).write_text("\n".join(lines) + "\n")
    print(f"wrote {args.out_json} + {args.out_md}", file=sys.stderr)


if __name__ == "__main__":
    main()
