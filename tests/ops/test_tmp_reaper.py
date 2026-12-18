"""Tests for scripts/ops/tmp-reaper.py — tier classification and the
protected-prefix list (snap-private-tmp gap, 2026-12-18 tony_dell
rc=1 consec=6: snapd's root-owned /tmp/snap-private-tmp aged past the
generic TTL, every delete failed EACCES, and the unit failed forever)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "ops" / "tmp-reaper.py"

spec = importlib.util.spec_from_file_location("tmp_reaper", SCRIPT)
mod = importlib.util.module_from_spec(spec)
sys.modules["tmp_reaper"] = mod
spec.loader.exec_module(mod)


class TierOf(unittest.TestCase):
    def test_job_patterns_are_pattern_tier(self):
        for name in ("dispatch-wt-abc", "devin-task-1", "takeout-x-9",
                     "pytest-of-tony", "chaba-foo", "bnb0.46.1",
                     "tmp.abc123"):
            self.assertEqual(mod.tier_of(name), "pattern", name)

    def test_snap_private_tmp_protected(self):
        # snapd private /tmp — root-owned drwx------, never job scratch
        self.assertIsNone(mod.tier_of("snap-private-tmp"))
        self.assertIsNone(mod.tier_of("snap.foo"))
        self.assertIsNone(mod.tier_of("systemd-private-abc-svc-x"))

    def test_dot_entries_and_unknowns(self):
        self.assertIsNone(mod.tier_of(".X11-unix"))
        self.assertIsNone(mod.tier_of(".hidden"))
        self.assertEqual(mod.tier_of("random-scratch"), "generic")
        self.assertEqual(mod.tier_of("old-download.zip"), "generic")


class SafeDelete(unittest.TestCase):
    def test_vanished_path_is_already_gone_not_failed(self):
        # entry deleted by its owner between iterdir() and unlink()
        # must not count as failed (rc=1 flap, 2026-12-18 tony_dell)
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ok, why = mod.safe_delete(root / "ghost", root)
        self.assertTrue(ok)
        self.assertEqual(why, "already-gone")

    def test_outside_root_refused(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "root"
            root.mkdir()
            ok, why = mod.safe_delete(Path(td), root)
        self.assertFalse(ok)
        self.assertEqual(why, "outside-root")


if __name__ == "__main__":
    unittest.main()
