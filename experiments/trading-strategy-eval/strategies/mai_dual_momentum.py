from __future__ import annotations

import sys
from pathlib import Path

_EVAL_ROOT = Path(__file__).resolve().parents[1]
if str(_EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(_EVAL_ROOT))
from looplib.util import _pct
from ._common import _open_positions, _plan


def plan_mai_dual_momentum(defn, strat_state, regime, folded):
    sid = defn["id"]
    mai = regime.get("mai") or {}
    pos = (strat_state or {}).get("pos") or "FLAT"
    cond = {"mom6m_mai": mai.get("mom6m"),
            "mom6m_usdthb": mai.get("thb_mom6m"),
            "px_vs_sma200": mai.get("dist_sma200")}
    entry_armed = (mai.get("mom6m") or -1) > 0 and \
        (mai.get("thb_mom6m") or 1) < 0
    if pos == "LONG":
        return _plan(
            sid, defn,
            "hold MAI long (paper/advisory — no executable proxy yet)",
            "evaluated at each close; exit effective next session",
            f"dual-momentum entry fired earlier; MAI {mai.get('px')} "
            f"vs SMA200 {mai.get('sma200')} "
            f"({_pct(mai.get('dist_sma200'))})",
            f"MAI close < SMA200 ({mai.get('sma200')}) -> exit",
            cond, _open_positions(folded, sid),
            ["signal-quality only; proxy study found no adequate "
             "tradable instrument (executable_proxy verdict)"],
            bridge={"instrument": "MAI", "side": "long",
                    "exit_rule": "px<sma200",
                    "fill": "next-session first 1h-bar open"})
    armed = "ENTRY CONDITION MET — go-long signal expected" \
        if entry_armed else \
        f"entry needs mom6m(MAI)>0 AND mom6m(USDTHB)<0 — now " \
        f"{_pct(mai.get('mom6m'))} / {_pct(mai.get('thb_mom6m'))}"
    return _plan(
        sid, defn, "stay flat", "evaluated at each close",
        armed, "n/a while flat — the dual-momentum entry IS the trigger",
        cond, _open_positions(folded, sid))
