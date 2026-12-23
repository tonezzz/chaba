#!/usr/bin/env python3
"""advisor_backtest.py — replay the regime advisor over full history
(BEN-2588).

For every row in jump_hazard_{,thb_}abs2.csv the same regime_action()
advisor_emit.py uses live is applied, then each synthetic prediction is
resolved at the emit horizons (1d/3d/5d/10d/21d) through
forecast_resolve.daily_outcome — identical outcome logic, identical
level-fill checks, no ledger writes. This is the "benchmark each
advisor on all the historical data" half of the loop.

Honest limits (disclosed in the report):
  * close-only fills — intra-day wick touches are missed (conservative)
  * regime rules are the live v1 spec; tuning them on this same history
    would be in-sample — treat output as a baseline, not a tuned edge
  * hazard scores themselves are walk-forward OOS, so the replay is
    legitimately out-of-sample w.r.t. scoring

Usage:
  .venv/bin/python live/advisor_backtest.py [--leg usd|thb|both]
                                            [--out PATH]
"""
from __future__ import annotations

import argparse
import csv
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parent
sys.path.insert(0, str(HERE))

import advisor_emit as ae  # noqa: E402
import forecast_ledger as fl  # noqa: E402
import forecast_resolve as fr  # noqa: E402
import macro_ctx  # noqa: E402

UTC = timezone.utc
HORIZONS = ["1d", "3d", "5d", "10d", "21d"]
COST = {"roundtrip_pct": 0.0012, "source": "ylg-measured-spread"}


def load_rows(fname):
    p = ae.DATA / fname
    with p.open() as f:
        return [r for r in csv.DictReader(f) if (r.get("date") or "")]


def replay_leg(fname, asset, daily, intra, buy_r, sell_r, use_levels,
               variant, bear_max=None, bear_map=None, cold="ensx",
               gdx_max=None, gdx_map=None):
    """Resolve every historical hazard row -> list of outcome dicts for
    one advisor variant (theory x rung spec x leg scope). bear_map:
    {date_str: bear_comp} for bear-gated variants — same gate as live
    via ae.apply_bear_gate."""
    spec = fr.series_for_asset(asset, daily, intra)
    out = []
    for row in load_rows(fname):
        d = (row.get("date") or "")[:10]
        try:
            created = datetime.fromisoformat(d).replace(tzinfo=UTC)
        except Exception:
            continue
        action, regime = ae.regime_action(row, cold)
        if bear_max is not None:
            action, regime = ae.apply_bear_gate(
                action, regime,
                (bear_map or {}).get(d), bear_max)
        if gdx_max is not None:
            action, regime = ae.apply_gdx_gate(
                action, regime, (gdx_map or {}).get(d), gdx_max)
        levels = None
        if use_levels:
            if action == "DISTRIBUTE":
                levels = ae._levels(sell_r, "sell")
            elif action == "ACCUMULATE":
                levels = ae._levels(buy_r, "buy")
        pred = {"forecast": {"action": action,
                             "direction": fl.DIRECTION_OF.get(action,
                                                               "flat"),
                             "levels": levels},
                "cost_model": COST}
        for h in HORIZONS:
            rat = created + fl.HORIZONS[h]
            outcome, err = fr.daily_outcome(spec, created, rat, h,
                                            levels=levels)
            if outcome is None:
                continue
            fr._derive_mfe_mae(outcome)
            scores, dbp, obp, hit = fr.score_outcome(pred, outcome)
            out.append({
                "variant": variant, "date": d, "action": action,
                "regime": regime, "horizon": h,
                "fwd_ret": outcome.get("forward_return_pct"),
                "mfe": outcome.get("mfe_pct"), "mae": outcome.get("mae_pct"),
                "dec_bp": outcome.get("decision_value_bp_net"),
                "opp_bp": outcome.get("opportunity_cost_bp"),
                "hit": scores.get("direction_correct"),
                "level_fills": outcome.get("level_fills") or [],
                "lvl_pnl": outcome.get("level_pnl_bp_vs_end"),
            })
    return out


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def _pct(x):
    return f"{x * 100:.1f}%" if x is not None else "—"


def aggregate(rows):
    """rows -> per (action, regime, horizon) stats + unconditional base."""
    cell = defaultdict(lambda: {"n": 0, "fwd": [], "dec": [], "hit": 0,
                                "hit_n": 0, "buy": [0, 0], "sell": [0, 0],
                                "lvl_pnl": []})
    base = defaultdict(list)
    for r in rows:
        h = r["horizon"]
        base[h].append(r["fwd_ret"])
        c = cell[(r["variant"], r["action"], r["regime"], h)]
        c["n"] += 1
        c["fwd"].append(r["fwd_ret"])
        c["dec"].append(r["dec_bp"])
        if r["lvl_pnl"] is not None:
            c["lvl_pnl"].append(r["lvl_pnl"])
        if r["hit"] is not None:
            c["hit_n"] += 1
            c["hit"] += int(r["hit"])
        for f in r["level_fills"]:
            side = "buy" if f.get("side") == "buy" else "sell"
            c[side][1] += 1
            c[side][0] += int(bool(f.get("filled")))
    return cell, base


def render(rows_by_variant):
    L = ["# Advisor backtest — jump-hazard regime variants on full "
         "history", "",
         "Replay of `regime_action()` (shared live/backtest spec) over "
         "every hazard CSV row for each advisor variant in "
         "advisor_emit.GOLD_VARIANTS, resolved via forecast_resolve "
         "daily outcomes at 1d/3d/5d/10d/21d. Close-only level fills "
         "(intra-day wicks missed — conservative).", ""]
    for variant, leg_rows in rows_by_variant.items():
        L += [f"## {variant}", ""]
        for leg, rows in leg_rows.items():
            if not rows:
                continue
            L += [f"### {leg.upper()} leg — {len(rows)} resolved cells",
                  ""]
            cell, base = aggregate(rows)
            base_mean = {h: _mean(base[h]) for h in HORIZONS}
            L += ["| action | regime | horizon | n | mean fwd% | "
                  "uncond fwd% | mean dec bp | hit% | buy-fill% | "
                  "sell-fill% | ladder bp |",
                  "|---|---|---|---|---|---|---|---|---|---|---|"]
            for key in sorted(cell, key=lambda k: (k[1], k[2],
                                                   HORIZONS.index(k[3]))):
                _, a, reg, h = key
                c = cell[key]
                hr = c["hit"] / c["hit_n"] if c["hit_n"] else None
                bf = (f"{_pct(c['buy'][0] / c['buy'][1])}"
                      if c["buy"][1] else "—")
                sf = (f"{_pct(c['sell'][0] / c['sell'][1])}"
                      if c["sell"][1] else "—")
                lp = _mean(c["lvl_pnl"])
                lp_s = f"{lp:+.1f}" if lp is not None else "—"
                L.append(
                    f"| {a} | {reg} | {h} | {c['n']} | "
                    f"{_mean(c['fwd']):+.2f} | "
                    f"{(base_mean[h] or 0):+.2f} | "
                    f"{_mean(c['dec']):+.1f} | {_pct(hr)} | {bf} | {sf} "
                    f"| {lp_s} |")
            L.append("")
    L += ["Notes: mean dec bp = direction-signed return minus cost "
          "(HOLD scores 0 with opportunity cost shown separately in the "
          "ledger). Uncond fwd% = all rows that horizon. Level fills "
          "count rungs touched by closes inside the horizon window. "
          "Ladder bp = weight-normalised edge of filled rungs vs the "
          "horizon-end mark (sell: px_fill - end; buy: end - px_fill; "
          "bp of start notional, unfilled tranches = 0).", ""]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--leg", choices=["usd", "thb", "both"],
                    default="both")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    daily = fr.load_daily()
    intra = fr.load_intraday()
    legs = ["usd", "thb"] if args.leg == "both" else [args.leg]
    # bear_comp series per leg (computed once — rolling 5y PIT ranks
    # are too heavy to redo per variant)
    import trail_overlay as to
    bear_maps = {}
    for leg in legs:
        loaded = to.load_leg(leg)
        if loaded is not None:
            df, rc = loaded
            bear_maps[leg] = {
                str(ix.date()): to._f(v)
                for ix, v in to.bear_comp(df, rc).items()}
    # GDX/XAU 200d-position map (OPS-0121) — computed once, shared by
    # gdx-gated variants; {} when gdx/xau csvs are unavailable
    try:
        gdx_map = macro_ctx.gdx_ratio_pos()
    except Exception:
        gdx_map = {}
    rows_by_variant = {}
    for theory, legs_ok, buy_r, sell_r, use_levels, bear_max, cold, \
            gdx_max in ae.GOLD_VARIANTS:
        leg_rows = {}
        for fname, asset, leg in ae.GOLD_LEGS:
            if leg not in legs or (legs_ok and leg not in legs_ok):
                continue
            rows = replay_leg(fname, asset, daily, intra,
                              buy_r, sell_r, use_levels, theory,
                              bear_max=bear_max,
                              bear_map=bear_maps.get(leg), cold=cold,
                              gdx_max=gdx_max, gdx_map=gdx_map)
            leg_rows[leg] = rows
            print(f"{theory}/{leg}: {len(rows)} resolved cells",
                  file=sys.stderr)
        rows_by_variant[theory] = leg_rows
    md = render(rows_by_variant)
    if args.out:
        Path(args.out).write_text(md)
        print(f"wrote {args.out}", file=sys.stderr)
    else:
        print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
