#!/usr/bin/env python3
"""advisor_emit.py — daily advisor suggestion producer (BEN-2588).

Emits forecast-ledger predictions for the advisor benchmark loop
(theories gold-jump-hazard-regime + set-buy-zone-ladder). Suggestions
are concrete: price levels + size tranches, stored as offset_pct so
the resolver anchors them to each prediction's own start price — no
live px needed at emit time, and the same rules replay cleanly in
advisor_backtest.py.

Gold regime rules (per leg, latest jump_hazard_{,thb_}abs2.csv row):
  HOT_EXT: score_ensx_h5 >= 0.9 AND score_ext_h5 >= 0.9 -> DISTRIBUTE
           sell rungs at +0.4/+0.8/+1.2% (TG ladder SELL_OFFSETS parity,
           thirds of position)
  COLD:    score_ensx_h5 < 0.5 -> ACCUMULATE
           buy rungs at 0/-0.4/-0.8% (BUY_OFFSETS parity, clip weights
           0.4/0.3/0.3 of a 5 BG clip)
  else HOLD — still recorded: flat is a scored decision (opportunity
  cost vs buy&hold is exactly what the benchmark measures).

SET: names with zone=="BUY_ZONE" in set50_stock_screen.json -> BUY with
bid rungs at -3/-6/-9% (pulse LADDER_BIDS parity, equal thirds). Daily
re-emit while in zone is intentional — each day's px is a new
suggestion; dedupe_key on (theory, asset, screen_date) collapses
same-day reruns only.

VI books: no emit v1 — they carry their own paper ledgers/scoreboard.

Stale guards: skip an emit lane when its input is too old rather than
freeze yesterday's regime as today's advice.

Run:  .venv/bin/python live/advisor_emit.py   (from lab dir, daily)
"""
from __future__ import annotations

import csv
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parent
DATA = LAB / "data"
ICT = timezone(timedelta(hours=7))

sys.path.insert(0, str(HERE))
import forecast_ledger as fl  # noqa: E402

THEORY_GOLD = "gold-jump-hazard-regime"
THEORY_SET = "set-buy-zone-ladder"
PRODUCER = "advisor_emit.py"

# regime thresholds — pre-registered in theories.json spec_version
HOT_EXT_ENSX = 0.9
HOT_EXT_EXT = 0.9
COLD_ENSX = 0.5

# rung ladders — offsets in PERCENT (0.4 = +0.4%), parity with
# gold_tg_report SELL_OFFSETS/BUY_OFFSETS and pulse LADDER_BIDS
GOLD_SELL_RUNGS = [(0.4, 1 / 3), (0.8, 1 / 3), (1.2, 1 / 3)]
GOLD_BUY_RUNGS = [(0.0, 0.4), (-0.4, 0.3), (-0.8, 0.3)]
SET_BID_RUNGS = [(-3.0, 1 / 3), (-6.0, 1 / 3), (-9.0, 1 / 3)]

GOLD_LEGS = [  # (hazard csv, asset, leg label)
    ("jump_hazard_abs2.csv", "XAU_USD", "usd"),
    ("jump_hazard_thb_abs2.csv", "XAU_THB_BG", "thb"),
]

STALE_DAYS = 3          # hazard CSV / screen older than this -> skip lane
SET_SCREEN_JSON = DATA / "set50_stock_screen.json"


def _f(x):
    try:
        if x in (None, ""):
            return None
        v = float(x)
        return v if v == v else None
    except Exception:
        return None


def regime_action(row: dict) -> tuple[str, str]:
    """Latest hazard CSV row -> (action, regime_label).

    Shared with advisor_backtest.py — keep the rules identical so live
    predictions and the historical replay measure the same advisor.
    """
    ensx = _f(row.get("score_ensx_h5"))
    ext = _f(row.get("score_ext_h5"))
    if ensx is None:
        return "HOLD", "no_data"
    if ensx >= HOT_EXT_ENSX and ext is not None and ext >= HOT_EXT_EXT:
        return "DISTRIBUTE", "hot_ext"
    if ensx < COLD_ENSX:
        return "ACCUMULATE", "cold"
    return "HOLD", "neutral"


def _levels(rungs, side):
    return [{"side": side, "offset_pct": off, "label": f"rung{i + 1}",
             "weight": round(w, 4)} for i, (off, w) in enumerate(rungs)]


def hazard_tail(fname: str):
    p = DATA / fname
    if not p.exists():
        return None
    try:
        with p.open() as f:
            rows = list(csv.DictReader(f))
        return rows[-1] if rows else None
    except Exception:
        return None


def emit_gold(today: date) -> list[str]:
    out = []
    for fname, asset, leg in GOLD_LEGS:
        row = hazard_tail(fname)
        if not row:
            out.append(f"gold/{leg}: no hazard csv")
            continue
        hdate = (row.get("date") or "")[:10]
        try:
            age = (today - date.fromisoformat(hdate)).days
        except Exception:
            age = 99
        if age > STALE_DAYS:
            out.append(f"gold/{leg}: hazard stale ({hdate})")
            continue
        action, regime = regime_action(row)
        levels = None
        if action == "DISTRIBUTE":
            levels = _levels(GOLD_SELL_RUNGS, "sell")
        elif action == "ACCUMULATE":
            levels = _levels(GOLD_BUY_RUNGS, "buy")
        snap = {k: _f(row.get(k)) for k in
                ("score_h5", "streak_h5", "score_evt_h5", "score_ext_h5",
                 "streak_ext_h5", "score_ensx_h5", "streak_ensx_h5")}
        snap["hazard_date"] = hdate
        rec = fl.record_prediction(
            theory_id=THEORY_GOLD,
            variant_id=f"advisor-emit-{leg}",
            producer=PRODUCER,
            asset=asset,
            action=action,
            confidence_label=regime,
            decision_timeframe="1d",
            horizons=["1d", "3d", "5d", "10d", "21d"],
            input_snapshot=snap,
            forecast_extra={
                "regime": regime,
                "leg": leg,
                **({"levels": levels} if levels else {}),
            },
            dedupe_key=f"{THEORY_GOLD}:{asset}:{today.isoformat()}",
        )
        pid = (rec or {}).get("prediction_id")
        out.append(f"gold/{leg}: {action} ({regime})"
                   + (f" [{pid}]" if pid else " [ledger write failed]"))
    return out


def emit_set(today: date) -> list[str]:
    if not SET_SCREEN_JSON.exists():
        return ["set: no screen json"]
    try:
        scr = json.loads(SET_SCREEN_JSON.read_text())
    except Exception as e:
        return [f"set: screen json unreadable ({e})"]
    sdate = str(scr.get("date") or "")[:10]
    try:
        age = (today - date.fromisoformat(sdate)).days
    except Exception:
        age = 99
    if age > STALE_DAYS:
        return [f"set: screen stale ({sdate})"]
    picks = [s for s in (scr.get("stocks") or [])
             if s.get("zone") == "BUY_ZONE" and s.get("px")]
    out = [f"set: {len(picks)} buy-zone names (screen {sdate})"]
    for s in picks:
        t = s.get("t")
        if not t:
            continue
        rec = fl.record_prediction(
            theory_id=THEORY_SET,
            variant_id="advisor-emit-set50",
            producer=PRODUCER,
            asset=f"SET:{t}",
            action="BUY",
            confidence_label="buy_zone",
            decision_timeframe="1d",
            horizons=["5d", "10d", "21d", "63d"],
            input_snapshot={
                "ticker": t, "px": s.get("px"), "zone": s.get("zone"),
                "dist_sma": s.get("dist_sma"), "screen_date": sdate,
            },
            forecast_extra={
                "levels": _levels(SET_BID_RUNGS, "buy"),
                "screen_date": sdate,
            },
            dedupe_key=f"{THEORY_SET}:SET:{t}:{sdate}",
        )
        pid = (rec or {}).get("prediction_id")
        if not pid:
            out.append(f"  {t}: ledger write failed")
    return out


def main() -> int:
    today = datetime.now(ICT).date()
    lines = [f"advisor_emit {today}:"]
    lines += ["  " + x for x in emit_gold(today)]
    lines += ["  " + x for x in emit_set(today)]
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
