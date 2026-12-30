from __future__ import annotations

import sys
from pathlib import Path

_EVAL_ROOT = Path(__file__).resolve().parents[1]
if str(_EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(_EVAL_ROOT))
import shadow_alerts as sa  # noqa: E402
from .intraday import _intraday_close


def eod_marks_for_positions(records: list[dict], data_dir: Path) -> dict:
    """EOD-panel marks {(sid,ticker): close} for open positions — cheap
    per-file reads (set100_stocks/<T>.csv, set50 fallback, mai.csv for
    MAI), no full panel load."""
    folded = sa._fold_journal(records)
    data_dir = Path(data_dir)
    marks = {}
    for r in folded:
        if r.get("status") != "open":
            continue
        sid, tk = r.get("strategy_id"), r.get("ticker")
        if not sid or not tk:
            continue
        px = sa.eod_mark(data_dir, tk)
        if px is not None:
            marks[(sid, tk)] = px
    return marks


def collect_marks(state_dir: Path, records: list[dict], data_dir: Path,
                  day: str) -> tuple[dict, list[dict]]:
    """Mark every open journal position. Source priority:
    set_intraday today-bar -> EOD last close -> stored mark -> unmarked.
    Returns (marks {(sid,ticker): px}, mark_records for marks.jsonl)."""
    folded = sa._fold_journal(records)
    intraday_dir = Path(data_dir) / "set_intraday"
    stored = sa.marks_latest(state_dir)
    marks: dict = {}
    mark_records: list[dict] = []
    for r in folded:
        if r.get("status") != "open":
            continue
        sid, tk = r.get("strategy_id"), r.get("ticker")
        if not sid or not tk:
            continue
        rec = {"date": day, "strategy_id": sid, "ticker": tk}
        px, src = _intraday_close(intraday_dir, tk, day)
        if px is None:
            px = sa.eod_mark(Path(data_dir), tk)
            src = "eod" if px is not None else None
        if px is None:
            st = stored.get((sid, tk))
            if st and st.get("close") is not None:
                px = float(st["close"])
                src = "stored:" + str(st.get("source"))
        rec["source"] = src or "unmarked"
        rec["close"] = px
        if px is not None:
            marks[(sid, tk)] = px
        mark_records.append(rec)
    return marks, mark_records
