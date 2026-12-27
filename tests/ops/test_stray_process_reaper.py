"""Unit tests for stray-process-reaper — detection rules + pty scoping."""

from __future__ import annotations

import importlib.util
import os
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "ops" / "stray-process-reaper.py"

spec = importlib.util.spec_from_file_location("stray_process_reaper", SCRIPT)
mod = importlib.util.module_from_spec(spec)
sys.modules["stray_process_reaper"] = mod
spec.loader.exec_module(mod)

HZ = os.sysconf("SC_CLK_TCK")
NOW = 100000.0


def proc(ppid, age_s, cpu_pct, cmd):
    return {"ppid": ppid, "ticks": int(cpu_pct / 100.0 * age_s * HZ),
            "start": int((NOW - age_s) * HZ), "cmd": cmd}


class ScanRules(unittest.TestCase):
    def run_scan(self, table):
        orig = mod._proc_table
        mod._proc_table = lambda: table
        try:
            return mod.scan(now=NOW)
        finally:
            mod._proc_table = orig

    def test_clean_short_child_and_slow_long_child(self):
        table = {
            10: proc(1, 30000, 0.1, "opencode-pty daemon --name x"),
            11: proc(10, 60, 90.0, "/tmp/opencode/venv/bin/python -"),
            12: proc(10, 7200, 5.0, "/usr/bin/python3 slow-background.py"),
        }
        self.assertEqual(self.run_scan(table), [])

    def test_long_high_cpu_pty_child_is_flagged(self):
        cmd = "/tmp/opencode/venv/bin/python -"
        table = {
            10: proc(1, 40000, 0.0, "opencode-pty daemon --name x"),
            20: proc(10, 40000, 0.0, "bash -c echo waiting"),
            21: proc(20, 38800, 82.0, cmd),
        }
        findings = self.run_scan(table)
        self.assertEqual([f[0] for f in findings], [21])
        self.assertEqual(findings[0][4], "long-pty-child")
        # deeper child (21) sorts before its wrapper (20) when both flag
        table[20] = proc(10, 38800, 10.0, "/bin/bash -c sleep")
        findings = self.run_scan(table)
        self.assertEqual([f[0] for f in findings], [21])

    def test_recursive_home_scan_flags_wrapper_early(self):
        cmd = ("/bin/bash -c F=$(find /home/tony -maxdepth 8 ...); "
               "python - <<'EOF' f = glob.glob('/home/tony/**/*.xls', "
               "recursive=True) EOF")
        table = {
            10: proc(1, 40000, 0.0, "opencode-pty daemon --name x"),
            30: proc(10, 700, 0.0, cmd),
        }
        findings = self.run_scan(table)
        self.assertEqual([(f[0], f[4]) for f in findings],
                         [(30, "recursive-home-scan")])

    def test_non_pty_long_cpu_process_is_ignored(self):
        table = {
            40: proc(1, 40000, 99.0, "/usr/bin/python3 busy-not-pty.py"),
            41: proc(1, 40000, 0.0, "opencode-pty daemon --name y"),
        }
        self.assertEqual(self.run_scan(table), [])


class ApplyMinAge(unittest.TestCase):
    def test_parse_duration(self):
        self.assertEqual(mod.parse_duration("4h"), 14400)
        self.assertEqual(mod.parse_duration("90m"), 5400)
        self.assertEqual(mod.parse_duration("30s"), 30)
        self.assertEqual(mod.parse_duration("3600"), 3600)
        self.assertEqual(mod.parse_duration("0"), 0)

    def test_apply_targets_splits_by_age(self):
        findings = [
            (21, 20, 14440, 82.0, "long-pty-child", 2, "python -"),
            (30, 10, 700, 0.0, "recursive-home-scan", 1, "bash -c glob"),
        ]
        eligible, held = mod.apply_targets(findings, 14400)
        self.assertEqual([f[0] for f in eligible], [21])
        self.assertEqual([f[0] for f in held], [30])

    def test_main_holds_younger_findings_even_with_apply(self):
        import io
        import tempfile
        calls = []
        findings = [
            (21, 20, 14440, 82.0, "long-pty-child", 2, "python -"),
            (30, 10, 700, 0.0, "recursive-home-scan", 1, "bash -c glob"),
        ]
        with tempfile.TemporaryDirectory() as td:
            state = str(Path(td) / "state.json")
            orig = (mod.scan, mod.apply_kills, mod.file_inbox, sys.argv,
                    sys.stdout)
            mod.scan = lambda: findings
            mod.apply_kills = lambda fs, grace: calls.append([f[0] for f in fs]) or True
            mod.file_inbox = lambda text, priority="high": True
            sys.argv = ["stray-process-reaper.py", "--apply",
                        "--apply-min-age", "4h", "--state", state]
            sys.stdout = io.StringIO()
            try:
                rc = mod.main()
            finally:
                (mod.scan, mod.apply_kills, mod.file_inbox, sys.argv,
                 sys.stdout) = orig
        self.assertEqual(rc, 0)
        # only the 4h+ finding was terminated; the 700s scan was held
        self.assertEqual(calls, [[21]])


if __name__ == "__main__":
    unittest.main()
