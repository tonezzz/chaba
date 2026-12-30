from __future__ import annotations

import sys
from pathlib import Path

_EVAL_ROOT = Path(__file__).resolve().parents[1]
if str(_EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(_EVAL_ROOT))
from ._common import PLAN_CADENCE_WHEN, _open_positions, _plan


def plan_declared(defn, strat_state, regime, folded):
    """Generic rule-plan builder (card
    trading-tg-report-trendline-integration, V1): a registry strategy
    that declares plan:{cadence,gate_inputs,entry_text,exit_text,
    review_note} gets a mechanical daily plan with zero new Python —
    the trendline Gods (OPS-2660 T1-T4) ride this path. Rendered
    monitor-only by design: the declared rule is the contract, but
    live flat/armed state still needs a per-strategy signal adapter
    before the plan can say more than 'monitor'."""
    sid = defn["id"]
    spec = defn.get("plan") or {}
    cadence = str(spec.get("cadence") or "unspecified")
    gates = [str(g) for g in (spec.get("gate_inputs") or [])]
    entry = spec.get("entry_text") or "n/a"
    exit_ = spec.get("exit_text") or "n/a"
    review = spec.get("review_note") or ""
    notes = []
    if gates:
        notes.append("gate inputs: " + "; ".join(gates))
    if review:
        notes.append(review)
    return _plan(
        sid, defn,
        "monitor — declared rule plan (no live signal adapter)",
        PLAN_CADENCE_WHEN.get(cadence, f"cadence: {cadence}"),
        f"entry when {entry}",
        exit_,
        {"declared_cadence": cadence, "gate_inputs": gates},
        _open_positions(folded, sid),
        notes)
