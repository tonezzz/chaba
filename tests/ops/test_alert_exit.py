"""Shared expected_alert_exit contract — scripts/lib/alert_exit.py plus
the timer-timeline-update collector side (OPS-2335 / card
timer-sentinel-expected-alert-exit-gap).

The contract: a job declaring expected_alert_exit in ssot.jobs.yml may
exit nonzero on warn/crit ONLY when its newest activation printed one
of ALERT_EXIT_MARKERS (it filed/muted/recovered its own alert). The
collector stamps that verdict as state.json t["alert_exit"]; the
sentinel suppresses findings/reopens/heals accordingly.
"""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "lib"))

import alert_exit  # noqa: E402

TTU = REPO / "scripts" / "ada" / "timer-timeline-update.py"
spec = importlib.util.spec_from_file_location("timer_timeline_update", TTU)
ttu = importlib.util.module_from_spec(spec)
sys.modules["timer_timeline_update"] = ttu
spec.loader.exec_module(ttu)

UNIT = "my-watch.service"


def ev(*msgs):
    return [(i, m) for i, m in enumerate(msgs)]


class AlertExitOkTest(unittest.TestCase):
    def test_marker_after_last_start(self):
        events = ev("Starting my-watch.service...",
                    "alert filed: quota:warn")
        self.assertTrue(alert_exit.alert_exit_ok(UNIT, events))

    def test_ok_marker_variant(self):
        events = ev("Started my-watch.service",
                    "ok — checks=cpu,logs containers=4")
        self.assertTrue(alert_exit.alert_exit_ok(UNIT, events))

    def test_muted_and_recovered_markers(self):
        for marker in ("alert muted (deduped): x",
                       "recovered (silent): x"):
            events = ev("Starting my-watch.service", marker)
            self.assertTrue(alert_exit.alert_exit_ok(UNIT, events),
                            marker)

    def test_crash_without_marker_fails(self):
        events = ev("Starting my-watch.service...",
                    "Traceback (most recent call last): ...")
        self.assertFalse(alert_exit.alert_exit_ok(UNIT, events))

    def test_older_marker_does_not_mask_newer_crash(self):
        events = ev("Starting my-watch.service", "alert filed: a",
                    "Starting my-watch.service", "boom")
        self.assertFalse(alert_exit.alert_exit_ok(UNIT, events))

    def test_no_start_marker_fails(self):
        self.assertFalse(alert_exit.alert_exit_ok(
            UNIT, ev("alert filed: orphan")))

    def test_empty_events_fails(self):
        self.assertFalse(alert_exit.alert_exit_ok(UNIT, []))


class ExpectedAlertExitJobsTest(unittest.TestCase):
    MANIFEST = """\
jobs:
- id: plain-job
  host: idc03
  dispatch: systemd
- id: watch-a
  host: tony_dell
  dispatch: systemd
  expected_alert_exit: true
- id: watch-b
  host: tony_dell
  dispatch: systemd
  expected_alert_exit: true
  enabled: false
- id: watch-c
  host: mn01
  dispatch: dispatcher
  expected_alert_exit: true
- id: watch-d
  host: tony_omen
  dispatch: systemd
  expected_alert_exit: true
"""

    def test_host_key_mapping_and_filters(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "ssot.jobs.yml"
            p.write_text(self.MANIFEST)
            jobs = alert_exit.expected_alert_exit_jobs(p)
        # tony_dell -> tony-dell; enabled:false and non-systemd excluded
        self.assertEqual(sorted(jobs.get("tony-dell") or {}), ["watch-a"])
        self.assertEqual(sorted(jobs.get("tony-omen") or {}), ["watch-d"])
        self.assertNotIn("mn01", jobs)
        self.assertNotIn("idc03", jobs)

    def test_real_manifest_declares_known_jobs(self):
        jobs = alert_exit.expected_alert_exit_jobs(
            REPO / "docs/ssot/infrastructure/ssot.jobs.yml")
        self.assertIn("aihub-credit-usage-sweep",
                      (jobs.get("tony-dell") or {}))
        self.assertIn("retry-storm-watch", (jobs.get("mn01") or {}))
        self.assertIn("nlm-queue-watch", (jobs.get("idc03") or {}))


class CollectorAlertSectionTest(unittest.TestCase):
    def test_collect_script_includes_alert_section(self):
        script = ttu.collect_script(["watch-a", "watch-b"])
        self.assertIn('@@ALERT@@', script)
        self.assertIn('echo "U|watch-a"', script)
        self.assertIn('echo "U|watch-b"', script)
        self.assertIn('journalctl --user -u "watch-a.service"', script)
        self.assertIn("--since \"-72h\"", script)
        self.assertIn("alert filed:", script)
        # units sorted for determinism
        self.assertLess(script.index("U|watch-a"),
                        script.index("U|watch-b"))

    def test_collect_script_empty_units_is_base(self):
        self.assertEqual(ttu.collect_script([]), ttu.COLLECT_SH)
        self.assertEqual(ttu.collect_script(()), ttu.COLLECT_SH)

    def test_parse_alert_events(self):
        body = (
            'U|watch-a\n'
            + json.dumps({"__REALTIME_TIMESTAMP": "100",
                          "MESSAGE": "Starting watch-a.service..."})
            + "\n"
            + json.dumps({"__REALTIME_TIMESTAMP": "200",
                          "MESSAGE": "alert filed: q:warn"})
            + "\n"
            + "not-json\n"
            + 'U|watch-b\n'
            + json.dumps({"__REALTIME_TIMESTAMP": "300",
                          "MESSAGE": "Starting watch-b.service"})
            + "\n")
        events = ttu._parse_alert_events(body)
        self.assertEqual(len(events["watch-a"]), 2)
        self.assertEqual(events["watch-a"][1],
                         (200, "alert filed: q:warn"))
        self.assertEqual(len(events["watch-b"]), 1)

    def test_state_timer_includes_verdict_only_when_present(self):
        with_verdict = {"enabled": "enabled", "result": "exit-code",
                        "failed_now": True, "exit": "1",
                        "alert_exit": True}
        plain = {"enabled": "enabled", "result": "success",
                 "failed_now": False, "exit": "0"}
        self.assertIs(ttu._state_timer(with_verdict)["alert_exit"], True)
        self.assertNotIn("alert_exit", ttu._state_timer(plain))


if __name__ == "__main__":
    unittest.main()
