from __future__ import annotations

import sys
from pathlib import Path

_EVAL_ROOT = Path(__file__).resolve().parents[1]
if str(_EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(_EVAL_ROOT))
import shadow_alerts as sa  # noqa: E402
from .util import _now_iso


# --- journal records ----------------------------------------------------------------

def plan_record(plan: dict, day: str) -> dict:
    sid = plan["strategy_id"]
    return {
        "schema": sa.JOURNAL_SCHEMA,
        "journal_id": f"{sid}:plan:{day}:day",
        "strategy_id": sid, "god": plan["god"],
        "horizon": plan.get("horizon"),
        "kind": "plan", "as_of": day, "ticker": None,
        "action": "plan",
        "detail": {"plan_date": day, "what": plan["what"],
                   "when": plan["when"], "why": plan["why"],
                   "method": plan["method"],
                   "invalidation": plan["invalidation"],
                   "conditioners": plan["conditioners"],
                   "positions": plan["positions"],
                   "trigger": plan.get("trigger"),
                   "shadow_book": plan.get("shadow_book"),
                   "bridge": plan.get("bridge"),
                   "notes": plan["notes"]},
        "status": "planned", "outcome": None, "at": _now_iso(),
    }


def reconcile_record(day: str, marks_summary: dict, plan_checks: list,
                     closures: list, deviations: list,
                     scoreboard: dict, shadow: dict | None = None,
                     bridge_activity: dict | None = None) -> dict:
    return {
        "schema": sa.JOURNAL_SCHEMA,
        "journal_id": f"daily-loop:reconcile:{day}",
        "strategy_id": "daily-loop",
        "god": "Daily Trading Loop",
        "horizon": "H0-day",
        "kind": "reconcile", "as_of": day, "ticker": None,
        "action": "reconcile",
        "detail": {"reconcile_date": day,
                   "marks": marks_summary,
                   "plan_checks": plan_checks,
                   "closures": closures,
                   "deviations": deviations,
                   "scoreboard": scoreboard,
                   "shadow": shadow,
                   "bridge_activity": bridge_activity,
                   "scoreboard_as_of": day},
        "status": "closed", "outcome": None, "at": _now_iso(),
    }
