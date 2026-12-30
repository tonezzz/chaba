from __future__ import annotations

import sys
from pathlib import Path

_EVAL_ROOT = Path(__file__).resolve().parents[1]
if str(_EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(_EVAL_ROOT))
from ._common import _open_positions, _plan


def plan_vi_quality_value(defn, strat_state, regime, folded):
    sid = defn["id"]
    return _plan(
        sid, defn,
        "no daily action — quarterly selector, not a timing trigger",
        "next quarterly refresh in the 2026-12-31 quarter-end window",
        "selection input (score>=60 & price<=0.77*IV); forward OOS "
        "accumulating via vi-paper ledger since 2026-12-13",
        "kill criteria: 2 consecutive refreshes trailing bench, or "
        "score-vs-forward Spearman <= 0 for 2+ refreshes",
        {}, _open_positions(folded, sid),
        ["TH paper book v1abs; PIT rescore bounds survivorship bias"])
