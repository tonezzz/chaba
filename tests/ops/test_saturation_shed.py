"""saturation-shed hysteresis tests (OPS-3744)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts/ops/saturation-shed.py"
spec = importlib.util.spec_from_file_location("saturation_shed", SCRIPT)
mod = importlib.util.module_from_spec(spec)
sys.modules["saturation_shed"] = mod
spec.loader.exec_module(mod)

POLICY = {
    "load_per_core_enter": 1.5,
    "load_per_core_exit": 1.0,
    "enter_samples": 2,
    "exit_samples": 3,
}


class Evaluate(unittest.TestCase):
    def test_enters_only_after_consecutive_hot_samples(self):
        st = mod.evaluate(POLICY, 6.0, 4, {})
        self.assertFalse(st["active"])
        self.assertEqual(st["enter_streak"], 1)
        st = mod.evaluate(POLICY, 6.0, 4, st)
        self.assertTrue(st["active"])
        self.assertEqual(st["event"], "entered")

    def test_hot_sample_gap_resets_enter_streak(self):
        st = mod.evaluate(POLICY, 6.0, 4, {})
        st = mod.evaluate(POLICY, 2.0, 4, st)
        self.assertEqual(st["enter_streak"], 0)
        st = mod.evaluate(POLICY, 6.0, 4, st)
        self.assertFalse(st["active"])

    def test_clears_only_after_sustained_cooldown(self):
        st = {"active": True}
        st = mod.evaluate(POLICY, 4.0, 4, st)   # exactly 1.0/core
        self.assertTrue(st["active"])
        self.assertEqual(st["exit_streak"], 1)
        st = mod.evaluate(POLICY, 4.0, 4, st)
        self.assertTrue(st["active"])
        st = mod.evaluate(POLICY, 4.0, 4, st)
        self.assertFalse(st["active"])
        self.assertEqual(st["event"], "cleared")

    def test_hot_sample_while_active_resets_exit_streak(self):
        st = {"active": True, "exit_streak": 2}
        st = mod.evaluate(POLICY, 6.0, 4, st)
        self.assertTrue(st["active"])
        self.assertEqual(st["exit_streak"], 0)


if __name__ == "__main__":
    unittest.main()
