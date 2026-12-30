from __future__ import annotations

import sys
from pathlib import Path

_EVAL_ROOT = Path(__file__).resolve().parents[1]
if str(_EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(_EVAL_ROOT))
from looplib.util import _pct
from ._common import _open_positions, _plan, _set_regime_up


def plan_sector_mom12(defn, strat_state, regime, folded, ledger_tail):
    sid = defn["id"]
    # authoritative gate = last mark-only ledger row (produced by the
    # set-sector-paper job with the frozen convention); the recomputed
    # regime6m is context/fallback only.
    ledger_up = (ledger_tail or {}).get("regime_up")
    up = bool(ledger_up) if ledger_up is not None else _set_regime_up(regime)
    groups = (ledger_tail or {}).get("groups") or ""
    invested = (ledger_tail or {}).get("invested")
    led_date = (ledger_tail or {}).get("date")
    reg6 = (regime.get("set") or {}).get("regime6m")
    gate_src = f"ledger {led_date}" if ledger_up is not None else \
        "recomputed SET month-end marks"
    if up:
        what = (f"hold top-tercile sector book ({groups}) — mark-only, "
                "not a tradable instrument") if groups else \
            "hold top-tercile sector book — mark-only"
        why = f"regime gate UP per {gate_src} " \
              f"(SET trailing-6m {_pct(reg6)})"
    elif up is False:
        what = "flat — regime gate down"
        why = f"regime gate DOWN per {gate_src} " \
              f"(SET trailing-6m {_pct(reg6)})"
    else:
        what, why = "gate state unknown — SET series missing", "n/a"
    return _plan(
        sid, defn, what,
        "next rebalance 2026-12-31 month-end (if a trading day); gate "
        "re-checked at each month-end",
        why, "SET trailing-6m <= 0 at a month-end -> flat following month",
        {"set_regime6m": reg6, "ledger_invested": invested,
         "ledger_regime_up": ledger_up, "ledger_date": led_date},
        _open_positions(folded, sid),
        ["mark-only sector-level ledger; execution mapping undecided",
         "frozen holdout 2026-12-14 -> 2027-03-31"])
