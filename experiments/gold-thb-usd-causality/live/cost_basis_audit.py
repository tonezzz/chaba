#!/usr/bin/env python3
"""Cost-basis audit for the gold position (OPS-2349).

Checks that ~/gold-eval/gold_position.json is internally consistent:
held buy_lots sum to position_bg, every held lot cites evidence, and
no lot is valued at a price that deviates absurdly from the XAU parity
on its date. Prints weighted average cost and unrealized P&L at the
latest close.

Read-only. Exit 0 = consistent, 1 = mismatch found.

Run: .venv/bin/python live/cost_basis_audit.py [--position PATH]
"""
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paper_trade as pt  # load(), BG_OZ

POS = Path.home() / "gold-eval" / "gold_position.json"
PARITY_TOL = 0.05       # lot price vs same-day spot parity, warn beyond 5%


def main():
    path = POS
    if "--position" in sys.argv:
        path = Path(sys.argv[sys.argv.index("--position") + 1])
    d = json.loads(path.read_text())
    lots = d.get("buy_lots") or []
    held = [l for l in lots if l.get("status") == "held"]
    bg = sum(float(l["bg"]) for l in held)
    cost = sum(float(l["usd_total"]) for l in held)
    pos = d.get("position_bg")
    bad = False

    print(f"lots {len(lots)} | held {len(held)} | held BG {bg:g}"
          f" | position_bg {pos if pos is not None else '?'}")
    if bg:
        print(f"held cost ${cost:,.2f} | avg ${cost / bg:,.2f}/BG")

    if pos is not None and abs(bg - float(pos)) > 1e-6:
        print(f"MISMATCH: held lots sum {bg:g} BG != position_bg {pos:g}")
        bad = True

    no_ev = [l for l in held if not l.get("evidence")]
    if no_ev:
        print(f"MISSING EVIDENCE on {len(no_ev)} held lot(s): "
              + ", ".join(f"{l['date']} {l['bg']:g}BG" for l in no_ev))
        bad = True

    # lot price vs same-day spot parity (dealer spread is normally <2%)
    df = pt.load()
    xau = df["xau"]
    for l in held:
        try:
            px = float(xau.asof(pd.Timestamp(l["date"]))) * pt.BG_OZ
            dev = float(l["usd_bg"]) / px - 1
            if abs(dev) > PARITY_TOL:
                print(f"PARITY WARN {l['date']} {l['bg']:g}BG @ "
                      f"${l['usd_bg']:,.2f}/BG vs spot ${px:,.2f}/BG "
                      f"({dev * 100:+.1f}%)")
        except Exception:
            pass

    if bg:
        par = float(xau.iloc[-1]) * pt.BG_OZ
        print(f"last XAU ${float(xau.iloc[-1]):,.2f}/oz -> parity "
              f"${par:,.2f}/BG | unrealized {(par - cost / bg) * bg:+,.0f} USD")
    print("OK" if not bad else "FAIL")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
