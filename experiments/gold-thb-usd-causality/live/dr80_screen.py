#!/usr/bin/env python3
"""DR80 depositary-receipt daily screen — MED-0122.

Sibling of set_stock_screen.py for the DR80 universe (Krungthai DRs
over US/global underlyings — NVDA80, BABA80, SP500US80, ...). Prices
already land in data/set50_stocks/<T>.csv via the set-stock-screen
job's year-zip harvest (DR80 is in WATCH), so this job is screen-only:

1. stock_state() per DR80 ticker — same zone logic as SET50:
     BUY ZONE = close > SMA200 AND r5 <= 0
     ABOVE    = close > SMA200, r5 > 0
     BELOW    = close <= SMA200
   Names with < SMA_N+10 bars return None (newer listings like
   SPACEX80/INTEL80 join the screen once they have ~10mo history).
2. Writes data/dr80_stock_screen.json — same schema as the SET50
   screen ({date, index, stocks}); index block carries DR80 breadth
   (fraction of names above SMA200) since no DR80 index exists.
3. advisor_emit.emit_dr80() turns BUY_ZONE names into DR80:<T>
   predictions under theory dr80-buy-zone-ladder.

Advisory-only v1: no TG/wiki/CMS — the prediction ledger + report
are the surface. Only NVDA80 (~102M THB/mo) is truly liquid; the
rest are signal-grade (card dr80-us-stock-screen).

Run:  .venv/bin/python live/dr80_screen.py [--dry-run]
"""
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_set50_stocks import DR80  # noqa: E402
from set_stock_screen import stock_state  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SCREEN_JSON = DATA / "dr80_stock_screen.json"


def main():
    dry = "--dry-run" in sys.argv
    states = [s for t in DR80 if (s := stock_state(t))]
    n_above = sum(1 for s in states if s["px"] > s["sma"])
    breadth = n_above / len(states) if states else 0.0
    idx = {"date": max((s["date"] for s in states), default=""),
           "above": breadth >= 0.5, "breadth": round(breadth, 3),
           "n": len(states)}
    out = {"date": idx["date"], "index": idx, "stocks": states}

    bz = [s for s in states if s["zone"] == "BUY_ZONE"]
    be = [s for s in states if s["zone"] == "BELOW"]
    print(f"dr80_screen {idx['date']}: {len(states)}/{len(DR80)} "
          f"tickers screened, breadth {breadth:.0%} above sma200 "
          f"({n_above}/{len(states)})")
    print(f"  BUY_ZONE {len(bz)}: "
          + (", ".join(sorted(s["t"] for s in bz)) or "-"))
    print(f"  ABOVE {len(states) - len(bz) - len(be)}  "
          f"BELOW {len(be)}")
    for s in sorted(bz, key=lambda s: -(s["mom6"] or -9))[:10]:
        m6 = (f"6m {s['mom6'] * 100:+.0f}%"
              if s["mom6"] is not None else "")
        print(f"    {s['t']:<10} {s['px']:>10.2f} "
              f"r5 {s['r5'] * 100:+.1f}% {m6}")

    if not dry:
        SCREEN_JSON.write_text(json.dumps(out, indent=2))
        print(f"wrote {SCREEN_JSON}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
