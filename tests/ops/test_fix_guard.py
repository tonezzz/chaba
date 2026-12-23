"""fix-guard merge-revert detection (card merge-revert-fix-loss-detector,
OPS-2706 option c).

Builds throwaway git repos and replays the 2026-12-19 incident shape:
a fix commit lands lines on master, a dispatch-style branch merges in
with a resolution that takes the pre-fix side, and the guard must flag
the dropped lines — while clean merges, non-fix commits, out-of-scope
paths and generated files must not.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
FG = REPO / "scripts/ops/fix-guard.py"


def _load():
    spec = importlib.util.spec_from_file_location("fix_guard", FG)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["fix_guard"] = mod
    spec.loader.exec_module(mod)
    return mod


fg = _load()

SINCE = "2000-01-01T00:00:00+00:00"
F_JOBS = "docs/ssot/infrastructure/ssot.jobs.yml"
F_SCRIPT = "scripts/deploy-thing.sh"


def _git(repo: Path, *args: str) -> str:
    r = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True, text=True, timeout=30)
    if r.returncode != 0:
        raise AssertionError(
            f"git {' '.join(args)} rc={r.returncode}: {r.stderr.strip()}")
    return r.stdout


def _write(repo: Path, rel: str, text: str) -> None:
    p = repo / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)


def _commit(repo: Path, msg: str, *paths: str) -> str:
    _git(repo, "add", *paths)
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t",
         "commit", "-q", "-m", msg)
    return _git(repo, "rev-parse", "HEAD").strip()


class Repo:
    """master + side branch fixture. The side branch rewrites both
    scoped files, so any master-side edit to them conflicts — the
    merge helper resolves explicitly like a human would."""

    SIDE_FILES = (F_JOBS, F_SCRIPT)

    def __init__(self, case: unittest.TestCase):
        self._tmp = tempfile.TemporaryDirectory()
        case.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name)
        _git(self.path, "-c", "init.defaultBranch=master", "init", "-q")
        _write(self.path, F_JOBS,
               "jobs:\n  - id: job-a\n    exec: /bin/true-v1\n")
        _write(self.path, F_SCRIPT, "#!/bin/sh\necho v1\n")
        _commit(self.path, "base", F_JOBS, F_SCRIPT)
        # side branch edits the same files (pre-fix content)
        _git(self.path, "checkout", "-q", "-b", "side")
        _write(self.path, F_JOBS,
               "jobs:\n  - id: job-a\n    exec: /bin/true-v1\n"
               "    note: side-edit\n")
        _write(self.path, F_SCRIPT, "#!/bin/sh\necho side\n")
        _commit(self.path, "side work", F_JOBS, F_SCRIPT)
        _git(self.path, "checkout", "-q", "master")

    def on_side(self, fn):
        """Run fn() with HEAD on the side branch, then return to
        master. Commits inside fn land on side."""
        _git(self.path, "checkout", "-q", "side")
        try:
            fn()
        finally:
            _git(self.path, "checkout", "-q", "master")

    def fix(self, rel: str, line: str, msg: str = "fix: add line"):
        p = self.path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a") as fh:
            fh.write(line if line.endswith("\n") else line + "\n")
        return _commit(self.path, msg, rel)

    def merge(self, take=(), msg: str = "merge side"):
        """Merge 'side' into master (--no-ff). `take` lists repo paths
        resolved to the SIDE version — the incident shape where the
        resolver took the pre-fix side. Empty = keep git's resolution
        (requires no leftover conflicts)."""
        r = subprocess.run(
            ["git", "-C", str(self.path), "merge", "--no-ff",
             "--no-commit", "side"],
            capture_output=True, text=True, timeout=30)
        if r.returncode not in (0, 1):
            raise AssertionError(f"merge failed: {r.stderr.strip()}")
        for rel in take:
            _git(self.path, "checkout", "side", "--", rel)
        # remaining unmerged paths keep master's version
        unmerged = _git(self.path, "diff", "--name-only",
                        "--diff-filter=U").split()
        for rel in unmerged:
            if rel not in take:
                _git(self.path, "checkout", "--ours", "--", rel)
        _git(self.path, "add", "-A")
        _git(self.path, "-c", "user.name=t", "-c", "user.email=t@t",
             "commit", "-q", "-m", msg)
        return _git(self.path, "rev-parse", "HEAD").strip()

    def analyze(self, **kw):
        args = dict(ref="master", since=SINCE, max_merges=60,
                    max_side=400, all_commits=False)
        args.update(kw)
        return fg.analyze(self.path, **args)


class AnalyzeTest(unittest.TestCase):
    def test_reverting_merge_is_flagged(self):
        repo = Repo(self)
        repo.fix(F_JOBS, "    exec: /opt/fixed-sync --alert")
        repo.fix(F_SCRIPT, "echo fixed-line")
        msha = repo.merge(take=repo.SIDE_FILES)
        findings = repo.analyze()
        self.assertEqual(len(findings), 2)
        by_file = {f["file"]: f for f in findings}
        self.assertIn(F_JOBS, by_file)
        self.assertIn(F_SCRIPT, by_file)
        f = by_file[F_JOBS]
        self.assertEqual(f["merge"], msha)
        self.assertIn("    exec: /opt/fixed-sync --alert", f["dropped"])
        self.assertEqual(f["dropped_count"], 1)
        self.assertEqual(len(f["fix_commits"]), 1)
        self.assertEqual(f["still_missing_tip"], 1)

    def test_clean_merge_not_flagged(self):
        repo = Repo(self)
        repo.fix(F_JOBS, "    exec: /opt/fixed-sync --alert")
        repo.merge()
        self.assertEqual(repo.analyze(), [])

    def test_non_fix_commit_not_protected(self):
        repo = Repo(self)
        repo.fix(F_JOBS, "    exec: /opt/churn-line", msg="chore: tweak")
        repo.merge(take=repo.SIDE_FILES)
        self.assertEqual(repo.analyze(), [])
        # broad mode treats every side commit as a fix
        findings = repo.analyze(all_commits=True)
        self.assertEqual(len(findings), 1)
        self.assertIn("    exec: /opt/churn-line",
                      findings[0]["dropped"])

    def test_out_of_scope_file_ignored(self):
        repo = Repo(self)
        repo.fix("docs/ssot/other.yml", "key: fixed-value",
                 msg="fix: yaml tweak")
        # merge must drop it: rewrite the file on side pre-fix
        def side_edit():
            _write(repo.path, "docs/ssot/other.yml",
                   "key: side-value\n")
            _commit(repo.path, "side other", "docs/ssot/other.yml")
        repo.on_side(side_edit)
        repo.merge(take=("docs/ssot/other.yml",))
        self.assertEqual(repo.analyze(), [])

    def test_generated_path_excluded(self):
        repo = Repo(self)
        repo.fix("scripts/pkg/generated/out.py", "X = 'fixed'",
                 msg="fix: regen")
        repo.merge(take=repo.SIDE_FILES)
        self.assertEqual(repo.analyze(), [])

    def test_line_removed_on_mainline_before_merge_not_flagged(self):
        repo = Repo(self)
        repo.fix(F_JOBS, "    exec: /opt/fixed-sync --alert")
        # a later mainline commit removes the fix line before the merge
        p = repo.path / F_JOBS
        p.write_text("jobs:\n  - id: job-a\n    exec: /bin/true-v1\n")
        _commit(repo.path, "chore: drop line", F_JOBS)
        repo.merge(take=repo.SIDE_FILES)
        self.assertEqual(repo.analyze(), [])

    def test_restored_on_tip_marks_resolved(self):
        repo = Repo(self)
        repo.fix(F_JOBS, "    exec: /opt/fixed-sync --alert")
        repo.merge(take=repo.SIDE_FILES)
        # re-apply the fix on master tip
        repo.fix(F_JOBS, "    exec: /opt/fixed-sync --alert",
                 msg="fix: re-apply dropped line")
        findings = repo.analyze()
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["still_missing_tip"], 0)
        # but the merge still dropped it — finding stands
        self.assertEqual(findings[0]["dropped_count"], 1)

    def test_no_merges_clean(self):
        repo = Repo(self)
        repo.fix(F_JOBS, "    exec: /opt/fixed-sync --alert")
        self.assertEqual(repo.analyze(), [])


class UnitTest(unittest.TestCase):
    def test_is_scoped(self):
        self.assertTrue(fg.is_scoped(F_JOBS))
        self.assertTrue(fg.is_scoped("scripts/a/b.py"))
        self.assertTrue(fg.is_scoped("ansible/playbooks/x.yml"))
        self.assertFalse(fg.is_scoped("docs/ssot/other.yml"))
        self.assertFalse(fg.is_scoped("scripts/x/generated/y.py"))
        self.assertFalse(fg.is_scoped("scripts/weaviate/node_modules/z.js"))
        self.assertFalse(fg.is_scoped("scripts/a/__pycache__/b.pyc"))
        self.assertFalse(fg.is_scoped("scripts/a/app.min.js"))

    def test_fix_re(self):
        for s in ("fix: x", "ops: re-apply litellm", "hotfix timer",
                  "repair drift", "revert bad merge", "bugfix: y"):
            self.assertTrue(fg.FIX_RE.search(s), s)
        for s in ("board-api comment x", "Merge branch 'dispatch/x'",
                  "dispatch outcome: y", "chore: tweak", "mddb: z"):
            self.assertFalse(fg.FIX_RE.search(s), s)


if __name__ == "__main__":
    unittest.main()
