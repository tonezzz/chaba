from __future__ import annotations

import sys
from pathlib import Path

_EVAL_ROOT = Path(__file__).resolve().parents[1]
if str(_EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(_EVAL_ROOT))


# --- strategy plan builders ---------------------------------------------------------

def _open_positions(folded: list[dict], sid: str) -> list[str]:
    return [r.get("journal_id") for r in folded
            if r.get("strategy_id") == sid and r.get("status") == "open"
            and r.get("kind") in ("entry", "exit", "position")
            and r.get("journal_id")]


def _plan(sid, defn, what, when, why, invalidation, conditioners,
          positions, notes=None, bridge=None):
    return {"strategy_id": sid, "god": defn.get("name") or sid,
            "horizon": defn.get("primary_horizon"),
            "what": what, "when": when, "why": why,
            "method": sid, "invalidation": invalidation,
            "conditioners": conditioners, "positions": positions,
            "notes": notes or [], "bridge": bridge}


def _set_regime_up(regime) -> bool | None:
    v = (regime.get("set") or {}).get("regime6m")
    return None if v is None else bool(v > 0)


# Cadence -> plain 'when' text for registry-declared rule plans
# (plan:{cadence,gate_inputs,entry_text,exit_text,review_note}).
PLAN_CADENCE_WHEN = {
    "daily-close": "signal evaluated at each close; any transition "
                   "effective from the next session",
    "monthly": "evaluated at each month-end rebalance",
    "quarterly": "evaluated at each quarter-end refresh",
    "intraday": "evaluated on intraday windows (Phase-2 track lane)",
}


# --- plan -> paper bridge ---------------------------------------------------------

def _plan_is_flat(detail: dict) -> bool:
    w = str((detail or {}).get("what") or "").lower()
    return any(k in w for k in
               ("flat", "no daily", "monitor", "no live", "no action"))


# --- brief / reconcile text ---------------------------------------------------------

def _plan_is_passive(p) -> bool:
    w = p["what"].lower()
    return any(k in w for k in
               ("flat", "no daily", "monitor", "no live"))


def _plan_sort_key(p):
    return (1 if _plan_is_passive(p) else 0, p["god"])
