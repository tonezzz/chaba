#!/usr/bin/env python3
"""SET-trails probe ledger — OPS-0140 second probe lane (Tony-approved
2026-12-18: both-tiny probe, ~15-50k THB per lane).

Mirrors the ZT12_stop shadow trail (set_trail_overlay state) into a
fixed-slot real-money-sized probe portfolio:

  PROBE_BUDGET_THB / MAX_SLOTS per position, equal weight.
  New trail-signal ticker  -> enter at latest close (first-come;
                              signals beyond MAX_SLOTS are skipped).
  Ticker leaves trail state -> exit at latest close (trail stop or
                              zone exit — whatever ended the shadow
                              trade ends the probe position same day).
  Costs: trail COST_RT (0.3% RT) charged on entry notional.

Only ZT12_stop is probed (backtest leader; ZT8 stays shadow —
correlated entries would just double-count the same idea).

State:  ~/gold-eval/probe/set_trail_probe_state.json
Ledger: ~/gold-eval/probe/set_trail_probe_ledger.csv
Trail:  ~/gold-eval/forecast/set_trail_state.json (shadow source)

Run: .venv/bin/python live/set_trail_probe.py
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import advisor_emit as ae  # noqa: E402  (DATA path + ICT)

PROBE_DIR = Path.home() / "gold-eval" / "probe"
STATE = PROBE_DIR / "set_trail_probe_state.json"
LEDGER = PROBE_DIR / "set_trail_probe_ledger.csv"
TRAIL_STATE = (Path.home() / "gold-eval" / "forecast"
               / "set_trail_state.json")

VARIANT = "ZT12_stop"
PROBE_BUDGET_THB = 30000.0     # mid of Tony's 15-50k probe band
MAX_SLOTS = 8
COST = 0.003                    # trail COST_RT, charged on entry
ICT = timezone(timedelta(hours=7))


def last_close(t: str):
    p = ae.DATA / "set50_stocks" / f"{t}.csv"
    if not p.exists():
        return None, None
    try:
        df = pd.read_csv(p)
        r = df.iloc[-1]
        return float(r["close"]), str(r["date"])[:10]
    except Exception:
        return None, None


def main() -> int:
    today = datetime.now(ICT).date().isoformat()
    if not TRAIL_STATE.exists():
        print("set_trail_probe: no trail state yet")
        return 0
    trail = json.loads(TRAIL_STATE.read_text())
    signals = set((trail.get(VARIANT) or {}).keys())

    PROBE_DIR.mkdir(parents=True, exist_ok=True)
    try:
        st = json.loads(STATE.read_text())
    except Exception:
        st = {"positions": {}, "cash": PROBE_BUDGET_THB, "eq": 1.0,
              "n_trades": 0, "skipped": 0, "started": today}
    pos: dict = st["positions"]

    # exits first — trail closed it, probe closes same day at latest px
    closed = []
    for t in list(pos):
        if t not in signals:
            px, _ = last_close(t)
            p = pos.pop(t)
            px = px or p["entry_px"]      # unpriceable -> flat exit
            st["cash"] += p["units"] * px
            closed.append((t, px))
            st["n_trades"] += 1

    # entries — new trail signals, first-come by trail entry_date
    slot_thb = PROBE_BUDGET_THB / MAX_SLOTS
    cands = sorted(
        (t for t in signals if t not in pos),
        key=lambda t: (trail[VARIANT][t] or {}).get("entry_date") or "")
    entered = []
    for t in cands:
        if len(pos) >= MAX_SLOTS or st["cash"] < slot_thb:
            st["skipped"] += 1
            continue
        px, _ = last_close(t)
        if not px:
            continue
        cost = slot_thb * COST
        units = (slot_thb - cost) / px
        st["cash"] -= slot_thb
        pos[t] = {"entry_date": today, "entry_px": px,
                  "units": round(units, 4), "cost": round(cost, 2),
                  "trail_entry": (trail[VARIANT][t] or {})
                  .get("entry_date")}
        st["n_trades"] += 1
        entered.append((t, px))

    # mark equity: cash + open positions at latest closes
    open_val = 0.0
    marks = {}
    for t, p in pos.items():
        px, _ = last_close(t)
        if px:
            open_val += p["units"] * px
            marks[t] = round(px / p["entry_px"] - 1, 4)
    total_val = st["cash"] + open_val
    st["eq"] = round(total_val / PROBE_BUDGET_THB, 6)
    STATE.write_text(json.dumps(st, indent=1))

    row = {"date": today, "n_signals": len(signals), "n_pos": len(pos),
           "cash": round(st["cash"], 2), "open_val": round(open_val, 2),
           "eq": st["eq"], "n_trades": st["n_trades"],
           "skipped": st["skipped"],
           "entered": ";".join(f"{t}@{p:.2f}" for t, p in entered),
           "closed": ";".join(f"{t}@{p:.2f}" for t, p in closed)}
    hdr = not LEDGER.exists()
    with LEDGER.open("a") as f:
        if hdr:
            f.write(",".join(row) + "\n")
        f.write(",".join(str(row[k]) for k in row) + "\n")

    top = sorted(marks.items(), key=lambda kv: -kv[1])[:3]
    print(f"set_trail_probe {today}: {VARIANT} signals={len(signals)} "
          f"pos={len(pos)} eq={st['eq']:.4f} cash={st['cash']:.0f} "
          f"trades={st['n_trades']} skipped={st['skipped']}"
          + (f" | ENTER {row['entered']}" if entered else "")
          + (f" | EXIT {row['closed']}" if closed else "")
          + (f" | top {top}" if top else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
