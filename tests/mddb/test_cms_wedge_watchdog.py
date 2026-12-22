#!/usr/bin/env python3
"""Offline unit tests for scripts/mddb/cms-wedge-watchdog.py —
maintenance-flag suppression (card
mddb-wedge-watchdog-canary-io-false-positive).

Simulates the 2026-12-22 23:06 false-positive class: probes fail
(dead-port "IO stall") while the operator maintenance flag is set —
alert/restart/milestone actions must be suppressed while failures
still count. Control runs without the flag must still attempt the
auto-restart, and a stale flag (> MDDB_CMS_MAINTENANCE_FLAG_MAX_AGE_S)
must be ignored. A local HTTP stub verifies the ok path is unchanged.

No network beyond 127.0.0.1, no real systemctl targets (bogus unit
names), no board writes (BOARD_API pointed at a dead port).
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts" / "mddb"
WATCHDOG = SCRIPTS / "cms-wedge-watchdog.py"

DEAD = "http://127.0.0.1:9"  # discard port — connection refused, fast


def load_watchdog(env_extra: dict, name: str):
    """Exec the watchdog fresh with env overrides (constants bind at
    import time, so each scenario needs a new module object)."""
    saved = {k: os.environ.get(k) for k in env_extra}
    os.environ.update(env_extra)
    try:
        spec = importlib.util.spec_from_file_location(name, WATCHDOG)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
        return mod
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def base_env(tmp: Path, health_url: str) -> dict:
    return {
        "MDDB_CMS_HEALTH_URL": health_url,
        "MDDB_CMS_WATCHDOG_STATE": str(tmp / "state.json"),
        "MDDB_CMS_MAINTENANCE_FLAG": str(tmp / "maint-flag"),
        "MDDB_CMS_MAINTENANCE_FLAG_MAX_AGE_S": "100",
        "MDDB_CMS_WATCHDOG_UNIT": "cms-wedge-watchdog-test-bogus.service",
        "MDDB_CMS_BACKUP_UNIT": "cms-wedge-watchdog-test-bogus2.service",
        "BOARD_API": DEAD,
        "MDDB_CMS_PROBE_TIMEOUT_S": "2",
        "MDDB_CMS_WRITE_TIMEOUT_S": "2",
        "MDDB_CMS_STATS_TIMEOUT_S": "2",
        "MDDB_CMS_POST_RESTART_WAIT_S": "1",
        "MDDB_CMS_RESTART_SUBPROC_TIMEOUT_S": "10",
        "MDDB_CMS_ALERT_AFTER": "1",
        "MDDB_CMS_RESTART_AFTER": "2",
    }


def run_main(mod) -> int:
    argv = sys.argv
    sys.argv = ["cms-wedge-watchdog.py"]
    try:
        return mod.main()
    finally:
        sys.argv = argv


def read_state(tmp: Path) -> dict:
    p = tmp / "state.json"
    return json.loads(p.read_text()) if p.exists() else {}


def seed_state(tmp: Path, fails: int = 5) -> None:
    (tmp / "state.json").write_text(json.dumps(
        {"consecutive_failures": fails}))


class MaintenanceFlagTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_flag_absent(self):
        mod = load_watchdog(base_env(self.tmp, f"{DEAD}/health"),
                            "wd_absent")
        self.assertEqual(mod.maintenance_active(), (False, ""))

    def test_flag_fresh(self):
        flag = self.tmp / "maint-flag"
        flag.write_text("fts-reindex job-runs purge\n")
        mod = load_watchdog(base_env(self.tmp, f"{DEAD}/health"),
                            "wd_fresh")
        active, detail = mod.maintenance_active()
        self.assertTrue(active)
        self.assertIn("fts-reindex", detail)

    def test_flag_stale_ignored(self):
        flag = self.tmp / "maint-flag"
        flag.write_text("forgotten\n")
        old = time.time() - 3600  # max age in test env is 100s
        os.utime(flag, (old, old))
        mod = load_watchdog(base_env(self.tmp, f"{DEAD}/health"),
                            "wd_stale")
        active, detail = mod.maintenance_active()
        self.assertFalse(active)
        self.assertIn("stale", detail)


class SuppressionTest(unittest.TestCase):
    """main() end-to-end against dead-port probes (simulated IO stall)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _run_failing(self, with_flag: bool, stale: bool = False):
        env = base_env(self.tmp, f"{DEAD}/health")
        flag = self.tmp / "maint-flag"
        if with_flag:
            flag.write_text("simulated fts-reindex IO window\n")
            if stale:
                old = time.time() - 3600
                os.utime(flag, (old, old))
        seed_state(self.tmp, fails=5)  # already past RESTART_AFTER=2
        mod = load_watchdog(env, f"wd_run_{with_flag}_{stale}")
        rc = run_main(mod)
        return rc, read_state(self.tmp)

    def test_flag_suppresses_restart(self):
        rc, st = self._run_failing(with_flag=True)
        self.assertEqual(rc, 1)  # probes still fail — counted, not hidden
        self.assertEqual(int(st.get("consecutive_failures") or 0), 6)
        self.assertFalse(st.get("episode_restarts"))
        self.assertNotIn("last_restart_at", st)
        self.assertIn("maintenance", st)  # suppression visible in state

    def test_no_flag_restarts(self):
        rc, st = self._run_failing(with_flag=False)
        self.assertEqual(rc, 1)
        # restart was attempted on the bogus unit (systemctl fails, but
        # episode_restarts increments regardless — that IS the signal)
        self.assertEqual(int(st.get("episode_restarts") or 0), 1)
        self.assertIn("last_restart_at", st)

    def test_stale_flag_does_not_suppress(self):
        rc, st = self._run_failing(with_flag=True, stale=True)
        self.assertEqual(rc, 1)
        self.assertEqual(int(st.get("episode_restarts") or 0), 1)


class _OkHandler(BaseHTTPRequestHandler):
    def _ok(self):
        body = b"{}"
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = _ok
    do_POST = _ok

    def log_message(self, *a):
        pass


class OkPathUnchangedTest(unittest.TestCase):
    def test_ok_run_resets_failures(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            srv = ThreadingHTTPServer(("127.0.0.1", 0), _OkHandler)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            try:
                env = base_env(
                    tmp, f"http://127.0.0.1:{srv.server_port}/health")
                seed_state(tmp, fails=4)
                mod = load_watchdog(env, "wd_ok")
                rc = run_main(mod)
                st = read_state(tmp)
            finally:
                srv.shutdown()
        self.assertEqual(rc, 0)
        self.assertEqual(int(st.get("consecutive_failures") or 0), 0)
        self.assertFalse(st.get("episode_restarts"))


if __name__ == "__main__":
    unittest.main()
