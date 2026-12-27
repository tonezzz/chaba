"""Unit tests for ollama-embed-spin-guard — streak, restart, alert."""

from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "ops" / "ollama-embed-spin-guard.py"

spec = importlib.util.spec_from_file_location("ollama_embed_spin_guard", SCRIPT)
mod = importlib.util.module_from_spec(spec)
sys.modules["ollama_embed_spin_guard"] = mod
spec.loader.exec_module(mod)


class SpinGuard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = str(Path(self.tmp.name) / "state.json")
        self._orig = (mod.find_embed_runners, mod.established_conns,
                      mod.sample_cpu_pct, mod.restart_ollama, mod.file_inbox)
        self.runners = [(123, "llama-server --embedding")]
        self.conns = 0
        self.pct = 100.0
        self.restarts = []
        self.inbox = []
        mod.find_embed_runners = lambda: list(self.runners)
        mod.established_conns = lambda: self.conns
        mod.sample_cpu_pct = lambda pid, s: self.pct
        mod.restart_ollama = lambda: (self.restarts.append(1) or True,
                                      "restarted, unit active")
        mod.file_inbox = lambda text, priority="high": (
            self.inbox.append(text) or True)
        mod.MIN_STREAK = 2

    def tearDown(self):
        (mod.find_embed_runners, mod.established_conns, mod.sample_cpu_pct,
         mod.restart_ollama, mod.file_inbox) = self._orig
        self.tmp.cleanup()

    def run_main(self, *extra):
        argv = ["ollama-embed-spin-guard.py", "--state", self.state,
                "--board-api", "http://board.invalid", *extra]
        orig = sys.argv
        sys.argv = argv
        try:
            return mod.main()
        finally:
            sys.argv = orig

    def test_idle_hot_runner_restarts_after_min_streak(self):
        self.assertEqual(self.run_main("--apply"), 0)
        self.assertEqual(self.restarts, [])  # 1/2 streak — not yet
        self.assertEqual(self.run_main("--apply"), 0)
        self.assertEqual(len(self.restarts), 1)
        self.assertEqual(len(self.inbox), 1)
        self.assertIn("restarted", self.inbox[0])

    def test_live_connections_reset_streak(self):
        self.run_main("--apply")
        self.conns = 2
        self.run_main("--apply")
        self.conns = 0
        self.run_main("--apply")
        self.assertEqual(self.restarts, [])

    def test_cool_runner_and_no_runner_are_clean(self):
        self.pct = 10.0
        self.run_main("--apply")
        self.runners = []
        self.run_main("--apply")
        self.assertEqual(self.restarts, [])
        self.assertEqual(self.inbox, [])

    def test_report_only_alerts_without_restart(self):
        self.run_main()
        self.run_main()
        self.assertEqual(self.restarts, [])
        self.assertEqual(len(self.inbox), 1)
        self.assertIn("systemctl --user restart", self.inbox[0])


if __name__ == "__main__":
    unittest.main()
