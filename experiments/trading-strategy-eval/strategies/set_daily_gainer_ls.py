from __future__ import annotations

import sys
from pathlib import Path

_EVAL_ROOT = Path(__file__).resolve().parents[1]
if str(_EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(_EVAL_ROOT))
from looplib.util import _pct
from ._common import _open_positions, _plan


def plan_regime_gated_daily(defn, strat_state, regime, folded):
    """set-daily-gainer-ls — candidate, gate = SET trailing-126d > 0."""
    sid = defn["id"]
    mom6 = (regime.get("set") or {}).get("mom6_126d")
    up = None if mom6 is None else bool(mom6 > 0)
    if up is True:
        what = ("armed — scan for >=+3% daily gainers each close "
                "(1-day hold only)")
        why = f"SET mom6 {_pct(mom6)} -> regime gate UP"
    elif up is False:
        what = "flat — regime gate down"
        why = f"SET mom6 {_pct(mom6)} -> regime gate DOWN"
    else:
        what, why = "gate state unknown — SET series missing", "n/a"
    return _plan(
        sid, defn, what, "each close while gate is up",
        why, "SET trailing-126d <= 0 -> flat",
        {"set_mom6_126d": mom6}, _open_positions(folded, sid),
        ["candidate — no live paper ledger; short-leg borrow "
         "feasibility unproven"])
