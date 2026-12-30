from __future__ import annotations

import sys
from pathlib import Path

_EVAL_ROOT = Path(__file__).resolve().parents[1]
if str(_EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(_EVAL_ROOT))
import pandas as pd
from .util import ACTIVE_STATUSES


def active_strategies(registry: dict) -> list[dict]:
    return [s for s in registry.get("strategies", [])
            if s.get("status") in ACTIVE_STATUSES]


def sector_ledger_tail() -> dict | None:
    """Last row of the sector-mom12 mark-only ledger (~/set-eval/paper)
    for current gate/groups context — never recomputes the ledger."""
    p = Path.home() / "set-eval" / "paper" / \
        "ledger_sector_sector-mom12_mom12_regime6m.csv"
    if not p.exists():
        return None
    try:
        df = pd.read_csv(p)
        r = df.iloc[-1]
        return {"date": str(r.get("date")),
                "earn_month": str(r.get("earn_month")),
                "regime_up": int(r.get("regime_up") or 0),
                "invested": int(r.get("invested") or 0),
                "groups": str(r.get("groups") or "")}
    except Exception:
        return None
