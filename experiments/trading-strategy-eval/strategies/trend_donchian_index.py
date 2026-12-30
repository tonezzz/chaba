from __future__ import annotations

import sys
from pathlib import Path

_EVAL_ROOT = Path(__file__).resolve().parents[1]
if str(_EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(_EVAL_ROOT))
import shadow_alerts as sa  # noqa: E402
from ._common import PLAN_CADENCE_WHEN, _open_positions, _plan


def _donchian_ticker(leg: str) -> str:
    return sa.DONCHIAN_LEG_TICKER.get(leg, leg)


def _donchian_leg_snapshot(s: dict) -> dict:
    """Compact per-leg conditioner snapshot for plan journal detail —
    never the heavy trades list."""
    lt = s.get("last_trade") or {}
    return {"state": s.get("state"), "cell": s.get("cell"),
            "close": s.get("close"), "as_of": s.get("as_of"),
            "entry_trigger": s.get("entry_trigger"),
            "exit_trigger": s.get("exit_trigger"),
            "dist_to_channel": s.get("dist_to_channel"),
            "entry_date": s.get("entry_date"),
            "last_trade": ({"date": lt.get("date"),
                            "side": lt.get("side"),
                            "px": lt.get("px")} if lt else None)}


def plan_trend_donchian_index(defn, strat_state, regime, folded):
    """trend-donchian-index (T4) — first trendline God with a live
    signal adapter (card trading-trendline-live-signal-adapters).

    State comes from regime_inputs' frozen-engine snapshot
    (sa.donchian_index_signal — trendline_eval.donchian_position
    verbatim, full-history state machine, causal indicators). A leg
    'transition' is self-dating: the engine's last trade landed on the
    last evaluated close, so no dependence on shadow-alerts state."""
    sid = defn["id"]
    sig = regime.get("donchian_index") or {}
    legs = {leg: s for leg, s in sig.items()
            if isinstance(s, dict) and s.get("state") in ("flat", "long")}
    if not legs:
        return _plan(
            sid, defn,
            "monitor — Donchian signal unavailable (index CSVs missing)",
            "n/a", "signal inputs missing", "n/a", {},
            _open_positions(folded, sid),
            ["check data dir has set50.csv/set100.csv/mai.csv"])

    long_legs = [l for l, s in legs.items() if s["state"] == "long"]

    def _fresh(leg, side):
        lt = legs[leg].get("last_trade") or {}
        return lt.get("side") == side and lt.get("date") == \
            legs[leg].get("as_of")

    entered = [l for l in long_legs if _fresh(l, "BUY")]
    exited = [l for l, s in legs.items()
              if s["state"] == "flat" and _fresh(l, "SELL")]

    parts = []
    for l in entered:
        s = legs[l]
        parts.append(
            f"ENTER — {_donchian_ticker(l)} close {s.get('close')} > "
            f"prior {s.get('entry_n')}-day high {s.get('entry_trigger')}")
    for l in exited:
        s = legs[l]
        parts.append(
            f"EXIT — {_donchian_ticker(l)} close {s.get('close')} < "
            f"prior {s.get('exit_m')}-day low {s.get('exit_trigger')}")
    holding = [l for l in long_legs if l not in entered]
    if holding:
        parts.append(
            "LONG " + "+".join(_donchian_ticker(l) for l in holding)
            + " — hold; 20d-low exits armed")
    if not parts:
        parts.append("flat — monitor")
    elif not long_legs:
        parts.append("all legs flat — monitor")
    what = "; ".join(parts)

    why_parts = []
    for l, s in legs.items():
        tk = _donchian_ticker(l)
        if s["state"] == "long":
            why_parts.append(
                f"{tk} long since {s.get('entry_date') or '?'}; close "
                f"{s.get('close')} vs 20d-low exit "
                f"{s.get('exit_trigger')}")
        else:
            why_parts.append(
                f"{tk} flat; close {s.get('close')} vs 120d-high entry "
                f"{s.get('entry_trigger')}")
    why = "; ".join(why_parts)

    if long_legs:
        invalidation = "; ".join(
            f"{_donchian_ticker(l)} close < prior 20d low "
            f"{legs[l].get('exit_trigger')} -> flat"
            for l in long_legs)
    else:
        invalidation = ("n/a while all legs flat — the Donchian "
                        "breakout IS the trigger")

    cond = {"donchian_legs": {l: _donchian_leg_snapshot(s)
                              for l, s in legs.items()}}
    return _plan(
        sid, defn, what, PLAN_CADENCE_WHEN["daily-close"], why,
        invalidation, cond, _open_positions(folded, sid),
        ["index legs are price-return signal-quality/benchmark "
         "expressions — not independently tradable (registry)",
         "canonical live cell n120-donchian-low-20 on all 3 legs; "
         "scored grid n{55,120} x {low10,low20,atr3} stays in the "
         "registry — this adapter is visibility, not a scored claim",
         "forward holdout 2026-12-19 -> 2027-06-30 accrues by "
         "retrospective re-score",
         "no plan-bridge: index legs untradable + exit level is a "
         "trailing channel, not a fixed rule"])
