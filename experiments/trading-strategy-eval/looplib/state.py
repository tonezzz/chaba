from __future__ import annotations

import sys
from pathlib import Path

_EVAL_ROOT = Path(__file__).resolve().parents[1]
if str(_EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(_EVAL_ROOT))
import json
from .util import _now_iso


LOOP_STATE_SCHEMA = "trading-daily-loop-state/v1"


# --- loop state -----------------------------------------------------------------

def load_loop_state(state_dir: Path) -> dict:
    p = state_dir / "loop_state.json"
    if p.exists():
        try:
            st = json.loads(p.read_text())
            if st.get("schema") == LOOP_STATE_SCHEMA:
                return st
        except (OSError, ValueError):
            pass
    return {"schema": LOOP_STATE_SCHEMA, "created_at": _now_iso(),
            "briefs": {}, "reconciles": {}}


def save_loop_state(state_dir: Path, st: dict) -> None:
    state_dir.mkdir(parents=True, exist_ok=True)
    tmp = state_dir / "loop_state.json.tmp"
    tmp.write_text(json.dumps(st, indent=2, ensure_ascii=False) + "\n")
    tmp.replace(state_dir / "loop_state.json")
