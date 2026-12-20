"""auto_done_when stamping for timer-sentinel alert cards.

Card review-heap-tranche-2-machine-alert-producers: timer-alert cards
used to sit in review forever — the sentinel's conservative
sweep-data reconcile can't verify every heal (OPS-1761 exit_mono
gaps, unreachable hosts, collector staleness). Cards for timers that
are declared emit_run ssot.jobs.yml jobs now carry
autonomy:t2 + auto_done_when: [job_green:<job>@<jobs-host>] so
kanban-act can close them once the job's run envelopes go green
again. The sentinel reconcile remains the primary close.
"""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "ada" / "timer-sentinel.py"

spec = importlib.util.spec_from_file_location("timer_sentinel", SCRIPT)
mod = importlib.util.module_from_spec(spec)
sys.modules["timer_sentinel"] = mod
spec.loader.exec_module(mod)

SWEEP = {"host_ok": {"idc03": True, "tony-dell": True},
         "timers": {"idc03": {}, "tony-dell": {}}}


class AutoDoneWhenTest(unittest.TestCase):
    def test_declared_job_gets_job_green_expr(self):
        cid = "timer-alert-idc03-mddb-cms-wedge-watchdog"
        self.assertEqual(
            mod._auto_done_when(cid, SWEEP),
            ["job_green:mddb-cms-wedge-watchdog@idc03"])

    def test_dash_host_maps_to_underscore_jobs_host(self):
        cid = "timer-alert-tony-dell-portfolio-pulse"
        self.assertEqual(
            mod._auto_done_when(cid, SWEEP),
            ["job_green:portfolio-pulse@tony_dell"])

    def test_undeclared_timer_gets_no_stamp(self):
        # tony-macbook is a sweep host but not a ssot.jobs.yml host,
        # and kk-external-backup is not a declared job
        cid = "timer-alert-tony-macbook-kk-external-backup"
        self.assertEqual(mod._auto_done_when(cid, SWEEP), [])

    def test_host_reachability_card_gets_no_stamp(self):
        self.assertEqual(
            mod._auto_done_when("timer-alert-host-tony-dell", SWEEP), [])

    def test_unknown_host_gets_no_stamp(self):
        self.assertEqual(
            mod._auto_done_when("timer-alert-nowhere-some-job", SWEEP),
            [])

    def test_collector_card_maps_to_collector_job(self):
        self.assertEqual(
            mod._auto_done_when("timer-alert-collector", SWEEP),
            ["job_green:timer-timeline-update@tony_omen"])


class FireStampTest(unittest.TestCase):
    def _capture_fire(self, cid, sweep=SWEEP):
        calls = []
        real_api = mod.api
        mod.api = lambda path, payload=None, timeout=30: (
            calls.append((path, payload)) or {})
        try:
            mod.fire(cid, "t", "body", False, {}, sweep)
        finally:
            mod.api = real_api
        return calls

    def test_fire_stamps_autonomy_and_auto_done_when(self):
        calls = self._capture_fire(
            "timer-alert-idc03-mddb-cms-wedge-watchdog")
        card_calls = [p for path, p in calls if path == "card"]
        self.assertEqual(len(card_calls), 1)
        payload = card_calls[0]
        self.assertEqual(payload["autonomy"], "t2")
        self.assertEqual(payload["auto_done_when"],
                         ["job_green:mddb-cms-wedge-watchdog@idc03"])

    def test_fire_undeclared_timer_carries_no_stamp(self):
        calls = self._capture_fire(
            "timer-alert-tony-macbook-kk-external-backup")
        card_calls = [p for path, p in calls if path == "card"]
        self.assertEqual(len(card_calls), 1)
        payload = card_calls[0]
        self.assertNotIn("autonomy", payload)
        self.assertNotIn("auto_done_when", payload)


if __name__ == "__main__":
    unittest.main()
