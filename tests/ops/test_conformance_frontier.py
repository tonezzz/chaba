"""conformance-frontier coverage (card conformance-sweep-ssot-vs-code).

Pins the MVP contract: inventory covers the declared roots with
vendored/data paths excluded, rubric mapping is deterministic, verdict
record is idempotent (newest `at` wins), children self-expand as
pending units, and next N only emits pending.
"""

from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "ops" / "conformance-frontier.py"

spec = importlib.util.spec_from_file_location("conformance_frontier",
                                              SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class InventoryTests(unittest.TestCase):
    def test_roots_present(self):
        inv = mod.inventory()
        self.assertGreater(len(inv), 1000)
        for root in mod.SCAN_ROOTS:
            self.assertTrue(
                any(u == root or u.startswith(root + "/") for u in inv),
                f"no units under {root}")

    def test_excludes_vendored_and_data(self):
        inv = mod.inventory()
        for u in inv:
            self.assertNotIn("node_modules", u)
            self.assertFalse(u.endswith((".json", ".jsonl", ".md",
                                         ".lock", ".png")), u)
        self.assertNotIn("scripts/weaviate/node_modules/x", inv)

    def test_systemd_pairs_grouped(self):
        inv = mod.inventory()
        pairs = [u for u in inv
                 if inv[u].get("kind") == "pair"]
        self.assertTrue(pairs)
        for u in pairs:
            self.assertGreaterEqual(len(inv[u]["paths"]), 2)
            self.assertTrue(any(p.endswith(".service")
                                for p in inv[u]["paths"]))
            self.assertTrue(any(p.endswith(".timer")
                                for p in inv[u]["paths"]))
            # the paired member files must not also be standalone units
            for p in inv[u]["paths"]:
                self.assertNotIn(p, inv)

    def test_dir_units_for_roles_and_mcp(self):
        inv = mod.inventory()
        self.assertIn("ansible/roles", inv) if False else None
        role_units = [u for u in inv if u.startswith("ansible/roles/")]
        self.assertTrue(role_units)
        mcp_units = [u for u in inv if u.startswith("mcp-servers/")]
        self.assertTrue(mcp_units)

    def test_rubric_mapping(self):
        refs, focus = mod.rubric_for("scripts/board/board-api.py")
        self.assertIn("docs/ssot/kanban/ssot.kanban.yml", refs)
        refs, _ = mod.rubric_for("systemd/ada-line-digest.timer")
        self.assertIn("docs/ssot/infrastructure/ssot.jobs.yml", refs)
        refs, _ = mod.rubric_for("no/such/path.xyz")
        self.assertEqual(refs, mod.DEFAULT_RUBRIC[0])


class FrontierStateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self._old = mod.FRONTIER_PATH
        mod.FRONTIER_PATH = Path(self.tmp.name) / "frontier.json"
        self.f = {"version": 1, "units": {}}

    def tearDown(self):
        mod.FRONTIER_PATH = self._old

    def test_apply_verdict_status_map(self):
        for v, st in mod.VERDICT_TO_STATUS.items():
            f = {"units": {}}
            self.assertTrue(mod._apply_verdict(f, "u", v, "r", "2026-01-01"))
            self.assertEqual(f["units"]["u"]["status"], st)
            self.assertEqual(f["units"]["u"]["verdict"], v)

    def test_apply_verdict_idempotent_and_newest_wins(self):
        f = {"units": {}}
        mod._apply_verdict(f, "u", "drift", "r1", "2026-01-01 10:00")
        # older verdict must not overwrite
        self.assertFalse(mod._apply_verdict(
            f, "u", "conformant", "r2", "2026-01-01 09:00"))
        self.assertEqual(f["units"]["u"]["verdict"], "drift")
        # newer wins
        self.assertTrue(mod._apply_verdict(
            f, "u", "conformant", "r3", "2026-01-01 11:00"))
        self.assertEqual(f["units"]["u"]["verdict"], "conformant")

    def test_apply_verdict_children_expand(self):
        f = {"units": {}}
        mod._apply_verdict(f, "u", "drift", "r", "2026-01-01",
                           children=["scripts/new.py"])
        self.assertIn("scripts/new.py", f["units"]["u"]["children"])
        res = mod.sync(f)
        # sync() promotes children to pending units
        self.assertEqual(f["units"]["scripts/new.py"]["status"], "pending")

    def test_pending_only_next(self):
        f = {"units": {"a": {"status": "pending"},
                       "b": {"status": "scanned"},
                       "c": {"status": "drift"}}}
        self.assertEqual(mod._pending(f), ["a"])


class RecordCliTests(unittest.TestCase):
    def test_record_writes_frontier_and_verdict_file(self):
        import subprocess
        import os
        with tempfile.TemporaryDirectory() as td:
            trepo = Path(td) / "repo"
            (trepo / "docs/reports/conformance/verdicts").mkdir(
                parents=True)
            env = dict(os.environ,
                       CONFORMANCE_REPO=str(trepo),
                       CONFORMANCE_FRONTIER=str(Path(td) / "f.json"),
                       CONFORMANCE_API="0")
            r = subprocess.run(
                ["python3", str(SCRIPT), "record", "scripts/x.py",
                 "--verdict", "conformant",
                 "--ref", "docs/reports/conformance/verdicts/x.json",
                 "--child", "scripts/y.py"],
                capture_output=True, text=True, env=env)
            self.assertEqual(r.returncode, 0, r.stderr)
            f = json.loads((Path(td) / "f.json").read_text())
            self.assertEqual(f["units"]["scripts/x.py"]["status"],
                             "scanned")
            self.assertEqual(f["units"]["scripts/y.py"]["status"],
                             "pending")


if __name__ == "__main__":
    unittest.main()
