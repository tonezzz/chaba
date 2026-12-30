"""ledger.py — append-only trading state/journal/marks IO.

Verbatim extraction of the state helpers from
experiments/trading-strategy-eval/shadow_alerts.py (card OPS-3707).
These are the ONLY sanctioned readers/writers of the loop's JSON
state — daily_loop.py, shadow_alerts.py and future tracks import
from here instead of re-implementing.

State dir is caller-supplied (live: ~/set-eval/shadow-alerts on
tony-dell — outside the repo, see card comms).
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

STATE_SCHEMA = "trading-shadow-alerts-state/v1"
JOURNAL_SCHEMA = "trading-opportunity-journal/v1"
MARKS_SCHEMA = "trading-daily-marks/v1"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_state(state_dir: Path, schema: str = STATE_SCHEMA) -> dict:
    p = state_dir / "state.json"
    if p.exists():
        try:
            st = json.loads(p.read_text())
            if st.get("schema") == schema:
                return st
        except (OSError, ValueError):
            pass
    return {"schema": schema, "created_at": now_iso(),
            "strategies": {}, "wiki_journal": {}}


def save_state(state_dir: Path, st: dict) -> None:
    state_dir.mkdir(parents=True, exist_ok=True)
    tmp = state_dir / "state.json.tmp"
    tmp.write_text(json.dumps(st, indent=2, ensure_ascii=False) + "\n")
    tmp.replace(state_dir / "state.json")


def journal_append(state_dir: Path, rec: dict) -> None:
    state_dir.mkdir(parents=True, exist_ok=True)
    with open(state_dir / "journal.jsonl", "a") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def journal_read(state_dir: Path) -> list[dict]:
    p = state_dir / "journal.jsonl"
    if not p.exists():
        return []
    out = []
    for ln in p.read_text().splitlines():
        ln = ln.strip()
        if ln:
            try:
                out.append(json.loads(ln))
            except ValueError:
                continue
    return out


def journal_read_since(state_dir: Path, date: str) -> list[dict]:
    """Records whose serialized form mentions `date` (YYYY-MM-DD) —
    cheap filter used by verify/report paths."""
    p = state_dir / "journal.jsonl"
    out = []
    if not p.exists():
        return out
    for ln in p.read_text().splitlines():
        if date not in ln:
            continue
        try:
            out.append(json.loads(ln))
        except ValueError:
            continue
    return out


# --- daily marks (written by daily_loop.py reconcile; read here so the
# wiki 'last' column never regresses to yesterday's EOD after an
# intraday-sourced mark landed) -----------------------------------------

def marks_append(state_dir: Path, marks: list[dict],
                 schema: str = MARKS_SCHEMA) -> None:
    if not marks:
        return
    state_dir.mkdir(parents=True, exist_ok=True)
    with open(state_dir / "marks.jsonl", "a") as f:
        for m in marks:
            f.write(json.dumps({"schema": schema, **m},
                               ensure_ascii=False) + "\n")


def marks_latest(state_dir: Path) -> dict:
    """{(strategy_id, ticker): record} — latest dated mark wins;
    unmarked (close=None) records never shadow a real mark."""
    p = state_dir / "marks.jsonl"
    out = {}
    if not p.exists():
        return out
    for ln in p.read_text().splitlines():
        ln = ln.strip()
        if not ln:
            continue
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        if r.get("close") is None:
            continue
        key = (r.get("strategy_id"), r.get("ticker"))
        if key[0] is None or key[1] is None:
            continue
        cur = out.get(key)
        if cur is None or str(r.get("date")) >= str(cur.get("date")):
            out[key] = r
    return out
