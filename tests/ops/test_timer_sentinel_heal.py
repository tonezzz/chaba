"""Post-reboot false-heal regression for timer-sentinel._heal_reason.

OPS-1761: systemd Result=success is per-boot runtime state — after a
reboot a oneshot that has not run yet reports the default "success".
The sentinel must only auto-close a timer-alert card when the collector
saw a real service exit in the current boot (exit_mono > 0).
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

CID = "timer-alert-tony-macbook-kk-external-backup"
HOST = "tony-macbook"
NAME = "kk-external-backup"


def sweep_with(timer):
    return {
        "host_ok": {HOST: True},
        "timers": {HOST: {NAME: timer}},
    }


class HealReasonTest(unittest.TestCase):
    def test_post_reboot_default_success_does_not_heal(self):
        # Rebooted host: service never ran this boot -> Result reports
        # the per-boot default success, no exit timestamp, last="-".
        t = {"enabled": "enabled", "result": "success",
             "failed_now": False, "last": "-", "last_us": 0,
             "exit_mono": 0}
        self.assertIsNone(
            mod._heal_reason(CID, sweep_with(t), sweep_age_min=5))

    def test_real_successful_run_this_boot_heals(self):
        t = {"enabled": "enabled", "result": "success",
             "failed_now": False, "last": "12-05 14:00",
             "last_us": 1765000000000000, "exit_mono": 3600000000,
             "exit": "0"}
        reason = mod._heal_reason(CID, sweep_with(t), sweep_age_min=5)
        self.assertIsNotNone(reason)
        self.assertIn("result=success", reason)

    def test_missing_exit_mono_field_is_unverifiable(self):
        # state.json written by a pre-exit_mono collector — stay open.
        t = {"enabled": "enabled", "result": "success",
             "failed_now": False, "last": "12-05 14:00",
             "last_us": 1765000000000000}
        self.assertIsNone(
            mod._heal_reason(CID, sweep_with(t), sweep_age_min=5))

    def test_killed_run_with_result_success_does_not_heal(self):
        # 2026-12-09 (card mddb-backup-service-starved-by-90min-cap): a
        # fleet-wide state event flipped failed units to Result=success /
        # inactive while PRESERVING ExecMainStatus=15 (SIGTERM) and the
        # exit timestamps — exit_mono alone could not see it. A last exit
        # of 15 means the last completed run did NOT succeed.
        t = {"enabled": "enabled", "result": "success",
             "failed_now": False, "last": "12-08 10:00",
             "last_us": 1765000000000000, "exit_mono": 3600000000,
             "exit": "15"}
        self.assertIsNone(
            mod._heal_reason(CID, sweep_with(t), sweep_age_min=5))

    def test_missing_exit_field_is_unverifiable(self):
        # state.json written by a pre-exit collector (has exit_mono but
        # no exit) — stay open rather than risk a false auto-close.
        t = {"enabled": "enabled", "result": "success",
             "failed_now": False, "last": "12-05 14:00",
             "last_us": 1765000000000000, "exit_mono": 3600000000}
        self.assertIsNone(
            mod._heal_reason(CID, sweep_with(t), sweep_age_min=5))

    def test_still_failing_does_not_heal(self):
        t = {"enabled": "enabled", "result": "exit-code",
             "failed_now": True, "last": "12-05 14:00",
             "last_us": 1765000000000000, "exit_mono": 3600000000}
        self.assertIsNone(
            mod._heal_reason(CID, sweep_with(t), sweep_age_min=5))

    def test_disabled_timer_does_not_heal(self):
        t = {"enabled": "disabled", "result": "success",
             "failed_now": False, "last": "12-05 14:00",
             "last_us": 1765000000000000, "exit_mono": 3600000000}
        self.assertIsNone(
            mod._heal_reason(CID, sweep_with(t), sweep_age_min=5))

    def test_host_unreachable_does_not_heal(self):
        t = {"enabled": "enabled", "result": "success",
             "failed_now": False, "last": "12-05 14:00",
             "last_us": 1765000000000000, "exit_mono": 3600000000}
        sweep = sweep_with(t)
        sweep["host_ok"] = {HOST: False}
        self.assertIsNone(mod._heal_reason(CID, sweep, sweep_age_min=5))


if __name__ == "__main__":
    unittest.main()
