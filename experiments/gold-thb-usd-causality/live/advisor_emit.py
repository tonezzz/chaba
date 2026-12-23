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
import macro_ctx  # noqa: E402
import trail_overlay as to  # noqa: E402
# set_trail_overlay imported lazily in main() — it pulls
# set_screen_backtest which imports advisor_emit (cycle otherwise)

THEORY_GOLD = "gold-jump-hazard-regime"
THEORY_SET = "set-buy-zone-ladder"
PRODUCER = "advisor_emit.py"

# v2 shadow candidates (BEN-2588 queue): same regime_action thresholds,
# different rung geometry / leg scope / level-free scoring. All emit
# live + backtest — the benchmark decides which survive.
THEORY_GOLD_WIDE = "gold-jump-hazard-regime-wide"
THEORY_GOLD_THB = "gold-jump-hazard-regime-thb"
THEORY_GOLD_FLAT = "gold-jump-hazard-regime-flat"
# v3 bear-gated candidates (BEN-2588): ACCUMULATE suppressed when the
# cold-grind bear_comp score is hot — jh_bear_score showed bear<0.5 is
# the accumulate sweet spot on BOTH legs (USD fwd63 +3.3%, THB +3.1%)
# while bear>=0.8 days bleed (THB >=0.9 fwd21 -0.49%). bear_max=None
# passes; bear NaN passes (no score -> no veto).
THEORY_GOLD_BEARVETO = "gold-jump-hazard-regime-bearveto"
THEORY_GOLD_BEARGATE = "gold-jump-hazard-regime-beargate"
# v4 ext-gated candidate (BEN-2588): evt saturation pins ensx=1.0 in the
# current era -> COLD_ENSX unreachable -> ACCUMULATE is dead code live.
# score_ext is the discriminating component (today ext~0.03 while
# ensx=1.00); gate cold on ext<0.5 instead (~44% of history fires).
THEORY_GOLD_EXTGATE = "gold-jump-hazard-regime-extgate"
# v5 ext-gated + bear-vetoed (BEN-2588): extgate backtest showed THB
# +38.6bp @21d but it accumulates into deep-bear days bearveto proved
# bleed (THB >=0.9 fwd21 -0.49%). Combo tests whether bear-conditioning
# adds edge on top of the ext gate.
THEORY_GOLD_EXTGATE_BV = "gold-jump-hazard-regime-extgate-bearveto"
# v6 gdx-gated candidate (OPS-0121): on extgate ACCUMULATE days,
# GDX/XAU ratio position vs own 200d splits fwd21 by ~220bp —
# miners-cheap (rpos<0) +60..+80bp, miners-rich (rpos>=0) -110bp.
# Gate: ACCUMULATE only when the miner ratio is NOT rich.
THEORY_GOLD_EXTGATE_GDX = "gold-jump-hazard-regime-extgate-gdxgate"
THEORY_DR80 = "dr80-buy-zone-ladder"
BEAR_VETO_MAX = 0.9    # veto only deep-bear days
BEAR_GATE_MAX = 0.5    # accumulate ONLY when bear-comp is cold
GDX_GATE_MAX = 0.0     # accumulate only when GDX/XAU pos < this

# regime thresholds — pre-registered in theories.json spec_version
HOT_EXT_ENSX = 0.9
HOT_EXT_EXT = 0.9
COLD_ENSX = 0.5

# rung ladders — offsets in PERCENT (0.4 = +0.4%), parity with
# gold_tg_report SELL_OFFSETS/BUY_OFFSETS and pulse LADDER_BIDS
GOLD_SELL_RUNGS = [(0.4, 1 / 3), (0.8, 1 / 3), (1.2, 1 / 3)]
GOLD_BUY_RUNGS = [(0.0, 0.4), (-0.4, 0.3), (-0.8, 0.3)]
# v2-A wide: ~2.5x spacing — tests whether rung WIDTH was the failure
GOLD_SELL_RUNGS_W = [(1.0, 1 / 3), (2.0, 1 / 3), (3.0, 1 / 3)]
GOLD_BUY_RUNGS_W = [(0.0, 0.4), (-1.0, 0.3), (-2.0, 0.3)]
SET_BID_RUNGS = [(-3.0, 1 / 3), (-6.0, 1 / 3), (-9.0, 1 / 3)]

GOLD_LEGS = [  # (hazard csv, asset, leg label)
    ("jump_hazard_abs2.csv", "XAU_USD", "usd"),
    ("jump_hazard_thb_abs2.csv", "XAU_THB_BG", "thb"),
]

# (theory_id, allowed leg labels or None=all, buy rungs, sell rungs,
#  emit_levels, bear_max, cold_mode, gdx_max) — v1 champion + shadow
#  candidates. bear_max gates ACCUMULATE: bear_comp >= bear_max ->
#  HOLD/cold_bear. cold_mode picks the ACCUMULATE gate score: "ensx"
#  (champion spec) or "ext" (extgate — survives evt saturation).
#  gdx_max gates ACCUMULATE on miner leverage: GDX/XAU 200d-position
#  >= gdx_max -> HOLD/gdx_rich (None = no gate).
GOLD_VARIANTS = [
    (THEORY_GOLD, None, GOLD_BUY_RUNGS, GOLD_SELL_RUNGS, True, None,
     "ensx", None),
    (THEORY_GOLD_WIDE, None, GOLD_BUY_RUNGS_W, GOLD_SELL_RUNGS_W,
     True, None, "ensx", None),
    (THEORY_GOLD_THB, ("thb",), GOLD_BUY_RUNGS, GOLD_SELL_RUNGS,
     True, None, "ensx", None),
    (THEORY_GOLD_FLAT, None, None, None, False, None, "ensx", None),
    (THEORY_GOLD_BEARVETO, None, GOLD_BUY_RUNGS, GOLD_SELL_RUNGS,
     True, BEAR_VETO_MAX, "ensx", None),
    (THEORY_GOLD_BEARGATE, None, GOLD_BUY_RUNGS, GOLD_SELL_RUNGS,
     True, BEAR_GATE_MAX, "ensx", None),
    (THEORY_GOLD_EXTGATE, None, GOLD_BUY_RUNGS, GOLD_SELL_RUNGS,
     True, None, "ext", None),
    (THEORY_GOLD_EXTGATE_BV, None, GOLD_BUY_RUNGS, GOLD_SELL_RUNGS,
     True, BEAR_VETO_MAX, "ext", None),
    (THEORY_GOLD_EXTGATE_GDX, None, GOLD_BUY_RUNGS, GOLD_SELL_RUNGS,
     True, None, "ext", GDX_GATE_MAX),
]

STALE_DAYS = 3          # hazard CSV / screen older than this -> skip lane
SET_SCREEN_JSON = DATA / "set50_stock_screen.json"
DR80_SCREEN_JSON = DATA / "dr80_stock_screen.json"
SET_STATE = (Path.home() / "gold-eval" / "forecast"
             / "advisor_emit_state.json")
DR80_STATE = (Path.home() / "gold-eval" / "forecast"
              / "advisor_emit_dr80_state.json")
SET_REFRESH_D = 10      # re-emit cadence while a name stays in-zone


def _f(x):
    try:
        if x in (None, ""):
            return None
        v = float(x)
        return v if v == v else None
    except Exception:
        return None


def regime_action(row: dict, cold: str = "ensx") -> tuple[str, str]:
    """Latest hazard CSV row -> (action, regime_label).

    Shared with advisor_backtest.py — keep the rules identical so live
    predictions and the historical replay measure the same advisor.
    cold selects the ACCUMULATE gate score: "ensx" (spec_version
    2026-12-15.x champion) or "ext" (extgate variant — evt saturation
    pins ensx at 1.0, making the ensx cold gate unreachable live).
    """
    ensx = _f(row.get("score_ensx_h5"))
    ext = _f(row.get("score_ext_h5"))
    if ensx is None:
        return "HOLD", "no_data"
    if ensx >= HOT_EXT_ENSX and ext is not None and ext >= HOT_EXT_EXT:
        return "DISTRIBUTE", "hot_ext"
    cold_score = ensx if cold == "ensx" else ext
    if cold_score is not None and cold_score < COLD_ENSX:
        return "ACCUMULATE", "cold" if cold == "ensx" else "cold_ext"
    return "HOLD", "neutral"


def apply_bear_gate(action, regime, bear, bear_max):
    """Suppress ACCUMULATE when bear_comp >= bear_max (cold-grind
    downtrend — buying dips into a pinned bear loses on both legs).
    Shared live/backtest; bear=None or bear_max=None -> passthrough.
    Returns (action, regime)."""
    if (bear_max is not None and action == "ACCUMULATE"
            and bear is not None and bear >= bear_max):
        return "HOLD", f"cold_bear>={bear_max}"
    return action, regime


def apply_gdx_gate(action, regime, gdx_pos, gdx_max):
    """Suppress ACCUMULATE when GDX/XAU 200d-position >= gdx_max
    (miners rich vs gold — equity-beta-driven bid, fwd21 -110bp on
    accumulate days vs +60-80bp when cheap). Shared live/backtest;
    gdx_pos=None or gdx_max=None -> passthrough."""
    if (gdx_max is not None and action == "ACCUMULATE"
            and gdx_pos is not None and gdx_pos >= gdx_max):
        return "HOLD", f"gdx_rich>={gdx_max}"
    return action, regime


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
    # one hazard_tail read per leg, shared across variants; trail
    # overlay state rides along in each prediction's snapshot
    leg_rows = {}
    for fname, asset, leg in GOLD_LEGS:
        try:
            trail = to.leg_shadow(leg)
        except Exception:
            trail = {}
        leg_rows[leg] = (fname, asset, hazard_tail(fname), trail)
    try:
        gdx_pos = macro_ctx.gdx_ratio_pos()
    except Exception:
        gdx_pos = {}
    for theory, legs_ok, buy_r, sell_r, use_levels, bear_max, cold, \
            gdx_max in GOLD_VARIANTS:
        for fname, asset, leg in GOLD_LEGS:
            if legs_ok is not None and leg not in legs_ok:
                continue
            fname, asset, row, trail = leg_rows[leg]
            if not row:
                out.append(f"{theory}/{leg}: no hazard csv")
                continue
            hdate = (row.get("date") or "")[:10]
            try:
                age = (today - date.fromisoformat(hdate)).days
            except Exception:
                age = 99
            if age > STALE_DAYS:
                out.append(f"{theory}/{leg}: hazard stale ({hdate})")
                continue
            action, regime = regime_action(row, cold)
            bear = next((r.get("bear") for r in trail.values()
                         if r.get("bear") is not None), None)
            action, regime = apply_bear_gate(
                action, regime, bear, bear_max)
            action, regime = apply_gdx_gate(
                action, regime, gdx_pos.get(hdate), gdx_max)
            levels = None
            if use_levels:
                if action == "DISTRIBUTE":
                    levels = _levels(sell_r, "sell")
                elif action == "ACCUMULATE":
                    levels = _levels(buy_r, "buy")
            snap = {k: _f(row.get(k)) for k in
                    ("score_h5", "streak_h5", "score_evt_h5",
                     "score_ext_h5", "streak_ext_h5", "score_ensx_h5",
                     "streak_ensx_h5")}
            snap["hazard_date"] = hdate
            snap["bear"] = bear
            snap["gdx_pos"] = gdx_pos.get(hdate)
            if trail:
                snap["trail"] = {
                    v: {"pos": r["pos"], "state": r["state"],
                        "stop_below_pct": r.get("stop_below_pct")}
                    for v, r in trail.items()}
            rec = fl.record_prediction(
                theory_id=theory,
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
                dedupe_key=f"{theory}:{asset}:{today.isoformat()}",
            )
            pid = (rec or {}).get("prediction_id")
            out.append(f"{theory}/{leg}: {action} ({regime})"
                       + (f" [{pid}]" if pid else " [ledger write failed]"))
    return out


def _emit_buyzone(today: date, screen_json: Path, state_path: Path,
                  theory_id: str, variant_id: str,
                  asset_prefix: str) -> list[str]:
    """Shared buy-zone ladder emit — SET50 screen and DR80 screen are
    the same schema; only the paths/theory/asset prefix differ."""
    label = asset_prefix.rstrip(":")
    if not screen_json.exists():
        return [f"{label.lower()}: no screen json"]
    try:
        scr = json.loads(screen_json.read_text())
    except Exception as e:
        return [f"{label.lower()}: screen json unreadable ({e})"]
    sdate = str(scr.get("date") or "")[:10]
    try:
        age = (today - date.fromisoformat(sdate)).days
    except Exception:
        age = 99
    if age > STALE_DAYS:
        return [f"{label.lower()}: screen stale ({sdate})"]
    # entry+refresh semantics (BEN-2588): emit on BUY_ZONE entry, then
    # every SET_REFRESH_D days while it stays in-zone. A name parked in
    # zone for weeks is one idea, not 20 correlated predictions — the
    # benchmark needs independent events. State tracks last-seen zone +
    # zone_since per ticker so re-entries after exits re-fire.
    try:
        state = json.loads(state_path.read_text())
    except Exception:
        state = {}
    new_state = {}
    emitted = []
    stocks = scr.get("stocks") or []
    for s in stocks:
        t = s.get("t")
        zone = s.get("zone")
        if not t:
            continue
        st = state.get(t) or {}
        prev_zone = st.get("zone")
        zone_since = st.get("zone_since")
        if zone != prev_zone:
            zone_since = today.isoformat() if zone == "BUY_ZONE" \
                else zone_since
        last_emit = st.get("last_emit")
        in_bz = zone == "BUY_ZONE" and s.get("px")
        emit = False
        if in_bz:
            if prev_zone != "BUY_ZONE" or not last_emit:
                emit = True                     # fresh entry / state loss
            else:
                try:
                    emit = (today - date.fromisoformat(
                        last_emit)).days >= SET_REFRESH_D
                except Exception:
                    emit = True
        if emit:
            try:
                days_in = (today - date.fromisoformat(
                    zone_since)).days if zone_since else 0
            except Exception:
                days_in = 0
            asset = f"{asset_prefix}{t}"
            rec = fl.record_prediction(
                theory_id=theory_id,
                variant_id=variant_id,
                producer=PRODUCER,
                asset=asset,
                action="BUY",
                confidence_label="buy_zone",
                decision_timeframe="1d",
                horizons=["5d", "10d", "21d", "63d"],
                input_snapshot={
                    "ticker": t, "px": s.get("px"), "zone": zone,
                    "dist_sma": s.get("dist_sma"),
                    "idx_above": ((scr.get("index") or {})
                                  .get("above")),
                    "screen_date": sdate, "days_in_zone": days_in,
                },
                forecast_extra={
                    "levels": _levels(SET_BID_RUNGS, "buy"),
                    "screen_date": sdate,
                    "entry": prev_zone != "BUY_ZONE",
                },
                dedupe_key=f"{theory_id}:{asset}:{sdate}",
            )
            pid = (rec or {}).get("prediction_id")
            emitted.append(t if pid else f"{t}(write-fail)")
            last_emit = today.isoformat()
        new_state[t] = {"zone": zone, "zone_since": zone_since,
                        "last_emit": last_emit}
    try:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(json.dumps(new_state, indent=1))
    except Exception:
        pass
    out = [f"{label.lower()}: {len(emitted)} emitted "
           f"({len([s for s in stocks if s.get('zone') == 'BUY_ZONE'])} "
           f"in buy-zone, screen {sdate})"]
    if emitted:
        out.append("  " + ", ".join(emitted[:20]))
    return out


def emit_set(today: date) -> list[str]:
    return _emit_buyzone(today, SET_SCREEN_JSON, SET_STATE,
                         THEORY_SET, "advisor-emit-set50", "SET:")


def emit_dr80(today: date) -> list[str]:
    return _emit_buyzone(today, DR80_SCREEN_JSON, DR80_STATE,
                         THEORY_DR80, "advisor-emit-dr80", "DR80:")


def main() -> int:
    import set_trail_overlay as sto  # lazy: import cycle via
                                     # set_screen_backtest->advisor_emit
    today = datetime.now(ICT).date()
    lines = [f"advisor_emit {today}:"]
    lines += ["  " + x for x in emit_gold(today)]
    lines += ["  " + x for x in emit_set(today)]
    lines += ["  " + x for x in emit_dr80(today)]
    lines += ["  " + x for x in to.emit_lines()]
    lines += ["  " + x for x in sto.emit_lines()]
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
