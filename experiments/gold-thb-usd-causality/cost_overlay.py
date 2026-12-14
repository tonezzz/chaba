#!/usr/bin/env python3
"""Post-hoc transaction-cost overlay for paper-trade ledgers.

Ledgers/trades stay raw mid-price — cost is a property of the vehicle
you'd actually trade, not the signal, so it lives here in evaluation
(OPS-2214 follow-up; SET already bakes COST=0.0015/side into its sim,
gold has none).

Gold roundtrip = 3 transaction legs (BUY THB->gold, SELL gold->USD,
CONVERT USD->THB). A CONVERT trade record carries proceeds_thb (P,
gross THB at convert) and entry_thb (E, THB paid at buy), so per-leg
cost c (decimal) gives:

    net(c) = P * (1 - c)**2 - E * (1 + c)
             ^sell+convert legs^   ^buy leg^

(c^2 compounding terms are ~0.01% of notional at 100bps — kept anyway
since the formula is already closed-form.)

SET trades record pnl_pct NET of 2 x 0.0015 already; gross is
recovered as pnl_pct + 0.3 pct-pts, then re-costed per side. SET
reports in pct-pts (no notional in the trade records); gold in THB.

Usage:
    uv run --no-project --with pandas --with numpy \
        python cost_overlay.py trades_a.json trades_b.json ...
    python cost_overlay.py --glob '/path/trades_*.json'
"""
import argparse
import glob
import json
import sys
from pathlib import Path

SET_COST_PER_SIDE = 0.0015   # baked into set_paper_trade.py COST
SCENARIOS_BPS = [0, 15, 25, 50, 100]   # per transaction leg


def load_trades(path):
    with open(path) as f:
        return json.load(f)


def is_gold(trades):
    return any(t.get("side") in ("SELL_GOLD", "CONVERT") for t in trades)


def gold_roundtrips(trades):
    """Completed roundtrips = CONVERT records (realized pnl booked)."""
    out = []
    for t in trades:
        if t.get("side") == "CONVERT" and "pnl_thb" in t \
                and "proceeds_thb" in t and "entry_thb" in t:
            out.append(t)
    return out


def gold_net_pnl(t, c):
    return t["proceeds_thb"] * (1 - c) ** 2 - t["entry_thb"] * (1 + c)


def set_roundtrips(trades):
    return [t for t in trades
            if t.get("side") == "SELL" and "pnl_pct" in t]


def set_net_pct(t, c):
    gross_pct = t["pnl_pct"] + 2 * SET_COST_PER_SIDE * 100
    return gross_pct - 2 * c * 100


def analyze(path):
    trades = load_trades(path)
    rows = []
    if is_gold(trades):
        rts = gold_roundtrips(trades)
        open_legs = sum(1 for t in trades
                        if t.get("side") in ("BUY", "SELL_GOLD")) \
            - 2 * len(rts)
        gross = sum(t["pnl_thb"] for t in rts)
        unit = "THB"
        for bps in SCENARIOS_BPS:
            c = bps / 1e4
            nets = [gold_net_pnl(t, c) for t in rts]
            net = sum(nets)
            rows.append(dict(legs_per_rt=3, cost_bps=bps,
                             drag=gross - net, net=net,
                             mean_rt=net / len(rts) if rts else 0.0))
        meta = dict(kind="gold", n_rts=len(rts), gross=gross,
                    unit=unit, open_legs=max(open_legs, 0))
    else:
        rts = set_roundtrips(trades)
        gross = sum(t["pnl_pct"] for t in rts)
        unit = "pct-pts"
        for bps in SCENARIOS_BPS:
            c = bps / 1e4
            nets = [set_net_pct(t, c) for t in rts]
            net = sum(nets)
            rows.append(dict(legs_per_rt=2, cost_bps=bps,
                             drag=gross - net, net=net,
                             mean_rt=net / len(rts) if rts else 0.0))
        meta = dict(kind="set", n_rts=len(rts), gross=gross,
                    unit=unit, open_legs=0)
    return meta, rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="*")
    ap.add_argument("--glob", dest="globpat")
    a = ap.parse_args()
    paths = list(a.files)
    if a.globpat:
        paths += sorted(glob.glob(a.globpat))
    if not paths:
        ap.error("no trades files given")

    all_rows = {}
    for p in paths:
        name = Path(p).stem.replace("trades_", "")
        meta, rows = analyze(p)
        all_rows[name] = (meta, rows)
        print(f"== {name}  [{meta['kind']}, {meta['n_rts']} roundtrips"
              + (f", {meta['open_legs']} unclosed legs" if meta["open_legs"]
                 else "") + f", gross={meta['gross']:,.2f} {meta['unit']}]")
        print(f"   {'cost/leg':>8} {'legs/rt':>7} {'drag':>12} "
              f"{'net':>12} {'net/rt':>10}")
        for r in rows:
            print(f"   {r['cost_bps']:>7}bps {r['legs_per_rt']:>7} "
                  f"{r['drag']:>12,.2f} {r['net']:>12,.2f} "
                  f"{r['mean_rt']:>10,.2f}")
        print()

    # Cross-variant pivot: net total per file x scenario
    if len(all_rows) > 1:
        names = list(all_rows)
        bps_list = SCENARIOS_BPS
        print("== net totals pivot ({} {}) ==".format(
            names[0].split("-")[0] and "variant", all_rows[names[0]][0]["unit"]))
        hdr = f"{'variant':<22}" + "".join(f"{b:>10}bps" for b in bps_list)
        print(hdr)
        for n in names:
            meta, rows = all_rows[n]
            cells = "".join(f"{r['net']:>14,.0f}" for r in rows)
            print(f"{n:<22}{cells}")


if __name__ == "__main__":
    main()
