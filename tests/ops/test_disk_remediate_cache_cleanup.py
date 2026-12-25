"""MED-3305 disk-remediate explicit cache cleanup coverage.

The safety-critical HF rule is embedded in the Ansible playbook, so these
tests execute the shipped shell snippets against a temporary cache layout:
real blob files with missing/empty .refs are pruned; shard directories,
referenced blobs, and fresh downloads are not.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
PLAYBOOK = REPO / "ansible" / "playbooks" / "disk-remediate.yml"


def load_tasks():
    data = yaml.safe_load(PLAYBOOK.read_text())
    return {t.get("name", ""): t for t in data[0]["tasks"]}


def render_shell(script: str, home: Path) -> str:
    return (script
            .replace("{{ disk_home }}", str(home))
            .replace("{{ disk_hf_orphan_min_age_days | int }}", "1"))


class DiskRemediateCacheCleanupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tasks = load_tasks()

    def task(self, fragment):
        for name, task in self.tasks.items():
            if fragment in name:
                return task
        self.fail(f"task containing {fragment!r} not found")

    def shell_for(self, fragment):
        task = self.task(fragment)
        return task["ansible.builtin.shell"]

    def make_hf_fixture(self, root: Path):
        blobs = root / ".cache" / "huggingface" / "hub" / "blobs" / "aa"
        blobs.mkdir(parents=True)
        old = time.time() - 3 * 86400

        referenced = blobs / ("a" * 64)
        referenced.write_bytes(b"referenced")
        (blobs / (referenced.name + ".refs")).write_text(
            "models--x--y/blobs/ref\n")
        orphan = blobs / ("b" * 64)
        orphan.write_bytes(b"orphan")
        (blobs / (orphan.name + ".refs")).write_text("")
        (blobs / (orphan.name + ".lock")).write_text("")
        fresh = blobs / ("c" * 64)
        fresh.write_bytes(b"fresh-download")

        for p in (referenced, orphan,
                  blobs / (referenced.name + ".refs"),
                  blobs / (orphan.name + ".refs"),
                  blobs / (orphan.name + ".lock")):
            os.utime(p, (old, old))
        return blobs, referenced, orphan, fresh

    def test_hf_scan_counts_only_old_unreferenced_real_blob_files(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            _blobs, _referenced, orphan, _fresh = self.make_hf_fixture(home)
            script = render_shell(
                self.shell_for("Scan HF v1 cache"), home)
            out = subprocess.run(["bash", "-c", script], text=True,
                                 capture_output=True)
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertIn("HF_ORPHAN_COUNT=1", out.stdout)
            self.assertIn(str(orphan), out.stdout)
            orphan_lines = [line for line in out.stdout.splitlines()
                            if line.startswith("HF_ORPHAN ")]
            self.assertEqual(len(orphan_lines), 1)
            self.assertNotIn(str(_referenced), orphan_lines[0])
            self.assertNotIn(str(_fresh), orphan_lines[0])

    def test_hf_prune_removes_orphan_and_sidecars_only(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            blobs, referenced, orphan, fresh = self.make_hf_fixture(home)
            script = render_shell(
                self.shell_for("Prune unreferenced HF v1"), home)
            out = subprocess.run(["bash", "-c", script], text=True,
                                 capture_output=True)
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertFalse(orphan.exists())
            self.assertFalse(Path(str(orphan) + ".refs").exists())
            self.assertFalse(Path(str(orphan) + ".lock").exists())
            self.assertTrue(referenced.exists())
            self.assertTrue(fresh.exists())
            self.assertTrue(blobs.parent.exists())
            self.assertTrue(blobs.exists())  # shard dir is never removed

    def test_explicit_cache_gates_and_uv_fallback_are_encoded(self):
        for fragment in ("Prune uv cache", "Purge pip cache",
                         "Clean go-build cache", "Clean npm cache",
                         "Prune pnpm store"):
            whens = self.task(fragment)["when"]
            self.assertIn("disk_user_cache_apply | bool", whens[0], fragment)
        hf_when = self.task("Prune unreferenced HF v1")["when"]
        self.assertIn("disk_explicit_cache_cleanup | bool", hf_when)
        self.assertIn("disk_remediate_apply | bool", hf_when)
        self.assertIn("(disk_hf_orphan_count | int) > 0", hf_when)
        locate = self.shell_for("Locate available cleanup tools")
        self.assertIn(".local/bin/uv", locate)

    def test_npm_npx_cleanup_is_exact_fixed_cache_path(self):
        task = self.task("Remove npm npx cache")
        self.assertEqual(task["ansible.builtin.file"]["path"],
                         "{{ disk_home }}/.npm/_npx")
        self.assertEqual(task["ansible.builtin.file"]["state"], "absent")
        self.assertIn("disk_user_cache_apply | bool", task["when"])


if __name__ == "__main__":
    unittest.main()
