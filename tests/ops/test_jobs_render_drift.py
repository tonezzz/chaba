"""jobs-render-drift host-lane coverage (card job-install-verify-donewhen,
2026-12-13).

Pins the 'declared but never installed' FAIL class: market-news-refresh +
wp-news-retention were merged to master with rendered units committed
under systemd/generated/idc03/ but never installed on the host — the old
WARN ('presence gated by audit-fleet-services') let the gap sit
invisible because that lane only files a board delta, never fails.
These tests run check_hosts against a fake ssh probe: a deliberately
removed unit file must produce a FAIL, and an installed-but-unarmed
timer (is-enabled/is-active) must FAIL too.
"""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
DRIFT = REPO / "scripts/ops/jobs-render-drift.py"
RENDER = REPO / "scripts/render-jobs.py"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


drift = _load("jobs_render_drift", DRIFT)
rj = _load("render_jobs_drift_test", RENDER)

MAN = {
    "config": {"repo": {"idc03": "%h/CascadeProjects/chaba"}},
    "jobs": [{
        "id": "job-a", "name": "Job A", "host": "idc03",
        "dispatch": "systemd", "on_calendar": "*-*-* 01:00:00",
        "persistent": True, "timeout": "5m", "emit_run": True,
        "exec": "/bin/true",
    }],
}

EXPECTED = rj.render_host(MAN, "idc03")  # {job-a.service, job-a.timer}


def _probe(units, timers):
    return (units, timers, None)


def _fails(findings):
    return [f for f in findings if f["severity"] == "FAIL"]


class CheckHostsTest(unittest.TestCase):
    def _run(self, units, timers):
        findings = []
        with mock.patch.object(drift, "_probe_host",
                               return_value=_probe(units, timers)):
            drift.check_hosts(MAN, findings, only={"idc03"})
        return findings

    def test_clean_install_passes(self):
        findings = self._run(
            dict(EXPECTED),
            {"job-a.timer": {"enabled": "enabled", "active": "active"}})
        self.assertEqual(_fails(findings), [])

    def test_removed_unit_file_fails(self):
        # deliberately-removed unit: the merged-but-never-installed gap
        units = {k: v for k, v in EXPECTED.items()
                 if k != "job-a.timer"}
        findings = self._run(units, {})
        fails = _fails(findings)
        self.assertTrue(any(
            f["subject"] == "idc03/job-a.timer"
            and "never installed" in f["detail"] for f in fails),
            f"expected never-installed FAIL, got {fails}")

    def test_installed_but_unarmed_timer_fails(self):
        findings = self._run(
            dict(EXPECTED),
            {"job-a.timer": {"enabled": "disabled", "active": "inactive"}})
        fails = _fails(findings)
        self.assertTrue(any(
            f["subject"] == "idc03/job-a.timer"
            and f["check"] == "host-timer-state" for f in fails),
            f"expected unarmed-timer FAIL, got {fails}")

    def test_unreachable_host_still_warns_not_fails(self):
        findings = []
        with mock.patch.object(
                drift, "_probe_host",
                return_value=(None, None, "ssh rc=255: unreachable")):
            drift.check_hosts(MAN, findings, only={"idc03"})
        self.assertEqual(_fails(findings), [])
        self.assertTrue(any(f["severity"] == "WARN" for f in findings))


if __name__ == "__main__":
    unittest.main()
