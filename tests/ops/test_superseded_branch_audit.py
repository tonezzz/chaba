"""Tests for superseded-branch-audit — content-diff classification of
unmerged branches (merged | superseded-by-content | genuinely-unmerged |
dirty-worktree) closing the dispatch-merged-branch-prune rev-count gap.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts/ops/superseded-branch-audit.py"

spec = importlib.util.spec_from_file_location(
    "superseded_branch_audit", SCRIPT)
mod = importlib.util.module_from_spec(spec)
sys.modules["superseded_branch_audit"] = mod
spec.loader.exec_module(mod)


def git(repo: Path, *args: str) -> str:
    r = subprocess.run(["git", "-C", str(repo), *args],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, f"git {' '.join(args)}: {r.stderr}"
    return r.stdout.strip()


class Fixture(unittest.TestCase):
    """Bare 'origin' + clone-shaped repo exercising every class."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        t = Path(cls.tmp.name)
        cls.repo = t / "repo"
        cls.repo.mkdir()
        git(cls.repo, "init", "-q", "-b", "master", ".")
        git(cls.repo, "config", "user.email", "t@t")
        git(cls.repo, "config", "user.name", "t")
        (cls.repo / "f.txt").write_text("base\n")
        git(cls.repo, "add", "-A")
        git(cls.repo, "commit", "-qm", "init")
        git(t, "clone", "-q", "--bare", str(cls.repo), str(t / "origin.git"))
        git(cls.repo, "remote", "add", "origin", str(t / "origin.git"))
        git(cls.repo, "push", "-qu", "origin", "master")

        # feat-patch-equiv: same diff lands upstream as a different commit
        git(cls.repo, "checkout", "-qb", "feat-same-patch", "master")
        (cls.repo / "p.txt").write_text("patchA\n")
        git(cls.repo, "add", "-A")
        git(cls.repo, "commit", "-qm", "patch equiv work")
        cls.patch_equiv_sha = git(cls.repo, "rev-parse", "HEAD")
        git(cls.repo, "checkout", "-q", "master")
        git(cls.repo, "cherry-pick", "-n", cls.patch_equiv_sha)
        git(cls.repo, "commit", "-qm", "same patch landed via PR (#333)")
        git(cls.repo, "push", "-qu", "origin", "master")

        # feat-squash: two commits squashed into one upstream commit
        git(cls.repo, "checkout", "-qb", "feat-squash", "master")
        (cls.repo / "d").mkdir(exist_ok=True)
        (cls.repo / "d" / "1").write_text("x\n")
        git(cls.repo, "add", "-A")
        git(cls.repo, "commit", "-qm", "squash part1")
        (cls.repo / "d" / "2").write_text("y\n")
        git(cls.repo, "add", "-A")
        git(cls.repo, "commit", "-qm", "squash part2")
        git(cls.repo, "checkout", "-q", "master")
        git(cls.repo, "checkout", "-qb", "tmp-sq", "feat-squash")
        git(cls.repo, "reset", "-q", "--soft",
            git(cls.repo, "merge-base", "master", "feat-squash"))
        git(cls.repo, "commit", "-qm", "squash all (#222)")
        git(cls.repo, "checkout", "-q", "master")
        git(cls.repo, "merge", "-q", "--ff-only", "tmp-sq")
        git(cls.repo, "branch", "-qD", "tmp-sq")
        git(cls.repo, "push", "-qu", "origin", "master")

        # feat-real: genuinely unmerged
        git(cls.repo, "checkout", "-qb", "feat-real", "master")
        (cls.repo / "z.txt").write_text("z\n")
        git(cls.repo, "add", "-A")
        git(cls.repo, "commit", "-qm", "real work")

        # feat-dirty: clean branch + dirty linked worktree
        git(cls.repo, "checkout", "-qb", "feat-dirty", "master")
        git(cls.repo, "checkout", "-q", "master")
        cls.wt = t / "wt-dirty"
        git(cls.repo, "worktree", "add", "-q", str(cls.wt), "feat-dirty")
        (cls.wt / "dirty.txt").write_text("dirty\n")

        # feat-merged: normal merge
        git(cls.repo, "checkout", "-qb", "feat-merged", "master")
        (cls.repo / "m.txt").write_text("m\n")
        git(cls.repo, "add", "-A")
        git(cls.repo, "commit", "-qm", "merged-work")
        git(cls.repo, "checkout", "-q", "master")
        git(cls.repo, "merge", "-q", "--no-ff", "feat-merged", "-m", "mergeit")
        git(cls.repo, "push", "-qu", "origin", "master")
        git(cls.repo, "checkout", "-q", "master")

        cls.base = "origin/master"

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def ctx(self) -> dict:
        return {"upstream_scan": 200, "max_patch_commits": 200,
                "deadline": 1e15, "pid_map": None}

    def classify(self, ref: str, wt: dict | None = None) -> dict:
        return mod.classify_ref(
            "testrepo", self.repo, self.base, ref, "local", wt,
            set(), self.ctx())

    def test_patch_equivalent_is_superseded(self):
        b = self.classify("feat-same-patch")
        self.assertEqual(b["class"], "superseded-by-content")
        # merge is a tree no-op here, so tree-merge is the primary proof;
        # the per-commit patch-id evidence still resolves the landing.
        self.assertEqual(b["method"], "tree-merge")
        prs = [e.get("pr") for e in b["superseded_by"]]
        self.assertIn(333, prs)

    def test_patch_equiv_function_direct(self):
        ctx = self.ctx()
        matched, ev, _ = mod.patch_equiv_evidence(
            self.repo, self.base, "feat-same-patch", 1, ctx)
        self.assertTrue(matched)
        self.assertEqual(ev[0]["pr"] if "pr" in ev[0] else
                         mod.extract_pr(ev[0]["subject"]), 333)

    def test_squash_landing_is_superseded(self):
        b = self.classify("feat-squash")
        self.assertEqual(b["class"], "superseded-by-content")
        self.assertEqual(b["method"], "tree-merge")
        prs = [e.get("pr") for e in b["superseded_by"]]
        self.assertIn(222, prs)

    def test_real_work_is_unmerged(self):
        b = self.classify("feat-real")
        self.assertEqual(b["class"], "genuinely-unmerged")
        self.assertEqual(b["ahead"], 1)

    def test_merged_branch(self):
        b = self.classify("feat-merged")
        self.assertEqual(b["class"], "merged")

    def test_dirty_worktree_overrides(self):
        b = self.classify("feat-dirty", wt={"path": str(self.wt),
                                            "locked": False})
        self.assertEqual(b["class"], "dirty-worktree")
        self.assertEqual(b["content_class"], "merged")
        self.assertTrue(b["dirty"])

    def test_run_deadline_aborts_patch_scan(self):
        ctx = self.ctx()
        ctx["run_deadline"] = 0.0  # epoch — already past
        matched, ev, note = mod.patch_equiv_evidence(
            self.repo, self.base, "feat-same-patch", 1, ctx)
        self.assertFalse(matched)
        self.assertIn("deadline", note)

    def test_audit_repo_deadline_marks_refs_skipped(self):
        res = mod.audit_repo("testrepo", self.repo, "master", set(),
                             Path(self.tmp.name), True, True,
                             200, 200, 0.0)
        self.assertIsNone(res["skipped"])
        self.assertTrue(res["branches"])
        self.assertTrue(all(b["class"] == "skipped" and
                            b["method"] == "deadline"
                            for b in res["branches"]))


class RepoList(unittest.TestCase):
    def test_load_repos_dedupes_alias_paths(self):
        # ada-pi is a legacy alias for ada-voice's path in the bundled
        # fallback — hosts without repos.conf must not audit it twice.
        with tempfile.TemporaryDirectory() as td:
            conf = Path(td) / "repos.conf"
            conf.write_text(
                "# comment\n"
                "aaa /tmp/alias-target main\n"
                "bbb /tmp/alias-target main\n"
                "ccc /tmp/other-repo main\n")
            rows = mod.load_repos(conf)
        self.assertEqual([r[0] for r in rows], ["aaa", "ccc"])


class Report(unittest.TestCase):
    def test_digest_renders(self):
        report = {
            "host": "h", "generated_at": "t", "git_version": "g",
            "summary": {"repos": 1, "refs": 1, "errors": 0,
                        "classes": {"superseded-by-content": 1}},
            "repos": [{"name": "r", "branches": [{
                "repo": "r", "ref": "b", "scope": "local",
                "base": "origin/master", "ahead": 1, "class":
                "superseded-by-content", "method": "git-cherry",
                "commits": [{"sha": "a" * 40, "subject": "s"}],
                "superseded_by": [{"sha": "b" * 40, "subject": "u (#9)",
                                   "via": "patch-id", "pr": 9}],
            }]}],
        }
        md = mod.render_digest(report)
        self.assertIn("Superseded-by-content candidates", md)
        self.assertIn("PR #9", md)


if __name__ == "__main__":
    unittest.main()
