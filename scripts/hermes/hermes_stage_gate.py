#!/usr/bin/env python3
"""Hermes executor lane stage/evidence gate (mirrors opencode S0-S5).

Tracks persistent stage state (stage.json), per-stage jobs_completed counters,
review windows, and an operator attestation escape for bounded/future classes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

STAGES = ("S0", "S1", "S2", "S3", "S4", "S5")

# Promotion requirements to enter each stage from the previous stage.
STAGE_GATES: dict[str, dict[str, Any]] = {
    "S0": {"min_jobs": 0, "min_hours": 0, "desc": "Shadow / frozen corpus replay"},
    "S1": {"min_jobs": 10, "min_hours": 0, "desc": "Live canary (single host)"},
    "S2": {"min_jobs": 1, "min_hours": 24, "desc": "Bounded classes live (summary, structured_extract)"},
    "S3": {"min_jobs": 10, "min_hours": 48, "desc": "Multi-host expansion (con01, tony-omen)"},
    "S4": {"min_jobs": 25, "min_hours": 72, "desc": "Scoped repo-write tasks"},
    "S5": {"min_jobs": 50, "min_hours": 168, "desc": "Branch/code tasks (worktree-only)"},
}

# Minimum stage required per task_class.
TASK_CLASS_MIN_STAGE: dict[str, str] = {
    "lesson_polish": "S0",
    "summary": "S2",
    "structured_extract": "S2",
}


def default_state_path() -> Path:
    env = os.environ.get("HERMES_STAGE_STATE_PATH", "").strip()
    if env:
        return Path(env)
    return Path.home() / ".local" / "state" / "hermes-lane" / "stage.json"


def _now_iso(now: datetime | None = None) -> str:
    dt = now or datetime.now(timezone.utc)
    return dt.isoformat()


def _parse_iso(ts: str) -> datetime:
    return datetime.fromisoformat(ts)


def initial_state(now: datetime | None = None) -> dict[str, Any]:
    ts = _now_iso(now)
    return {
        "current_stage": "S0",
        "jobs_completed": {},
        "review_windows": {
            "S0": {"opened_at": ts},
        },
        "history": [
            {"at": ts, "from": None, "to": "S0", "reason": "lane initialised at S0"}
        ],
    }


def load_stage_state(path: Path | None = None) -> dict[str, Any]:
    p = path or default_state_path()
    if not p.exists():
        return initial_state()
    with p.open("r", encoding="utf-8") as f:
        data = json.load(f)
    data.setdefault("current_stage", "S0")
    data.setdefault("jobs_completed", {})
    data.setdefault("review_windows", {})
    data.setdefault("history", [])
    return data


def save_stage_state(state: dict[str, Any], path: Path | None = None) -> Path:
    p = path or default_state_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, sort_keys=True)
        f.write("\n")
    tmp.replace(p)
    return p


def record_job_completed(
    path: Path | None = None,
    stage: str | None = None,
    task_class: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    p = path or default_state_path()
    st = load_stage_state(p)
    cur = stage or st.get("current_stage", "S0")
    if cur not in STAGES:
        raise ValueError(f"Unknown stage: {cur}")
    jc = st.setdefault("jobs_completed", {})
    jc[cur] = int(jc.get(cur, 0)) + 1
    st["last_job_at"] = _now_iso(now)
    if task_class:
        st["last_task_class"] = task_class
    save_stage_state(st, p)
    return st


def can_promote(
    state: dict[str, Any],
    target_stage: str,
    now: datetime | None = None,
) -> tuple[bool, str]:
    if target_stage not in STAGES:
        return False, f"unknown target stage {target_stage!r}"
    cur = state.get("current_stage", "S0")
    cur_idx = STAGES.index(cur)
    tgt_idx = STAGES.index(target_stage)
    if tgt_idx <= cur_idx:
        return False, f"target {target_stage} is not ahead of current {cur}"
    if tgt_idx != cur_idx + 1:
        return False, f"cannot skip stages ({cur} -> {target_stage})"

    gate = STAGE_GATES[target_stage]
    done = int((state.get("jobs_completed") or {}).get(cur, 0))
    min_jobs = int(gate["min_jobs"])
    if done < min_jobs:
        return False, f"jobs_completed[{cur}]={done} < required {min_jobs}"

    min_hours = float(gate["min_hours"])
    if min_hours > 0:
        rw = (state.get("review_windows") or {}).get(cur) or {}
        opened_at = rw.get("opened_at")
        if not opened_at:
            return False, f"missing review_window opened_at for {cur}"
        dt_now = now or datetime.now(timezone.utc)
        elapsed_h = (dt_now - _parse_iso(opened_at)).total_seconds() / 3600.0
        if elapsed_h < min_hours:
            return (
                False,
                f"review window for {cur} elapsed {elapsed_h:.1f}h < required {min_hours:.1f}h",
            )

    return True, "ok"


def _attestation_sha256(attestation_path: Path) -> str:
    h = hashlib.sha256()
    with attestation_path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def promote_stage(
    path: Path | None,
    target_stage: str,
    reason: str,
    operator: str | None = None,
    attestation_path: Path | None = None,
    force_attest: bool = False,
    now: datetime | None = None,
) -> dict[str, Any]:
    p = path or default_state_path()
    st = load_stage_state(p)
    cur = st.get("current_stage", "S0")

    ok, msg = can_promote(st, target_stage, now=now)
    entry: dict[str, Any] = {
        "at": _now_iso(now),
        "from": cur,
        "to": target_stage,
        "reason": reason,
    }

    if not ok:
        if not force_attest:
            raise ValueError(f"Promotion blocked: {msg}")
        if not operator or not operator.strip():
            raise ValueError("Operator attestation escape requires --operator")
        if not attestation_path or not attestation_path.exists():
            raise ValueError("Operator attestation escape requires an existing --attestation file")
        entry["operator"] = operator.strip()
        entry["attestation_sha256"] = _attestation_sha256(attestation_path)
        entry["attested_escape"] = True

    st["current_stage"] = target_stage
    st.setdefault("review_windows", {})[target_stage] = {"opened_at": _now_iso(now)}
    st.setdefault("history", []).append(entry)
    save_stage_state(st, p)
    return st


def check_task_allowed(state: dict[str, Any], task_class: str) -> tuple[bool, str]:
    min_stage = TASK_CLASS_MIN_STAGE.get(task_class)
    if min_stage is None:
        return False, f"unknown task_class {task_class!r}"
    cur = state.get("current_stage", "S0")
    if STAGES.index(cur) < STAGES.index(min_stage):
        return False, f"task_class {task_class!r} requires {min_stage}, current stage is {cur}"
    return True, "ok"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Hermes lane stage/evidence gate (S0-S5)")
    ap.add_argument("--state", type=Path, default=None, help="Path to stage.json")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status", help="Print current stage.json state")

    rec = sub.add_parser("record", help="Increment jobs_completed for current/given stage")
    rec.add_argument("--stage", choices=STAGES, default=None)
    rec.add_argument("--task-class", default=None)

    prom = sub.add_parser("promote", help="Promote to target stage")
    prom.add_argument("--to", required=True, choices=STAGES)
    prom.add_argument("--reason", required=True)
    prom.add_argument("--operator", default=None)
    prom.add_argument("--attestation", type=Path, default=None)
    prom.add_argument("--force-attest", action="store_true")

    chk = sub.add_parser("check", help="Check if task_class is allowed at current stage")
    chk.add_argument("--task-class", required=True)

    args = ap.parse_args(argv)
    if args.cmd == "status":
        print(json.dumps(load_stage_state(args.state), indent=2))
        return 0
    if args.cmd == "record":
        st = record_job_completed(args.state, stage=args.stage, task_class=args.task_class)
        print(json.dumps(st, indent=2))
        return 0
    if args.cmd == "promote":
        st = promote_stage(
            args.state,
            target_stage=args.to,
            reason=args.reason,
            operator=args.operator,
            attestation_path=args.attestation,
            force_attest=args.force_attest,
        )
        print(json.dumps(st, indent=2))
        return 0
    if args.cmd == "check":
        st = load_stage_state(args.state)
        ok, msg = check_task_allowed(st, args.task_class)
        print(json.dumps({"allowed": ok, "reason": msg, "stage": st.get("current_stage")}))
        return 0 if ok else 2
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
