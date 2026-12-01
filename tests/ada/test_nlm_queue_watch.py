#!/usr/bin/env python3
"""Offline unit tests for nlm-queue-watch.py.

All remote surfaces are stubbed — ssh(), http_json() and the state file
are patched; nothing touches idc02/mn01. Covers threshold evaluation,
delta tracking, bounded-window clamping, JSON output shape and the
exit-code mapping.
"""

from __future__ import annotations

import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts" / "ada"
sys.path.insert(0, str(SCRIPTS))


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


w = load("nlm-queue-watch")


DEAD_BASELINE = {
    "count": 1343, "bytes": 12156466,
    "reasons": {"retired_backlog": 1341, "permanent_rejection": 2},
    "newest_dead_at": "2026-11-25T14:51:18+00:00",
    "newest_ts": 1795617599.0, "oldest_ts": 1790573317.0,
    "notebooks": {"663ef269-4513-4241-9775-bb220e22535a": 1343},
    "kinds": {"text": 1343},
}


class TestDeadQueue(unittest.TestCase):
    def _run(self, stats, prev=None):
        state = {"dead_queue": {"count": prev}} if prev is not None else {}
        with patch.object(w, "dead_stats_remote", return_value=stats):
            return w.check_dead_queue(state)

    def test_missing_file_is_ok(self):
        c = self._run({"missing": True})
        self.assertEqual(c["status"], "ok")
        self.assertIn("absent", c["detail"])

    def test_baseline_no_delta_ok(self):
        c = self._run(DEAD_BASELINE, prev=1343)
        self.assertEqual(c["status"], "ok")
        self.assertIn("delta +0", c["detail"])

    def test_first_run_no_prev_ok(self):
        c = self._run(DEAD_BASELINE)
        self.assertEqual(c["status"], "ok")
        self.assertIsNone(c["metrics"]["delta"])

    def test_any_growth_warns(self):
        grown = dict(DEAD_BASELINE, count=1344)
        c = self._run(grown, prev=1343)
        self.assertEqual(c["status"], "warn")
        self.assertIn("+1", c["detail"])

    def test_near_cap_is_crit(self):
        big = dict(DEAD_BASELINE, count=w.DEAD_COUNT_CRIT)
        c = self._run(big, prev=1343)
        self.assertEqual(c["status"], "crit")

    def test_probe_failure_warns_not_crashes(self):
        with patch.object(w, "dead_stats_remote",
                          side_effect=RuntimeError("ssh down")):
            c = w.check_dead_queue({})
        self.assertEqual(c["status"], "warn")
        self.assertIn("probe failed", c["detail"])


class TestLiveQueue(unittest.TestCase):
    def _run(self, payload):
        body = json.dumps(payload)
        with patch.object(w, "ssh", return_value=(0, body + "\n", "")):
            return w.check_live_queue()

    def test_empty_queue_ok(self):
        c = self._run({"n": 0, "oldest_age_s": 0})
        self.assertEqual(c["status"], "ok")
        self.assertEqual(c["metrics"]["depth"], 0)

    def test_fresh_pending_ok(self):
        c = self._run({"n": 3, "oldest_age_s": 600})
        self.assertEqual(c["status"], "ok")

    def test_stale_pending_warns(self):
        c = self._run({"n": 2, "oldest_age_s": w.QUEUE_STALE_WARN_S + 1})
        self.assertEqual(c["status"], "warn")

    def test_very_stale_crit(self):
        c = self._run({"n": 2, "oldest_age_s": w.QUEUE_STALE_CRIT_S + 1})
        self.assertEqual(c["status"], "crit")

    def test_deep_backlog_crit(self):
        c = self._run({"n": w.QUEUE_DEPTH_WARN * 10,
                       "oldest_age_s": 10})
        self.assertEqual(c["status"], "crit")

    def test_unreachable_warns(self):
        with patch.object(w, "ssh", return_value=(124, "", "timeout")):
            c = w.check_live_queue()
        self.assertEqual(c["status"], "warn")


class TestRpc502Rate(unittest.TestCase):
    """ssh returns 'rpc\\n502\\nask' counts from the three greps."""

    def _run(self, rpc, bad, ask, window=24):
        body = f"{rpc}\n{bad}\n{ask}\n"
        with patch.object(w, "ssh", return_value=(0, body, "")):
            return w.check_rpc_502(window)

    def test_quiet_window_ok(self):
        c = self._run(0, 0, 4)
        self.assertEqual(c["status"], "ok")
        self.assertEqual(c["metrics"]["ask_502_rate"], 0.0)

    def test_single_too_large_warns(self):
        # RCA baseline: 1 RPCResponseTooLargeError is already a user-visible
        # 502 on deep recall.
        c = self._run(1, 1, 4)
        self.assertEqual(c["status"], "warn")

    def test_repeat_too_large_crit(self):
        c = self._run(3, 3, 4)
        self.assertEqual(c["status"], "crit")

    def test_high_502_rate_small_sample(self):
        # 3/4 asks 502 but no RPCResponseTooLargeError — rate-only warn.
        c = self._run(0, 3, 4)
        self.assertEqual(c["status"], "warn")
        self.assertIn("75%", c["detail"])

    def test_tiny_sample_rate_is_noise(self):
        c = self._run(0, 1, 2)   # 50% but below ASK_MIN_SAMPLE
        self.assertEqual(c["status"], "ok")

    def test_scan_failure_warns(self):
        with patch.object(w, "ssh", return_value=(1, "", "boom")):
            c = w.check_rpc_502(24)
        self.assertEqual(c["status"], "warn")

    def test_window_is_the_ssh_since_arg(self):
        seen = {}

        def fake(host, remote, timeout=60):
            seen["remote"] = remote
            return 0, "0\n0\n0\n", ""

        with patch.object(w, "ssh", side_effect=fake):
            w.check_rpc_502(72)
        self.assertIn("--since 72h", seen["remote"])


class TestConsumerSymptoms(unittest.TestCase):
    def _run(self, n):
        with patch.object(w, "ssh", return_value=(0, f"{n}\n", "")):
            return w.check_consumer(24)

    def test_quiet_ok(self):
        self.assertEqual(self._run(0)["status"], "ok")
        self.assertEqual(self._run(2)["status"], "ok")

    def test_sustained_failures_warn(self):
        c = self._run(w.CONSUMER_FAIL_WARN)
        self.assertEqual(c["status"], "warn")
        self.assertIn("notebooklm failed", c["detail"])


class TestOverallAndCli(unittest.TestCase):
    def test_overall_worst_of(self):
        checks = [{"status": "ok"}, {"status": "warn"}, {"status": "ok"}]
        self.assertEqual(w.overall(checks), ("warn", 1))
        checks.append({"status": "crit"})
        self.assertEqual(w.overall(checks), ("crit", 2))

    def test_window_clamped(self):
        with tempfile.TemporaryDirectory() as td:
            with patch.object(sys, "argv",
                              ["nlm-queue-watch.py", "--window-hours", "999",
                               "--no-state", "--json"]), \
                 patch.object(w, "STATE", Path(td) / "s.json"), \
                 patch.object(w, "check_rest_health",
                              return_value={"name": "rest_health",
                                            "status": "ok", "detail": "",
                                            "metrics": {}}), \
                 patch.object(w, "check_dead_queue",
                              return_value={"name": "dead_queue",
                                            "status": "ok", "detail": "",
                                            "metrics": {}}), \
                 patch.object(w, "check_live_queue",
                              return_value={"name": "live_queue",
                                            "status": "ok", "detail": "",
                                            "metrics": {}}), \
                 patch.object(w, "check_rpc_502",
                              return_value={"name": "rpc_502_rate",
                                            "status": "ok", "detail": "",
                                            "metrics": {}}) as rpc, \
                 patch.object(w, "check_consumer",
                              return_value={"name": "consumer_symptoms",
                                            "status": "ok", "detail": "",
                                            "metrics": {}}), \
                 redirect_stdout(io.StringIO()) as buf:
                rc = w.main()
        self.assertEqual(rc, 0)
        self.assertEqual(rpc.call_args[0][0], w.MAX_WINDOW_H)

    def test_json_report_shape(self):
        with tempfile.TemporaryDirectory() as td:
            with patch.object(sys, "argv",
                              ["nlm-queue-watch.py", "--json",
                               "--no-state"]), \
                 patch.object(w, "STATE", Path(td) / "s.json"), \
                 patch.object(w, "check_rest_health",
                              return_value={"name": "rest_health",
                                            "status": "ok", "detail": "",
                                            "metrics": {}}), \
                 patch.object(w, "check_dead_queue",
                              return_value={"name": "dead_queue",
                                            "status": "ok", "detail": "",
                                            "metrics": {}}), \
                 patch.object(w, "check_live_queue",
                              return_value={"name": "live_queue",
                                            "status": "ok", "detail": "",
                                            "metrics": {}}), \
                 patch.object(w, "check_rpc_502",
                              return_value={"name": "rpc_502_rate",
                                            "status": "ok", "detail": "",
                                            "metrics": {}}), \
                 patch.object(w, "check_consumer",
                              return_value={"name": "consumer_symptoms",
                                            "status": "ok", "detail": "",
                                            "metrics": {}}), \
                 redirect_stdout(io.StringIO()) as buf:
                rc = w.main()
        report = json.loads(buf.getvalue())
        self.assertEqual(report["status"], "ok")
        self.assertEqual(rc, 0)
        self.assertEqual([c["name"] for c in report["checks"]],
                         ["rest_health", "dead_queue", "live_queue",
                          "rpc_502_rate", "consumer_symptoms"])

    def test_state_records_dead_count(self):
        with tempfile.TemporaryDirectory() as td:
            state_path = Path(td) / "s.json"
            with patch.object(sys, "argv",
                              ["nlm-queue-watch.py", "--json"]), \
                 patch.object(w, "STATE", state_path), \
                 patch.object(w, "check_rest_health",
                              return_value={"name": "rest_health",
                                            "status": "ok", "detail": "",
                                            "metrics": {}}), \
                 patch.object(w, "check_dead_queue",
                              return_value={"name": "dead_queue",
                                            "status": "ok", "detail": "",
                                            "metrics": {"count": 1343}}), \
                 patch.object(w, "check_live_queue",
                              return_value={"name": "live_queue",
                                            "status": "ok", "detail": "",
                                            "metrics": {}}), \
                 patch.object(w, "check_rpc_502",
                              return_value={"name": "rpc_502_rate",
                                            "status": "ok", "detail": "",
                                            "metrics": {}}), \
                 patch.object(w, "check_consumer",
                              return_value={"name": "consumer_symptoms",
                                            "status": "ok", "detail": "",
                                            "metrics": {}}), \
                 redirect_stdout(io.StringIO()):
                w.main()
            saved = json.loads(state_path.read_text())
        self.assertEqual(saved["dead_queue"]["count"], 1343)
        self.assertIn("last_run", saved)


if __name__ == "__main__":
    unittest.main()
