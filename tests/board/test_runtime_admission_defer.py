"""Regression: runtime lane-admission refusals must defer, not burn.

Observed 2026-12-31 (opencode-lane-s4-write-job-regex-terms-v2): the
profile controller launched while two other lane jobs held both
concurrency slots, lane_gate.admit() refused with concurrency_cap:2>=2,
the unit exited 2 — and the claim attempt was burned plus the closeout
reverify looped 3x circularly (exit!=0 can never pass closeout for a
run that never started). The refusal is the lane's transient state, not
the card's fault: the finish path now reports deferred=true, board-api
refunds the attempt, and reverify skips admit-refused taskdirs.
"""

from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
RUNNER = REPO / "scripts/board/runner-agent.py"
API = REPO / "scripts/board/board-api.py"


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _taskdir(root: Path, tid: str, result: dict) -> Path:
    td = root / ".local/share/devin-dispatch/tasks" / tid
    td.mkdir(parents=True, exist_ok=True)
    (td / "profile-result.json").write_text(json.dumps(result))
    return td


class TestTransientDetection(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.ra = _load(RUNNER, "runner_agent_defer_test")

    def tearDown(self):
        self.tmp.cleanup()

    def _detect(self, result):
        tid = "card-x-123"
        with mock.patch.object(Path, "home", return_value=self.home):
            _taskdir(self.home, tid, result)
            return self.ra._profile_admit_transient(tid)

    def test_concurrency_cap_is_transient(self):
        # the exact 2026-12-31 incident shape
        out = self._detect({"admit": False,
                            "reasons": ["concurrency_cap:2>=2"],
                            "metric": "m"})
        self.assertIn("concurrency_cap", out)
        self.assertIn("transiently", out)

    def test_provider_and_heartbeat_transient(self):
        out = self._detect({"admit": False,
                            "reasons": ["stale_heartbeat",
                                        "failed_provider:litellm"]})
        self.assertTrue(out)

    def test_deterministic_refusal_not_transient(self):
        # weak_verifier/wrong_stage are contract problems — the burned
        # attempt stays the correct throttle
        for reasons in (["weak_verifier:stage requires independent_devin"],
                        ["wrong_stage:job=S4 lane=S3"],
                        ["concurrency_cap:2>=2", "denied_tool:bash"]):
            self.assertEqual("", self._detect({"admit": False,
                                               "reasons": reasons}))

    def test_admitted_run_not_transient(self):
        self.assertEqual("", self._detect({"admit": True, "verdict": "pass"}))

    def test_missing_evidence_not_transient(self):
        self.assertEqual("", self.ra._profile_admit_transient("no-such-tid"))


class TestBoardApiDeferredFinish(unittest.TestCase):
    def setUp(self):
        self.api = _load(API, "board_api_defer_test")

    def _card(self):
        return {"id": "c1", "column": "doing", "comms": [],
                "action": {"type": "dispatch", "status": "running",
                           "runner": "con01", "attempts": 1}}

    def test_deferred_refunds_attempt_and_requeues(self):
        card = self._card()
        msg = self.api.do_finish(card, {"host": "con01", "ok": False,
                                        "deferred": True,
                                        "result": "lane admission refused transiently (concurrency_cap:2>=2)"})
        a = card["action"]
        self.assertIn("refunded", msg)
        self.assertEqual(0, a["attempts"])
        self.assertEqual("queued", a["status"])
        self.assertNotIn("runner", a)
        self.assertEqual("backlog", card["column"])
        self.assertEqual(1, a["defer_count"])
        self.assertNotIn("last_failure", a)

    def test_defer_count_cap_falls_through_to_failure(self):
        card = self._card()
        card["action"]["defer_count"] = 30
        msg = self.api.do_finish(card, {"host": "con01", "ok": False,
                                        "deferred": True,
                                        "result": "x"})
        a = card["action"]
        self.assertNotIn("refunded", msg)
        self.assertEqual(1, a["attempts"])  # not refunded
        self.assertIn("last_failure", a)

    def test_non_deferred_failure_unchanged(self):
        card = self._card()
        self.api.do_finish(card, {"host": "con01", "ok": False,
                                  "result": "real failure"})
        a = card["action"]
        self.assertEqual(1, a["attempts"])
        self.assertIn("last_failure", a)
        self.assertNotIn("defer_count", a)


if __name__ == "__main__":
    unittest.main()
