"""Fixtures-only tests for the runner drift -> board re-arm helper."""
from __future__ import annotations

import importlib.util
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "runner_drift_rearm", REPO / "scripts" / "board" / "runner-drift-rearm.py")
rearm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rearm)


def test_parses_drift_and_missing_dest_by_host():
    transcript = """
ok: [idc02] => {
    "msg": [
        "DRIFT  runner-agent src=1514c75c4679 inst=2a2fdcaf7f8a",
        "MISSING-DEST dispatch-queue"
    ]
}
ok: [idc03] => {
    "msg": [
        "OK     runner-agent src=1514c75c4679 inst=1514c75c4679"
    ]
}
"""
    parsed = rearm.parse_audit(transcript)
    assert parsed["actionable"]["idc02"] == [
        "DRIFT runner-agent", "MISSING-DEST dispatch-queue"]
    assert "idc03" not in parsed["actionable"]
    assert parsed["report"] == {}


def test_clean_audit_has_no_findings():
    transcript = 'ok: [tony-omen] => {\n    "msg": ["OK     runner-agent src=a inst=a"]\n}\n'
    parsed = rearm.parse_audit(transcript)
    assert parsed == {"actionable": {}, "report": {}}


def test_report_class_tokens_split_from_actionable():
    # catalog v2 (OPS-3151): DRIFT-INFO / MISSING-INFO / UNJUDGED /
    # UNCATALOGED are report-only — they must never reach the drift card.
    transcript = """
ok: [mn01] => {
    "msg": [
        "OK     runner-agent pin=aaaa inst=aaaa",
        "DRIFT-INFO job-run want=111 inst=222 (scripts/devin/job-run.sh)",
        "MISSING-INFO emergency-watchdog.py (scripts/ops/emergency-watchdog.py)",
        "UNJUDGED stray-tool source unreadable",
        "UNCATALOGED agy",
        "UNCATALOGED backup-heartbeat-report.sh"
    ]
}
"""
    parsed = rearm.parse_audit(transcript)
    assert parsed["actionable"] == {}
    assert parsed["report"]["mn01"] == [
        "DRIFT-INFO job-run", "MISSING-INFO emergency-watchdog.py",
        "UNJUDGED stray-tool", "UNCATALOGED agy",
        "UNCATALOGED backup-heartbeat-report.sh"]


def test_drift_info_does_not_match_actionable_regex():
    # 'DRIFT-INFO' must not satisfy the actionable DRIFT pattern.
    parsed = rearm.parse_audit(
        'ok: [h] => {\n    "msg": ["DRIFT-INFO x want=a inst=b"]\n}\n')
    assert parsed["actionable"] == {}
    assert parsed["report"]["h"] == ["DRIFT-INFO x"]
