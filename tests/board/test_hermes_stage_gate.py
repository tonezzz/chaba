from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "scripts" / "hermes") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts" / "hermes"))

import hermes_stage_gate as gate  # noqa: E402


def test_initial_state_and_record(tmp_path: Path) -> None:
    state_path = tmp_path / "stage.json"
    st = gate.load_stage_state(state_path)
    assert st["current_stage"] == "S0"
    assert st["jobs_completed"] == {}

    st = gate.record_job_completed(state_path, task_class="lesson_polish")
    assert st["jobs_completed"]["S0"] == 1
    assert st["last_task_class"] == "lesson_polish"

    st = gate.record_job_completed(state_path, task_class="lesson_polish")
    assert st["jobs_completed"]["S0"] == 2


def test_can_promote_gates_jobs_and_review_window(tmp_path: Path) -> None:
    t0 = datetime(2027, 1, 1, 0, 0, tzinfo=timezone.utc)
    st = gate.initial_state(now=t0)

    # Not enough jobs for S1 (requires 10)
    ok, msg = gate.can_promote(st, "S1", now=t0)
    assert not ok
    assert "jobs_completed[S0]=0 < required 10" in msg

    # Cannot skip S0 -> S2
    ok, msg = gate.can_promote(st, "S2", now=t0)
    assert not ok
    assert "cannot skip stages" in msg

    # Satisfy S1 jobs
    st["jobs_completed"]["S0"] = 10
    ok, msg = gate.can_promote(st, "S1", now=t0)
    assert ok

    # Promote to S1, then check S2 (requires 1 job + 24h review window)
    state_path = tmp_path / "stage.json"
    gate.save_stage_state(st, state_path)
    st = gate.promote_stage(state_path, "S1", reason="eval 10/10", now=t0)
    assert st["current_stage"] == "S1"

    st = gate.record_job_completed(state_path, task_class="summary", now=t0 + timedelta(hours=1))
    ok, msg = gate.can_promote(st, "S2", now=t0 + timedelta(hours=2))
    assert not ok
    assert "review window" in msg

    ok, msg = gate.can_promote(st, "S2", now=t0 + timedelta(hours=25))
    assert ok


def test_operator_attestation_escape(tmp_path: Path) -> None:
    state_path = tmp_path / "stage.json"
    att_file = tmp_path / "attest.json"
    att_file.write_text('{"approved_by": "tony"}\n', encoding="utf-8")

    with pytest.raises(ValueError, match="Promotion blocked"):
        gate.promote_stage(state_path, "S1", reason="fast track")

    with pytest.raises(ValueError, match="requires --operator"):
        gate.promote_stage(state_path, "S1", reason="fast track", force_attest=True)

    st = gate.promote_stage(
        state_path,
        "S1",
        reason="operator-attested fast track",
        operator="tony",
        attestation_path=att_file,
        force_attest=True,
    )
    assert st["current_stage"] == "S1"
    last = st["history"][-1]
    assert last["attested_escape"] is True
    assert last["operator"] == "tony"
    assert len(last["attestation_sha256"]) == 64


def test_check_task_allowed() -> None:
    st_s0 = {"current_stage": "S0"}
    assert gate.check_task_allowed(st_s0, "lesson_polish")[0] is True
    assert gate.check_task_allowed(st_s0, "summary")[0] is False
    assert gate.check_task_allowed(st_s0, "unknown_class")[0] is False

    st_s2 = {"current_stage": "S2"}
    assert gate.check_task_allowed(st_s2, "summary")[0] is True
    assert gate.check_task_allowed(st_s2, "structured_extract")[0] is True


def test_cli_smoke(tmp_path: Path, capsys) -> None:
    state_path = tmp_path / "stage.json"
    assert gate.main(["--state", str(state_path), "status"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["current_stage"] == "S0"

    assert gate.main(["--state", str(state_path), "record", "--task-class", "lesson_polish"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["jobs_completed"]["S0"] == 1

    assert gate.main(["--state", str(state_path), "check", "--task-class", "summary"]) == 2
    out = json.loads(capsys.readouterr().out)
    assert out["allowed"] is False
