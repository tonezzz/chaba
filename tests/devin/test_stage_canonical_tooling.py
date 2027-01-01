"""Tests for scripts/devin/stage-canonical-tooling.py.

Card runner-drift-sensor-mismatch-deploy-runn-cbb798: converge
playbooks must stage manifest sources at origin/master — the same
reference runner-fleet-health.py's bootstrap audit judges against —
not the controller's possibly-stale worktree. These tests build a
tiny git repo, commit canonical bytes, then dirty the worktree and
assert the stage still serves the committed bytes.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "devin" / "stage-canonical-tooling.py"
MANIFEST_REL = "scripts/devin/runner-tooling.manifest.json"


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True,
                   capture_output=True)


class StageCanonicalTooling(unittest.TestCase):

    def _repo(self, td: str) -> Path:
        repo = Path(td) / "repo"
        (repo / "scripts/devin").mkdir(parents=True)
        (repo / "scripts/devin/tool-a.py").write_text("canonical-a\n")
        (repo / "scripts/ops").mkdir(parents=True)
        (repo / "scripts/ops/bin-b.sh").write_text("canonical-b\n")
        manifest = {
            "tools": {
                "tool-a": {"source": "scripts/devin/tool-a.py",
                           "dest": "tool-a", "sha256": "x" * 64},
            },
            "deploys": {
                "bin-b": {"source": "scripts/ops/bin-b.sh",
                          "dest": "bin-b", "deploy": "manual",
                          "hosts": ["h1"]},
                "ansible-covered": {
                    "source": "scripts/ops/bin-b.sh",
                    "dest": "bin-c", "deploy": "ansible:base",
                    "hosts": ["h1"]},
            },
        }
        (repo / MANIFEST_REL).write_text(json.dumps(manifest))
        _git(repo, "init", "-q", "-b", "master")
        _git(repo, "add", "-A")
        _git(repo, "-c", "user.email=t@t", "-c", "user.name=t",
             "commit", "-qm", "init")
        # no real remote — point refs/remotes/origin/master at HEAD
        _git(repo, "update-ref", "refs/remotes/origin/master", "HEAD")
        return repo

    def _run(self, repo: Path, kind: str, stage_dir: Path) -> dict:
        r = subprocess.run(
            [sys.executable, str(SCRIPT), "--repo", str(repo),
             "--kind", kind, "--stage-dir", str(stage_dir)],
            capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_stages_origin_master_bytes_not_worktree(self):
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo(td)
            # dirty the worktree AFTER the canonical commit — a stale
            # or diverged controller checkout must not leak through.
            (repo / "scripts/devin/tool-a.py").write_text("stale-worktree\n")
            stage = Path(td) / "stage"
            out = self._run(repo, "tools", stage)
            self.assertTrue(out["ok"])
            self.assertTrue(out["canonical"])
            self.assertEqual(out["staged"], 1)
            self.assertEqual(out["fallback"], [])
            self.assertEqual(out["missing"], [])
            self.assertEqual(
                (stage / "scripts/devin/tool-a.py").read_text(),
                "canonical-a\n")
            # manifest itself is staged at origin/master too
            self.assertTrue((stage / MANIFEST_REL).is_file())
            self.assertEqual(out["manifest"]["tools"]["tool-a"]["dest"],
                             "tool-a")

    def test_deploys_kind_filters_registry(self):
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo(td)
            stage = Path(td) / "stage"
            out = self._run(repo, "deploys", stage)
            self.assertTrue(out["ok"])
            # only the manual+scripts/ entry stages; the ansible-covered
            # entry is filtered out (same predicate as the playbook).
            self.assertEqual(out["staged"], 1)
            self.assertTrue((stage / "scripts/ops/bin-b.sh").is_file())

    def test_worktree_fallback_for_unpushed_path(self):
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo(td)
            # origin/master manifest references tool-local.py, but the
            # blob was never committed there — only the worktree has
            # it (branch-local addition / scratch checkout). The stage
            # must serve worktree bytes and flag the fallback.
            m = json.loads((repo / MANIFEST_REL).read_text())
            m["tools"]["tool-local"] = {
                "source": "scripts/devin/tool-local.py",
                "dest": "tool-local", "sha256": "y" * 64}
            (repo / MANIFEST_REL).write_text(json.dumps(m))
            _git(repo, "add", MANIFEST_REL)
            _git(repo, "-c", "user.email=t@t", "-c", "user.name=t",
                 "commit", "-qm", "manifest wants local tool")
            _git(repo, "update-ref", "refs/remotes/origin/master", "HEAD")
            (repo / "scripts/devin/tool-local.py").write_text("local\n")
            stage = Path(td) / "stage"
            out = self._run(repo, "tools", stage)
            self.assertTrue(out["ok"])
            self.assertTrue(out["canonical"])
            self.assertIn("scripts/devin/tool-local.py", out["fallback"])
            self.assertEqual(out["missing"], [])
            self.assertEqual(
                (stage / "scripts/devin/tool-local.py").read_text(),
                "local\n")

    def test_missing_source_reported(self):
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo(td)
            # corrupt the manifest in the worktree only is not enough —
            # commit a manifest pointing at a nonexistent source.
            m = json.loads((repo / MANIFEST_REL).read_text())
            m["tools"]["ghost"] = {"source": "scripts/devin/ghost.py",
                                   "dest": "ghost", "sha256": "z" * 64}
            (repo / MANIFEST_REL).write_text(json.dumps(m))
            _git(repo, "add", "-A")
            _git(repo, "-c", "user.email=t@t", "-c", "user.name=t",
                 "commit", "-qm", "ghost")
            _git(repo, "update-ref", "refs/remotes/origin/master", "HEAD")
            stage = Path(td) / "stage"
            out = self._run(repo, "tools", stage)
            self.assertTrue(out["ok"])
            self.assertIn("scripts/devin/ghost.py", out["missing"])
            self.assertEqual(out["staged"], 1)  # tool-a only

    def test_cached_second_run(self):
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo(td)
            stage = Path(td) / "stage"
            first = self._run(repo, "tools", stage)
            second = self._run(repo, "tools", stage)
            self.assertNotIn("cached", first)
            self.assertTrue(second.get("cached"))
            self.assertEqual(second["staged"], first["staged"])


if __name__ == "__main__":
    unittest.main()
