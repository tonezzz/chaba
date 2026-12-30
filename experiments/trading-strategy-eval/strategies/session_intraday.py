from __future__ import annotations

import sys
from pathlib import Path

_EVAL_ROOT = Path(__file__).resolve().parents[1]
if str(_EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(_EVAL_ROOT))
from ._common import _open_positions, _plan


def plan_session_intraday(defn, strat_state, regime, folded):
    sid = defn["id"]
    return _plan(
        sid, defn,
        "no live book — research candidate (H0 intraday)",
        "intraday windows; Phase-2 tracking lane",
        "eval1 2026-12-15: no setup survived the 30bp RT bar; only "
        "CAND-1 breadth-conditioned pm tilt remains a watch sub-signal",
        "n/a — discovery pass, forward re-run ~2027-01 is the OOS "
        "arbiter",
        {}, _open_positions(folded, sid),
        ["set_intraday archive accumulating 5m/15m/1h forward"])
