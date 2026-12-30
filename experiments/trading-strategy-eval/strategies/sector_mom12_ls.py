from __future__ import annotations

import sys
from pathlib import Path

_EVAL_ROOT = Path(__file__).resolve().parents[1]
if str(_EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(_EVAL_ROOT))
from looplib.util import _pct
from ._common import _open_positions, _plan, _set_regime_up


def plan_regime_gated_monthly(defn, strat_state, regime, folded):
    """sector-mom12-ls — candidate LS variant, same regime gate."""
    sid = defn["id"]
    up = _set_regime_up(regime)
    reg6 = (regime.get("set") or {}).get("regime6m")
    gate = "UP" if up else "DOWN" if up is False else "?"
    return _plan(
        sid, defn,
        "monitor only — dollar-neutral LS variant; mark-only v2 ledger "
        "wired 2026-12-18 (set-sector-paper job, ledger_ls_*_lsv2.csv), "
        "forward OOS accumulating",
        "monthly, alongside sector-mom12",
        f"SET trailing-6m {_pct(reg6)} -> gate {gate}",
        "same regime6m gate as sector-mom12",
        {"set_regime6m": reg6}, _open_positions(folded, sid),
        ["v2 rules: cover-on-demotion + real SBL borrow + CA-exclusion; "
         "Sharpe ~par with LO in-sample (0.53 vs 0.55), maxDD better"])
