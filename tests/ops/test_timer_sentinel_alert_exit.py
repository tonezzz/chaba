"""OPS-2335 / card timer-sentinel-expected-alert-exit-gap.

timer-sentinel must honor the collector's `alert_exit` verdict
(state.json, written by timer-timeline-update.py from the shared
scripts/lib/alert_exit.py contract):

- _timer_failing: contractual warn/crit exits produce no finding;
  marker-less nonzero exits and absent verdicts still fail.
- _live_verify: a live Result=exit-code does not reopen a closed card
  when the verdict says the exit was contractual — but a disabled/
  masked timer still does.
- _heal_reason coverage lives in test_timer_sentinel_heal.py.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "ada" / "timer-sentinel.py"

spec = importlib.util.spec_from_file_location("timer_sentinel", SCRIPT)
mod = importlib.util.module_from_spec(spec)
sys.modules["timer_sentinel"] = mod
spec.loader.exec_module(mod)

HOST = "testhost"
NAME = "my-watch"
CID = f"timer-alert-{HOST}-{NAME}"
NOW = datetime.now(timezone.utc)
LAST_US = int(NOW.timestamp() * 1e6)


def timer(**kw):
    t = {"enabled": "enabled", "result": "exit-code",
         "failed_now": True, "last": "12-14 14:00", "last_us": LAST_US,
         "exit": "1", "exit_mono": 3600000000}
    t.update(kw)
    return t


def sweep_with(t):
    return {"host_ok": {HOST: True},
            "timers": {HOST: {NAME: t}}}


class FakeProc:
    def __init__(self, stdout, rc=0):
        self.stdout = stdout
        self.returncode = rc


class TimerFailingTest(unittest.TestCase):
    def test_alert_exit_true_suppresses(self):
        self.assertFalse(mod._timer_failing(timer(alert_exit=True), NOW))

    def test_alert_exit_false_still_fails(self):
        self.assertTrue(mod._timer_failing(timer(alert_exit=False), NOW))

    def test_absent_verdict_keeps_legacy(self):
        self.assertTrue(mod._timer_failing(timer(), NOW))

    def test_alert_exit_does_not_mask_disabled(self):
        # _timer_failing only covers the failure branch — the disabled/
        # missing findings are separate `if`s in main() and unaffected.
        self.assertFalse(mod._timer_failing(
            timer(alert_exit=True, enabled="disabled"), NOW))


class LiveVerifyTest(unittest.TestCase):
    def _verify(self, t, stdout="exit-code\nenabled\n"):
        sweep = sweep_with(t)
        with patch.object(mod, "ssh_run",
                          return_value=FakeProc(stdout)) as ssh:
            # expected_timers() reads the real repo census — host not in
            # it, but sweep.timers carries testhost so the cid resolves.
            return mod._live_verify(CID, sweep), ssh

    def test_contractual_exit_does_not_reopen(self):
        out, _ = self._verify(timer(alert_exit=True))
        self.assertIs(out, False)

    def test_markerless_exit_reopens(self):
        out, _ = self._verify(timer(alert_exit=False))
        self.assertIs(out, True)

    def test_absent_verdict_reopens(self):
        out, _ = self._verify(timer())
        self.assertIs(out, True)

    def test_disabled_still_reopens_despite_verdict(self):
        out, _ = self._verify(timer(alert_exit=True),
                              stdout="success\ndisabled\n")
        self.assertIs(out, True)

    def test_healed_live_result_does_not_reopen(self):
        out, _ = self._verify(timer(alert_exit=True),
                              stdout="success\nenabled\n")
        self.assertIs(out, False)

    def test_ssh_failure_inconclusive(self):
        sweep = sweep_with(timer(alert_exit=True))
        with patch.object(mod, "ssh_run",
                          side_effect=subprocess.TimeoutExpired("ssh", 8)):
            self.assertIsNone(mod._live_verify(CID, sweep))


if __name__ == "__main__":
    unittest.main()
