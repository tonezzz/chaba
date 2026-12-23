"""End-to-end tests for the dispatch close-out merge step
(scripts/board/dispatch_repos.py — card dispatch-auto-merge).

Builds a bare origin + main clone + dispatch session worktree in a tmpdir
and exercises: checkpoint commit of leftovers, always-push, the
expected_goals gate, --no-ff merge, safe-pull conflict policy (generated
paths auto-resolve, real conflicts report), and the silent no-op path.

No network, no systemd — all git ops stay inside the tmpdir.
"""

from __future__ import annotations

import base64
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "board"))
import dispatch_repos as dr  # noqa: E402

TID = "20990101-000000-test-close-out"


def _pytest_on(*bins: str) -> bool:
    """All listed interpreters can import pytest."""
    return all(
        subprocess.run([b, "-c", "import pytest"],
                       capture_output=True).returncode == 0
        for b in bins)


def git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True)


def commit(repo: Path, path: str, content: str, msg: str) -> None:
    p = repo / path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content)
    git(repo, "add", path)
    r = git(repo, "-c", "user.name=t", "-c", "user.email=t@t",
            "commit", "-qm", msg)
    assert r.returncode == 0, r.stderr


class Case(unittest.TestCase):
    """One fixture per test: origin(bare) + main(clone) + session wt."""

    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        self._old_dir = os.environ.get("DISPATCH_DIR")
        os.environ["DISPATCH_DIR"] = str(self.tmp / "dispatch")
        # hermetic git identity — the close_out merge needs a committer;
        # hosts without a global user.name/email would fail the fixture
        self._old_ident = {k: os.environ.get(k) for k in (
            "GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL",
            "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL")}
        os.environ.update({
            "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"})

        self.origin = self.tmp / "origin.git"
        self.origin.mkdir()
        r = subprocess.run(["git", "init", "-q", "--bare",
                            "-b", "master", str(self.origin)],
                           capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        seed = self.tmp / "seed"
        subprocess.run(["git", "clone", "-q", str(self.origin),
                        str(seed)], capture_output=True)
        commit(seed, "file.txt", "base\n", "base")
        commit(seed, "docs/ssot/gen.yml", "v: 0\n", "gen0")
        # a tests/ dir so the merged tree engages the test gate
        commit(seed, "tests/test_smoke.py",
               "def test_ok():\n    assert True\n", "tests")
        r = git(seed, "push", "-q", "-u", "origin", "master")
        assert r.returncode == 0, r.stderr

        self.main = self.tmp / "main"
        subprocess.run(["git", "clone", "-q", str(self.origin),
                        str(self.main)], capture_output=True)
        # the dispatch session worktree + branch
        self.wt = self.tmp / f"dispatch-wt-{TID}"
        r = git(self.main, "worktree", "add", "-q", str(self.wt),
                "-b", f"dispatch/{TID}", "origin/master")
        assert r.returncode == 0, r.stderr
        task = self.tmp / "dispatch" / "tasks" / TID
        task.mkdir(parents=True)
        (task / "meta.json").write_text(json.dumps(
            {"repo": "chaba", "worktree": str(self.wt),
             "branch": f"dispatch/{TID}",
             "unit": f"devin-task-{TID}"}))
        self.card = {"id": "test-card",
                     "action": {"type": "dispatch", "task_id": TID,
                                "repo": "chaba"}}

    def tearDown(self) -> None:
        if self._old_dir is None:
            os.environ.pop("DISPATCH_DIR", None)
        else:
            os.environ["DISPATCH_DIR"] = self._old_dir
        for k, v in self._old_ident.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self._td.cleanup()

    def remote_has(self, ref: str, path: str) -> bool:
        r = subprocess.run(
            ["git", "--git-dir", str(self.origin), "show",
             f"{ref}:{path}"], capture_output=True, text=True)
        return r.returncode == 0

    def test_happy_path_merges_and_checkpoints(self):
        commit(self.wt, "feature.py", "print('hi')\n", "work")
        (self.wt / "dispatch-outcome-2099.md").write_text("outcome\n")
        (self.wt / "docs/ssot/jobs/kanban/x.yml").parent.mkdir(
            parents=True, exist_ok=True)
        (self.wt / "docs/ssot/jobs/kanban/x.yml").write_text("job: 1\n")

        res = dr.close_out(self.card)

        self.assertTrue(res["merged"], res)
        self.assertFalse(res.get("noop"))
        cp = res["checkpoint"]
        self.assertTrue(cp["committed"], cp)
        self.assertEqual(cp["files"], 2)          # two leftovers
        self.assertEqual(dr.dirty_count(self.wt), 0)
        self.assertTrue(res.get("pushed"), res)
        # branch really on origin
        r = git(self.main, "ls-remote", "--heads", "origin",
                f"dispatch/{TID}")
        self.assertIn(f"dispatch/{TID}", r.stdout)
        # merge commit landed with --no-ff (two parents) on origin/master
        r = subprocess.run(
            ["git", "--git-dir", str(self.origin), "cat-file", "-p",
             "master"], capture_output=True, text=True)
        self.assertGreaterEqual(r.stdout.count("\nparent "), 2, r.stdout)
        self.assertTrue(self.remote_has("master", "feature.py"))
        self.assertTrue(
            self.remote_has("master", "dispatch-outcome-2099.md"))
        notes = dr.close_out_notes(res)
        self.assertTrue(any("auto-merged" in n for n in notes), notes)
        self.assertTrue(any("checkpoint" in n for n in notes), notes)

    def test_noop_run_skips_silently(self):
        # branch exists but produced nothing — head == base tip is NOT
        # merged work (a 'merged' stamp would false-positive verified).
        # The only notes are push/checkpoint + the plain empty-session
        # line — no 'auto-merge not done' noise.
        res = dr.close_out(self.card)
        self.assertFalse(res["merged"])
        self.assertTrue(res["noop"])
        self.assertTrue(res.get("empty_session"))
        notes = dr.close_out_notes(res)
        self.assertTrue(any("produced no commits" in n for n in notes),
                        notes)
        self.assertEqual(
            notes, [n for n in notes
                    if "pushed" in n or "checkpoint" in n
                    or "produced no commits" in n])

    def test_empty_session_on_moved_base_is_noop_not_merged(self):
        # THE 2026-10-25/26 bug (dispatch-empty-closeout-verification-
        # gap): a zero-commit session head == the base the worktree was
        # cut from; once origin/master advances, that head is still an
        # ancestor — an OLD base commit, not delivered work. close_out
        # must NOT report merged (a 'merged' result stamps verified and
        # merge-sweep auto-closes the card).
        commit(self.main, "moved.txt", "upstream moved\n", "upstream")
        r = git(self.main, "push", "-q", "origin", "master")
        assert r.returncode == 0, r.stderr
        head = git(self.wt, "rev-parse", "HEAD").stdout.strip()
        res = dr.close_out(self.card)
        self.assertFalse(res.get("merged"), res)
        self.assertTrue(res["noop"], res)
        self.assertTrue(res.get("empty_session"), res)
        self.assertTrue(any("produced no commits" in n
                            for n in dr.close_out_notes(res)))
        # sanity: the pushed branch head really is just an old base
        # commit — zero commits ahead of merge-base
        mb = git(self.main, "merge-base", "origin/master",
                 head).stdout.strip()
        self.assertEqual(mb, head)

    def test_ancestor_via_real_merge_still_reports_merged(self):
        # the counterpart: a session head that DID produce work and
        # reached base through a --no-ff merge's second parent is not on
        # first-parent — close_out still reports it as merged (verified
        # stays reachable for the already-landed case).
        commit(self.wt, "landed.py", "x=1\n", "work")
        head = git(self.wt, "rev-parse", "HEAD").stdout.strip()
        r = git(self.main, "fetch", "-q", str(self.wt), "HEAD")
        assert r.returncode == 0, r.stderr
        r = git(self.main, "merge", "--no-ff", "--no-edit", "-m", "m",
                "FETCH_HEAD")
        assert r.returncode == 0, r.stderr
        r = git(self.main, "push", "-q", "origin", "master")
        assert r.returncode == 0, r.stderr
        res = dr.close_out(self.card)
        self.assertTrue(res.get("merged"), res)
        self.assertTrue(res.get("noop"), res)
        self.assertFalse(res.get("empty_session"), res)
        self.assertIn("already in", res.get("note") or "")

    def test_already_landed_on_stale_base_returns_before_push(self):
        # kanban-selftest-71c594 (2026-12-04): merge-sweep landed the
        # session head on the board host while this runner's
        # origin/master was still stale — close_out judged ancestry on
        # the stale ref, pushed, re-merged and lost the post-gate push
        # race ('auto-merge not done: push rejected' on work already on
        # origin; push/relay also failed against the GC'd worktree).
        # The pre-push freshen must see the landed head and return
        # merged+noop WITHOUT attempting the branch push.
        commit(self.wt, "landed.py", "x=1\n", "work")
        head = git(self.wt, "rev-parse", "HEAD").stdout.strip()
        # the board host's merge: a separate clone lands the head on
        # origin/master — self.main's origin/master stays stale
        sweep = self.tmp / "sweep"
        r = subprocess.run(["git", "clone", "-q", str(self.origin),
                            str(sweep)], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        r = git(sweep, "fetch", "-q", str(self.wt), "HEAD")
        assert r.returncode == 0, r.stderr
        r = git(sweep, "merge", "--no-ff", "--no-edit", "-m", "m",
                "FETCH_HEAD")
        assert r.returncode == 0, r.stderr
        r = git(sweep, "push", "-q", "origin", "master")
        assert r.returncode == 0, r.stderr
        # sanity: self.main really is stale — head not yet an ancestor
        # of its origin/master view
        r = git(self.main, "merge-base", "--is-ancestor", head,
                "origin/master")
        self.assertNotEqual(r.returncode, 0)

        res = dr.close_out(self.card)

        self.assertTrue(res.get("merged"), res)
        self.assertTrue(res.get("noop"), res)
        self.assertFalse(res.get("empty_session"), res)
        self.assertIn("already in", res.get("note") or "")
        # no push/relay/merge was attempted on the stale view
        self.assertFalse(res.get("pushed"), res)
        self.assertFalse(res.get("push_error"), res)
        self.assertFalse((res.get("relay") or {}).get("relayed"), res)
        notes = dr.close_out_notes(res)
        self.assertFalse(any("push failed" in n
                             or "auto-merge not done" in n
                             for n in notes), notes)

    # --------------------------------- post-failure ancestry recheck
    # OPS-2438 (card merge-sweep-check-ancestry-before-declar): the
    # card comm read 'auto-merge not done: merge: dispatch/<tid> - not
    # something we can merge' while the branch tip was ALREADY an
    # ancestor of master — merge-sweep had landed it and GC'd the local
    # branch mid-close-out. A merge failure must re-prove ancestry on a
    # fresh base before crying failure.

    def test_merge_failure_with_landed_head_reports_already_merged(self):
        commit(self.wt, "landed.py", "x=1\n", "work")
        real_sh = dr.sh
        state = {"fetches": 0}

        def flaky(cmd, timeout=30):
            if cmd[:1] == ["git"] and "fetch" in cmd:
                state["fetches"] += 1
                if state["fetches"] <= 2:
                    # keep origin/master stale through the pre-merge
                    # checks so the session reaches the merge step
                    return subprocess.CompletedProcess(cmd, 0, "", "")
                if state["fetches"] == 3:
                    # merge-sweep lands the head on origin mid-close-out
                    r = git(self.main, "fetch", "-q", str(self.wt),
                            "HEAD")
                    assert r.returncode == 0, r.stderr
                    r = git(self.main, "merge", "--no-ff", "--no-edit",
                            "-m", "sweep merge", "FETCH_HEAD")
                    assert r.returncode == 0, r.stderr
                    r = git(self.main, "push", "-q", "origin", "master")
                    assert r.returncode == 0, r.stderr
            return real_sh(cmd, timeout=timeout)

        boom = (False, [],
                "merge: dispatch/x - not something we can merge", {}, [])
        with mock.patch.object(dr, "sh", flaky), \
                mock.patch.object(dr, "_merge_and_gate",
                                  return_value=boom):
            res = dr.close_out(self.card)

        self.assertTrue(res.get("merged"), res)
        self.assertTrue(res.get("noop"), res)
        self.assertTrue(res.get("already_merged"), res)
        self.assertIn("ancestor check", res.get("note") or "")
        notes = dr.close_out_notes(res)
        self.assertFalse(any("auto-merge not done" in n
                             or "push failed" in n for n in notes), notes)
        self.assertTrue(any("already in" in n for n in notes), notes)

    def test_merge_failure_with_unmerged_head_reports_stranded(self):
        # the reverse trap: merge fails AND the head still has commits
        # outside origin/master — genuinely stranded; the comm must say
        # so with the count, not 'already merged' and not a bare
        # 'close will block'.
        commit(self.wt, "feature.py", "x=1\n", "work")
        boom = (False, [],
                "merge: dispatch/x - not something we can merge", {}, [])
        with mock.patch.object(dr, "_merge_and_gate",
                               return_value=boom):
            res = dr.close_out(self.card)
        self.assertFalse(res.get("merged"), res)
        self.assertFalse(res.get("already_merged"), res)
        self.assertEqual(res.get("stranded"), 1)
        notes = dr.close_out_notes(res)
        hit = [n for n in notes if "auto-merge not done" in n]
        self.assertTrue(hit, notes)
        self.assertIn("STRANDED", hit[-1])
        self.assertIn("1 commit(s) not in origin/master", hit[-1])

    # ------------------------------------------- merge-push retry (OPS-1832)
    # dispatch-auto-merge-fetch-retry: kanban-commit/merge-sweep move
    # origin/master between the gate pass and the HEAD:<base> push — the
    # non-FF rejection must fetch+resync+retry, not strand the card.

    def _race_origin_master(self, moves: int):
        """Wrap dr.sh so each merge push (HEAD:<base>) first advances
        origin/master `moves` times — deterministic non-FF rejections.
        Returns (patcher, state); state['n'] counts injected moves."""
        real_sh = dr.sh
        state = {"n": 0}

        def flaky(cmd, timeout=30):
            if (cmd[:1] == ["git"] and "push" in cmd
                    and any(str(a).startswith("HEAD:") for a in cmd)):
                if state["n"] < moves:
                    state["n"] += 1
                    commit(self.main, f"racer{state['n']}.txt",
                           f"move {state['n']}\n", f"racer {state['n']}")
                    git(self.main, "push", "-q", "origin", "master")
            return real_sh(cmd, timeout=timeout)

        return mock.patch.object(dr, "sh", flaky), state

    def test_push_rejection_retries_on_fresh_master(self):
        commit(self.wt, "feature.py", "x=1\n", "work")
        patcher, _ = self._race_origin_master(1)
        with patcher:
            res = dr.close_out(self.card)
        self.assertTrue(res["merged"], res)
        self.assertEqual(res.get("merge_attempts"), 2)
        # both the raced upstream commit and the session work landed
        self.assertTrue(self.remote_has("master", "feature.py"))
        self.assertTrue(self.remote_has("master", "racer1.txt"))
        notes = dr.close_out_notes(res)
        self.assertTrue(any("attempts" in n for n in notes), notes)
        # idempotent: a second close-out sees the landed head and
        # reports merged+noop — no double-merge, no new merge commit
        res2 = dr.close_out(self.card)
        self.assertTrue(res2.get("merged"), res2)
        self.assertTrue(res2.get("noop"), res2)

    def test_push_rejection_exhausts_attempts_for_sweep(self):
        commit(self.wt, "feature.py", "x=1\n", "work")
        patcher, _ = self._race_origin_master(99)
        with patcher:
            res = dr.close_out(self.card)
        self.assertFalse(res["merged"], res)
        self.assertEqual(res.get("merge_attempts"),
                         dr.AUTO_MERGE_PUSH_ATTEMPTS)
        self.assertIn("push rejected", res.get("error") or "")
        self.assertIn("merge-sweep", res.get("error") or "")
        # the session branch still pushed — work is not stranded
        r = git(self.main, "ls-remote", "--heads", "origin",
                f"dispatch/{TID}")
        self.assertIn(f"dispatch/{TID}", r.stdout)
        self.assertFalse(self.remote_has("master", "feature.py"))
        notes = dr.close_out_notes(res)
        self.assertTrue(any("push rejected" in n for n in notes), notes)

    def test_push_retries_reuse_test_gate_verdict(self):
        # dispatch-merge-reconcile (the OPS-2291 strand): the pytest
        # gate's ~minute window is what kept losing the non-FF race —
        # every retry used to re-run the whole suite, giving
        # kanban-commit another gate-length window to move master.
        # Attempt 1 runs the full gate; retries rebuild via
        # _merge_and_guard only, so the suite runs ONCE no matter how
        # many races the push loses.
        commit(self.wt, "feature.py", "x=1\n", "work")
        patcher, _ = self._race_origin_master(2)
        calls = {"n": 0}
        real_gate = dr.baseline_aware_test_gate

        def counting(wt, repo_name, base):
            calls["n"] += 1
            return real_gate(wt, repo_name, base)

        with patcher, mock.patch.object(
                dr, "baseline_aware_test_gate", counting):
            res = dr.close_out(self.card)
        self.assertTrue(res["merged"], res)
        self.assertEqual(res.get("merge_attempts"), 3)
        self.assertEqual(calls["n"], 1)  # gate ran once, retries were cheap
        self.assertEqual((res.get("tests") or {}).get("merge_retry"), 3)
        self.assertTrue(self.remote_has("master", "feature.py"))
        self.assertTrue(self.remote_has("master", "racer1.txt"))
        self.assertTrue(self.remote_has("master", "racer2.txt"))

    # ------------------------------------------- GC'd-after-merge verdict
    # kanban-selftest-71c594 run 9 (2026-12-05): merge-sweep landed the
    # branch and collected worktree+branch BEFORE close-out ran —
    # session() resolved no repo_root and close_out reported 'no
    # session repo … close will block until merged' even though the
    # merge was already on origin/master. _gc_landed_verdict checks the
    # durable evidence that survives ref GC: the per-session outcome
    # doc on base, or a base commit naming the task id.

    def _gc_session_refs(self) -> None:
        """Simulate merge-sweep GC: worktree + branch gone; repos.conf
        maps 'chaba' -> self.main so session()/verdict resolve it."""
        r = git(self.main, "worktree", "remove", "--force", str(self.wt))
        assert r.returncode == 0, r.stderr
        r = git(self.main, "branch", "-D", f"dispatch/{TID}")
        assert r.returncode == 0, r.stderr
        (self.tmp / "dispatch" / "repos.conf").write_text(
            f"chaba {self.main} master\n")

    def _sweep_merge(self, with_doc: bool = True) -> None:
        """A board-host clone lands the session head on origin/master,
        like merge-sweep does — self.main's origin/master stays stale
        until the verdict's freshen fetch."""
        if with_doc:
            commit(self.wt, f"dispatch-outcome-{TID}.md",
                   "outcome\n", "outcome doc")
        commit(self.wt, "feature.py", "x=1\n", "work")
        sweep = self.tmp / "sweep"
        r = subprocess.run(["git", "clone", "-q", str(self.origin),
                            str(sweep)], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        r = git(sweep, "fetch", "-q", str(self.wt), "HEAD")
        assert r.returncode == 0, r.stderr
        r = git(sweep, "merge", "--no-ff", "-m",
                f"Merge branch 'dispatch/{TID}'", "FETCH_HEAD")
        assert r.returncode == 0, r.stderr
        r = git(sweep, "push", "-q", "origin", "master")
        assert r.returncode == 0, r.stderr
        # sanity: self.main really is stale
        r = git(self.main, "merge-base", "--is-ancestor",
                git(self.wt, "rev-parse", "HEAD").stdout.strip(),
                "origin/master")
        self.assertNotEqual(r.returncode, 0)

    def test_gc_after_merge_reports_merged(self):
        self._sweep_merge(with_doc=True)
        (self.tmp / "dispatch" / "tasks" / TID / "exit_code") \
            .write_text("0\n")
        self._gc_session_refs()

        res = dr.close_out(self.card)

        self.assertTrue(res.get("merged"), res)
        self.assertTrue(res.get("noop"), res)
        self.assertIn("GC'd", res.get("note") or "")
        notes = dr.close_out_notes(res)
        self.assertFalse(any("auto-merge not done" in n
                             for n in notes), notes)

    def test_gc_merged_via_tid_commit_grep_no_doc(self):
        # no outcome doc on base — the log --grep on the tid inside the
        # merge message is the surviving evidence
        self._sweep_merge(with_doc=False)
        (self.tmp / "dispatch" / "tasks" / TID / "exit_code") \
            .write_text("0\n")
        self._gc_session_refs()

        res = dr.close_out(self.card)

        self.assertTrue(res.get("merged"), res)
        self.assertTrue(res.get("noop"), res)

    def test_gc_unlanded_clean_exit_warns(self):
        # exited 0 but nothing reached origin — refs gone means the
        # work is genuinely lost; say so instead of the benign skip
        commit(self.wt, "feature.py", "x=1\n", "work")
        (self.tmp / "dispatch" / "tasks" / TID / "exit_code") \
            .write_text("0\n")
        self._gc_session_refs()

        res = dr.close_out(self.card)

        self.assertFalse(res.get("merged"), res)
        self.assertIn("may be unmerged", res.get("skipped") or "")
        notes = dr.close_out_notes(res)
        self.assertTrue(any("auto-merge not done" in n
                            and "may be unmerged" in n
                            for n in notes), notes)

    def test_gc_no_exit_code_stays_unknown(self):
        # killed unit — no exit_code means we can't distinguish lost
        # work from a session that never produced any; keep the old
        # benign skip rather than false-alarm
        commit(self.wt, "feature.py", "x=1\n", "work")
        self._gc_session_refs()

        res = dr.close_out(self.card)

        self.assertFalse(res.get("merged"), res)
        self.assertTrue(
            (res.get("skipped") or "").startswith("no session repo"),
            res)

    def test_real_conflict_reports_paths(self):
        commit(self.wt, "file.txt", "session\n", "session change")
        commit(self.main, "file.txt", "upstream\n", "upstream change")
        r = git(self.main, "push", "-q", "origin", "master")
        assert r.returncode == 0, r.stderr

        res = dr.close_out(self.card)

        self.assertFalse(res["merged"], res)
        self.assertEqual(res["conflicts"], ["file.txt"], res)
        self.assertIn("upstream", subprocess.run(
            ["git", "--git-dir", str(self.origin), "show",
             "master:file.txt"], capture_output=True, text=True).stdout)
        notes = dr.close_out_notes(res)
        self.assertTrue(any("conflict" in n and "file.txt" in n
                            for n in notes), notes)

    def test_generated_conflict_auto_resolves(self):
        commit(self.wt, "docs/ssot/gen.yml", "v: session\n", "gen-s")
        commit(self.main, "docs/ssot/gen.yml", "v: upstream\n", "gen-u")
        r = git(self.main, "push", "-q", "origin", "master")
        assert r.returncode == 0, r.stderr

        res = dr.close_out(self.card)

        self.assertTrue(res["merged"], res)
        out = subprocess.run(
            ["git", "--git-dir", str(self.origin), "show",
             "master:docs/ssot/gen.yml"], capture_output=True,
            text=True).stdout
        self.assertIn("upstream", out)  # safe-pull: upstream wins

    def test_goals_gate_holds_merge(self):
        commit(self.wt, "feature.py", "x=1\n", "work")
        self.card["expected_goals"] = [
            {"id": "nope", "check": "command false"},
            {"id": "yes", "check": "command true"}]
        res = dr.close_out(self.card)
        self.assertFalse(res["merged"])
        self.assertTrue(res["gate"]["ran"])
        self.assertEqual(res["gate"]["bad"], ["nope"])
        notes = dr.close_out_notes(res)
        self.assertTrue(any("expected_goals" in n for n in notes), notes)
        # the branch still pushed — work is not stranded
        r = git(self.main, "ls-remote", "--heads", "origin",
                f"dispatch/{TID}")
        self.assertIn(f"dispatch/{TID}", r.stdout)

    def test_goals_gate_pass_merges(self):
        commit(self.wt, "feature.py", "x=1\n", "work")
        self.card["expected_goals"] = [
            {"id": "built", "check": "file-exists feature.py"}]
        res = dr.close_out(self.card)
        self.assertTrue(res["merged"], res)

    def test_malformed_goals_block(self):
        commit(self.wt, "feature.py", "x=1\n", "work")
        self.card["expected_goals"] = [
            {"id": "prose", "check": "make it work"}]
        res = dr.close_out(self.card)
        self.assertFalse(res["merged"])
        self.assertFalse(res["gate"]["ok"])

    # -------------------------------------------------- shadow guard
    # gitignored-dir shadow paths (card dispatch-gitignore-shadow-guard,
    # the 2026-10-10 .venv incident): a clean merge is held pre-push when
    # the branch adds a symlink or a file whose name is ignored only as
    # a directory.

    def test_shadow_symlink_holds_merge(self):
        commit(self.wt, ".gitignore", ".venv/\n", "ignore venv dir")
        os.symlink("/nonexistent/venv", self.wt / ".venv")
        git(self.wt, "add", ".venv")
        r = git(self.wt, "-c", "user.name=t", "-c", "user.email=t@t",
                "commit", "-qm", "worktree venv")
        assert r.returncode == 0, r.stderr
        commit(self.wt, "feature.py", "x=1\n", "work")

        res = dr.close_out(self.card)

        self.assertFalse(res["merged"], res)
        self.assertTrue(res["shadows"], res)
        self.assertTrue(any(".venv" in s for s in res["shadows"]),
                        res["shadows"])
        # nothing reached origin/master — but the branch still pushed,
        # so the work isn't stranded for the fix
        self.assertFalse(self.remote_has("master", ".venv"))
        self.assertFalse(self.remote_has("master", "feature.py"))
        r = git(self.main, "ls-remote", "--heads", "origin",
                f"dispatch/{TID}")
        self.assertIn(f"dispatch/{TID}", r.stdout)
        notes = dr.close_out_notes(res)
        self.assertTrue(any("shadow" in n and ".venv" in n
                            for n in notes), notes)
        # the board-api merge guard surfaces the same paths in its
        # unmerged-commits note
        g = dr.guard(self.card)
        self.assertFalse(g["allowed"])
        self.assertIn("shadow", g["note"])

    def test_shadow_dirpattern_file_holds_merge(self):
        # plain file named like an ignored dir — the `.venv/` pattern
        # here is `cache/`; the blob `cache` is trackable yet shadows it.
        commit(self.wt, ".gitignore", "cache/\n", "ignore cache dir")
        commit(self.wt, "cache", "oops a file\n", "not a dir")
        commit(self.wt, "feature.py", "x=1\n", "work")

        res = dr.close_out(self.card)

        self.assertFalse(res["merged"], res)
        self.assertTrue(any("cache" in s and "cache/" in s
                            for s in res["shadows"]), res["shadows"])
        self.assertFalse(self.remote_has("master", "cache"))

    def test_shadow_detector_direct(self):
        # unit-level: shadow_paths flags modes/patterns, stays quiet
        # for ordinary adds.
        commit(self.wt, ".gitignore", "cache/\n*.log\n", "ignores")
        os.symlink("/nonexistent", self.wt / ".venv")
        (self.wt / "debug.log").write_text("ignored anyway\n")
        git(self.wt, "add", "-f", ".venv", "debug.log")
        r = git(self.wt, "-c", "user.name=t", "-c", "user.email=t@t",
                "commit", "-qm", "shadow batch")
        assert r.returncode == 0, r.stderr
        commit(self.wt, "cache", "file\n", "shadow file")
        commit(self.wt, "plain.py", "x=1\n", "clean add")
        flags = dr.shadow_paths(self.wt, "origin/master", "HEAD")
        self.assertTrue(any(s.startswith(".venv") and "symlink" in s
                            for s in flags), flags)
        self.assertTrue(any(s.startswith("cache") for s in flags),
                        flags)
        # debug.log is ignored as a file — not a dir-shadow; plain.py
        # is clean
        self.assertFalse(any(s.startswith("debug.log")
                             for s in flags), flags)
        self.assertFalse(any(s.startswith("plain.py")
                             for s in flags), flags)

    def test_missing_session_is_silent_noop(self):
        card = {"id": "nope",
                "action": {"type": "dispatch", "task_id": "gone",
                           "repo": "chaba"}}
        res = dr.close_out(card)
        self.assertFalse(res["merged"])
        self.assertTrue(res.get("skipped"))

    # ---------------------------------------------------- lesson bank
    # cross-repo-lesson-harvest: close_out banks the session outcome
    # doc's lessons: lines into the devin-handoff mddb collection so
    # non-chaba repos' lessons reach the primer corpus.

    def test_lessons_banked_at_close_out(self):
        commit(self.wt, "feature.py", "x=1\n", "work")
        (self.wt / "dispatch-outcome-x.md").write_text(
            "# outcome\n\nlessons:\n"
            "- git gotcha one never do x\n"
            "- second lesson line\n\n## tail\n")

        posts = []

        def fake_urlopen(req, timeout=0):
            posts.append((req.full_url, json.loads(req.data)))

            class _R:
                def read(self):
                    return b"{}"
            return _R()

        with mock.patch.object(dr.urllib.request, "urlopen",
                               fake_urlopen):
            res = dr.close_out(self.card)

        self.assertTrue(res["merged"], res)
        adds = [b for u, b in posts if u.endswith("/memory")
                and b.get("collection") == dr.LESSON_BANK]
        self.assertEqual([d["key"] for d in adds],
                         [f"lesson/{TID}/0", f"lesson/{TID}/1"])
        self.assertEqual(adds[0]["op"], "put")
        self.assertEqual(adds[0]["from"], "chaba")
        self.assertEqual(adds[0]["contentMd"],
                         "git gotcha one never do x")
        meta = adds[0]["meta"]
        self.assertEqual(meta["kind"], ["lesson"])
        self.assertEqual(meta["job_id"], [TID])
        self.assertEqual(meta["card"], ["test-card"])
        self.assertEqual(meta["repo"], ["chaba"])
        self.assertEqual(meta["source"], ["dispatch-outcome"])
        lb = res.get("lesson_bank") or {}
        self.assertEqual(lb.get("docs"), 2)
        self.assertTrue(any("banked 2 outcome lesson" in n
                            for n in dr.close_out_notes(res)))

        # dedupe by key: a second close_out re-POSTs the same keys —
        # mddb upserts by key, so re-runs can't duplicate
        posts.clear()
        with mock.patch.object(dr.urllib.request, "urlopen",
                               fake_urlopen):
            dr.close_out(self.card)
        adds2 = [b for u, b in posts if u.endswith("/memory")
                 and b.get("collection") == dr.LESSON_BANK]
        self.assertEqual([d["key"] for d in adds2],
                         [f"lesson/{TID}/0", f"lesson/{TID}/1"])

    def test_lesson_bank_failure_never_blocks(self):
        # mddb down -> stderr warn + lesson_bank.error, merge unaffected
        commit(self.wt, "feature.py", "x=1\n", "work")
        (self.wt / "dispatch-outcome-x.md").write_text(
            "lessons:\n- a lesson line\n")

        def boom(req, timeout=0):
            raise OSError("mddb down")

        with mock.patch.object(dr.urllib.request, "urlopen", boom):
            res = dr.close_out(self.card)
        self.assertTrue(res["merged"], res)
        lb = res.get("lesson_bank") or {}
        self.assertEqual(lb.get("docs"), 0)
        self.assertTrue(lb.get("error"), lb)

    def test_lessons_banked_from_branch_when_worktree_gone(self):
        # runner-agent path leaves the worktree; a later close_out on a
        # host where only the branch survives still banks the lessons.
        commit(self.wt, "feature.py", "x=1\n", "work")
        (self.wt / "dispatch-outcome-x.md").write_text(
            "lessons:\n- branch-resident lesson\n")
        subprocess.run(["git", "-C", str(self.wt), "add",
                        "dispatch-outcome-x.md"], check=True)
        subprocess.run(
            ["git", "-C", str(self.wt), "-c", "user.name=t",
             "-c", "user.email=t@t", "commit", "-qm", "outcome"],
            check=True)
        posts = []

        def fake_urlopen(req, timeout=0):
            posts.append((req.full_url, json.loads(req.data)))

            class _R:
                def read(self):
                    return b"{}"
            return _R()

        s = dr.session(self.card)
        self.assertTrue(s.get("worktree"))
        s["worktree"] = None            # simulate GC'd worktree
        with mock.patch.object(dr.urllib.request, "urlopen",
                               fake_urlopen):
            lb = dr.bank_outcome_lessons(self.card, s)
        self.assertEqual(lb.get("docs"), 1, lb)
        self.assertEqual(posts[0][1]["contentMd"],
                         "branch-resident lesson")

    # ---------------------------------------------------- patch relay
    # runner-push-cred-gap (the 2026-10-14 ADA-0673 incident): a runner
    # whose creds don't cover the repo finishes, can't push, and relays
    # the session head to board-api as a git bundle — shas preserved —
    # instead of stranding the branch.

    def _break_remote(self) -> None:
        git(self.main, "remote", "set-url", "origin",
            str(self.tmp / "gone.git"))

    def test_push_failure_relays_bundle(self):
        commit(self.wt, "feature.py", "x=1\n", "work")
        head = git(self.wt, "rev-parse", "HEAD").stdout.strip()
        self._break_remote()
        captured = {}

        class _Resp:
            def read(self_):
                return json.dumps(
                    {"ok": True, "file": "x.bundle"}).encode()

            def __enter__(self_):
                return self_

            def __exit__(self_, *a):
                return False

        def fake_urlopen(req, timeout=0):
            captured["url"] = req.full_url
            captured["body"] = json.loads(req.data)
            return _Resp()

        with mock.patch.object(dr.urllib.request, "urlopen",
                               fake_urlopen):
            res = dr.close_out(self.card)

        self.assertFalse(res.get("pushed"))
        self.assertTrue(res.get("push_error"), res)
        self.assertFalse(res.get("merged"), res)  # nothing on origin
        rl = res.get("relay") or {}
        self.assertTrue(rl.get("relayed"), res)
        body = captured["body"]
        self.assertEqual(body["id"], "test-card")
        self.assertEqual(body["head"], head)
        self.assertEqual(body["branch"], f"dispatch/{TID}")
        self.assertTrue(captured["url"].endswith("/patch-relay"))
        # the posted bundle is fetchable and carries the exact head —
        # merge-sweep consumes it like the runner's own remote
        blob = base64.b64decode(body["bundle"])
        self.assertTrue(blob.startswith(b"# v"), blob[:20])
        bf = self.tmp / "relayed.bundle"
        bf.write_bytes(blob)
        r = git(self.main, "fetch", "-q", str(bf), "HEAD")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(
            git(self.main, "rev-parse", "FETCH_HEAD").stdout.strip(),
            head)
        notes = dr.close_out_notes(res)
        self.assertTrue(any("relayed" in n for n in notes), notes)

    def test_push_failure_relay_unreachable(self):
        # the api being down must not mask the push failure — the card
        # note names both failures so a human rescues by hand
        commit(self.wt, "feature.py", "x=1\n", "work")
        self._break_remote()

        def boom(req, timeout=0):
            raise OSError("connection refused")

        with mock.patch.object(dr.urllib.request, "urlopen", boom):
            res = dr.close_out(self.card)
        rl = res.get("relay") or {}
        self.assertFalse(rl.get("relayed"))
        self.assertTrue(rl.get("error"))
        self.assertTrue(any("patch-relay failed" in n
                            for n in dr.close_out_notes(res)))

    def test_head_on_origin_gate(self):
        # the verified stamp's hard requirement: runner-local work is
        # NOT on origin; pushing the branch ref (or merging into the
        # base) makes it provable — ls-remote is the ground truth.
        commit(self.wt, "x.py", "x=1\n", "work")
        head = git(self.wt, "rev-parse", "HEAD").stdout.strip()
        ok, how = dr.head_on_origin(self.main, head, "origin/master",
                                    f"dispatch/{TID}")
        self.assertFalse(ok, how)
        r = git(self.main, "push", "-q", "origin",
                f"{head}:refs/heads/dispatch/{TID}")
        assert r.returncode == 0, r.stderr
        ok, how = dr.head_on_origin(self.main, head, "origin/master",
                                    f"dispatch/{TID}")
        self.assertTrue(ok, how)
        # merged-into-base is the other proof shape
        self.assertTrue(dr.merge_state(self.main, head,
                                       "origin/master")["unmerged"])

    # ------------------------------------------------------ test gate
    # The merged tree always has tests/ (seeded above); REPO_TESTS["chaba"]
    # is pointed at fake commands so the suite doesn't depend on a real
    # pytest install.

    def _with_test_gate(self, cfg: dict) -> None:
        old = dr.REPO_TESTS.get("chaba")
        dr.REPO_TESTS["chaba"] = cfg

        def restore():
            if old is None:
                dr.REPO_TESTS.pop("chaba", None)
            else:
                dr.REPO_TESTS["chaba"] = old
        self.addCleanup(restore)

    def test_gate_red_suite_holds_merge(self):
        commit(self.wt, "feature.py", "x=1\n", "work")
        self._with_test_gate({
            "command": "echo 'FAILED tests/test_x.py::test_broke - assert "
                       "False' >&2; exit 1",
            "timeout": 30})
        res = dr.close_out(self.card)
        self.assertFalse(res["merged"], res)
        self.assertTrue(res["tests"]["ran"])
        self.assertFalse(res["tests"]["ok"])
        self.assertEqual(res["test_failures"],
                         ["tests/test_x.py::test_broke"])
        # the merged tree must NOT be on origin — but the branch pushed,
        # so the work isn't stranded for the retry
        self.assertFalse(self.remote_has("master", "feature.py"))
        r = git(self.main, "ls-remote", "--heads", "origin",
                f"dispatch/{TID}")
        self.assertIn(f"dispatch/{TID}", r.stdout)
        notes = dr.close_out_notes(res)
        self.assertTrue(any("test gate" in n and "test_broke" in n
                            for n in notes), notes)

    def test_gate_green_merges_and_notes(self):
        commit(self.wt, "feature.py", "x=1\n", "work")
        self._with_test_gate({"command": "exit 0", "timeout": 30})
        res = dr.close_out(self.card)
        self.assertTrue(res["merged"], res)
        self.assertTrue(res["tests"]["ok"])
        self.assertTrue(self.remote_has("master", "feature.py"))
        self.assertTrue(any("test gate passed" in n
                            for n in dr.close_out_notes(res)))

    def test_gate_off_switch_merges(self):
        commit(self.wt, "feature.py", "x=1\n", "work")
        os.environ["KANBAN_TESTGATE"] = "0"
        self.addCleanup(os.environ.pop, "KANBAN_TESTGATE")
        res = dr.close_out(self.card)
        self.assertTrue(res["merged"], res)
        self.assertFalse(res["tests"]["ran"])
        self.assertEqual(res["tests"]["skipped"], "KANBAN_TESTGATE=0")

    def test_gate_timeout_holds_merge(self):
        commit(self.wt, "feature.py", "x=1\n", "work")
        self._with_test_gate({"command": "sleep 5", "timeout": 1})
        res = dr.close_out(self.card)
        self.assertFalse(res["merged"], res)
        self.assertTrue(any("timeout" in f
                            for f in res.get("test_failures") or []),
                        res)
        self.assertIn("timed out", res["tests"]["error"])
        # the timeout ran the configured retry budget before holding
        self.assertEqual(res["tests"].get("attempts"), 2, res["tests"])
        self.assertTrue(res["tests"].get("timeout"), res["tests"])

    # ------------------------------------- timeout = infra flake
    # Card board-api-queue-write-verify-lost-race-f85f2f: 'suite
    # timeout (240s)' held merges on docs/config-only diffs three
    # times (OPS-0200, ADA-0201, KNB-0212) — a loaded merge host, not a
    # red suite. The gate now retries a timeout once, marks the result
    # timeout:true, skips the pointless baseline enumeration, and a
    # docs-only diff (docs/, stacks/, *.md) merges flagged
    # 'gate: timeout-override'.

    def test_gate_timeout_retries_once_then_passes(self):
        """A suite that times out once and passes on retry is flake —
        the merge lands."""
        commit(self.wt, "feature.py", "x=1\n", "work")
        count = self.tmp / "gate-runs"
        # exec so the timeout kill takes the sleeper with it — a bare
        # `sleep` grandchild would hold the output pipe open
        self._with_test_gate({
            "command": f"if [ -f {count} ]; then exit 0; "
                       f"else touch {count}; exec sleep 30; fi",
            "timeout": 1})
        res = dr.close_out(self.card)
        self.assertTrue(res["merged"], res)
        self.assertTrue(res["tests"]["ok"], res["tests"])
        self.assertEqual(res["tests"].get("attempts"), 2, res["tests"])
        self.assertTrue(self.remote_has("master", "feature.py"))

    def test_gate_timeout_docs_only_merges_flagged(self):
        """Docs-only diff + exhausted retries -> merge lands flagged
        'gate: timeout-override' instead of holding for a human."""
        commit(self.wt, "docs/guide/notes.md", "# notes\n", "docs")
        self._with_test_gate({"command": "exec sleep 30", "timeout": 1})
        res = dr.close_out(self.card)
        self.assertTrue(res["merged"], res)
        self.assertTrue(res["tests"]["ok"], res["tests"])
        self.assertTrue(res["tests"].get("timeout_override"),
                        res["tests"])
        self.assertTrue(res["tests"].get("timeout"), res["tests"])
        self.assertTrue(self.remote_has("master", "docs/guide/notes.md"))
        notes = dr.close_out_notes(res)
        self.assertTrue(any("timeout-override" in n for n in notes),
                        notes)

    def test_gate_timeout_mixed_diff_still_holds(self):
        """docs/ + code in one diff is NOT docs-only — the hold stays."""
        commit(self.wt, "docs/guide/notes.md", "# notes\n", "docs")
        commit(self.wt, "feature.py", "x=1\n", "code")
        self._with_test_gate({"command": "exec sleep 30", "timeout": 1})
        res = dr.close_out(self.card)
        self.assertFalse(res["merged"], res)
        self.assertFalse(res["tests"].get("timeout_override"))
        self.assertFalse(res["tests"]["ok"])

    def test_docs_only_paths_detector(self):
        """Unit-level: the allowlist is docs/, stacks/, *.md — anything
        else (or an empty diff) is not docs-only."""
        commit(self.wt, "docs/a.md", "a\n", "docs")
        commit(self.wt, "stacks/svc.yml", "s\n", "stack")
        commit(self.wt, "README.md", "r\n", "md")
        commit(self.wt, "docs/ssot/x.yml", "x: 1\n", "ssot doc")
        self.assertTrue(dr._docs_only_paths(self.wt, "origin/master"))
        commit(self.wt, "code.py", "x=1\n", "code")
        self.assertFalse(dr._docs_only_paths(self.wt, "origin/master"))

    def test_gate_timeout_scales_with_load(self):
        """gate_timeout_s: sub-minute budgets pass through (fixture
        scale); suite budgets scale by loadavg1/ncpu, clamped to
        [base, KANBAN_TESTGATE_TIMEOUT_MAX]; unreadable loadavg keeps
        the base budget."""
        self.assertEqual(dr.gate_timeout_s(1), 1)
        self.assertEqual(dr.gate_timeout_s(30), 30)
        with mock.patch.object(dr.os, "getloadavg",
                               return_value=(8.0, 8.0, 8.0)), \
                mock.patch.object(dr.os, "cpu_count", return_value=4):
            # 8/4 = 2x oversubscription -> double the 240s budget
            self.assertEqual(dr.gate_timeout_s(240), 480)
            # runaway load clamps at GATE_LOAD_MAX (3x) and the
            # absolute cap still applies
            with mock.patch.object(dr.os, "getloadavg",
                                   return_value=(64.0, 64.0, 64.0)):
                self.assertEqual(dr.gate_timeout_s(240), 600)
            # under-loaded hosts keep the configured budget
        with mock.patch.object(dr.os, "getloadavg",
                               return_value=(1.0, 1.0, 1.0)), \
                mock.patch.object(dr.os, "cpu_count", return_value=4):
            self.assertEqual(dr.gate_timeout_s(240), 240)
        with mock.patch.object(dr.os, "getloadavg",
                               side_effect=OSError("no loadavg")):
            self.assertEqual(dr.gate_timeout_s(240), 240)

    def test_gate_missing_runner_fails_closed(self):
        """OPS-1191: a host without pytest must not merge with zero test
        evidence. "test gate skipped: pytest unavailable — fail-open"
        was the bug; the gate is now unrunnable and holds the merge."""
        commit(self.wt, "feature.py", "x=1\n", "work")
        self._with_test_gate(
            {"command": "no-such-pytest-bin-ci-test-gate", "timeout": 10})
        res = dr.close_out(self.card)
        self.assertFalse(res["merged"], res)
        self.assertFalse(res["tests"]["ok"], res)
        self.assertTrue(res["tests"]["unrunnable"], res)
        self.assertIn("pytest unavailable", res["tests"]["error"])
        self.assertFalse(self.remote_has("master", "feature.py"))

    def test_gate_no_tests_dir_skips(self):
        bare = self.tmp / "no-tests"
        bare.mkdir()
        r = dr.run_test_gate(bare, "chaba")
        self.assertTrue(r["ok"])
        self.assertFalse(r["ran"])
        self.assertIn("no tests", r["skipped"])

    # ----------------------------------------- venv interpreter gate
    # Card dispatch-test-gate-venv — the 2026-10-13 line-multihome
    # incident: ada-voice's suite is green only under the checkout's .venv
    # (google.genai etc.); system python3 went red and held a good merge.
    # The gate now resolves the interpreter per repo: an explicit
    # REPO_TESTS "python" pin, then the first {tree under test, canonical
    # checkout, repos.conf path}/{.venv,venv}/bin/python[3] that can
    # `import pytest`, else system python3. A venv WITHOUT pytest must
    # not win — chaba's venv/ has none, and picking it would silently
    # fail-open the gate.

    def _pin_repos_conf(self):
        """Hermetic repo table — point 'chaba' at the fixture checkout so
        venv resolution never touches real host paths."""
        conf = Path(os.environ["DISPATCH_DIR"]) / "repos.conf"
        conf.parent.mkdir(parents=True, exist_ok=True)
        conf.write_text(f"chaba {self.main} master\n")

    def _make_venv(self, root: Path, shim: str) -> Path:
        """Create <root>/.venv/bin/python from a shell shim body."""
        py = root / ".venv" / "bin" / "python"
        py.parent.mkdir(parents=True, exist_ok=True)
        py.write_text(shim)
        py.chmod(0o755)
        return py

    @unittest.skipUnless(_pytest_on("python3", sys.executable),
                         "pytest not installed")
    def test_gate_venv_python_unholds_merge(self):
        """The incident e2e: a suite red under system python (missing
        dep) goes green under the canonical checkout's .venv — the
        merge must land instead of being held."""
        self._pin_repos_conf()
        commit(self.wt, "tests/test_venvdep.py",
               "import venv_only_dep\n"
               "def test_dep():\n"
               "    assert venv_only_dep.answer == 42\n",
               "dep test")
        # the held-merge half: with no qualifying venv the resolved
        # interpreter can't see the dep — the suite is red, exactly
        # what held the line-multihome merge. The lead interpreter is
        # host-dependent (system python3 vs a served-checkout venv),
        # so don't pin the prefix — the red verdict is the contract.
        r = dr.run_test_gate(self.wt, "chaba")
        self.assertFalse(r["ok"], r)
        self.assertIn("-m pytest", r["command"], r)
        self.assertTrue(any("venvdep" in f for f in r["failed"]), r)
        # the canonical checkout's .venv carries the dep. A shell shim
        # stands in for the venv python (real venvs are symlink +
        # pyvenv.cfg; the gate only needs an executable that can import
        # pytest and see the dep).
        lib = self.tmp / "venvlib"
        lib.mkdir()
        (lib / "venv_only_dep.py").write_text("answer = 42\n")
        py = self._make_venv(
            self.main,
            "#!/bin/sh\n"
            f"export PYTHONPATH={lib}\n"
            f'exec "{sys.executable}" "$@"\n')
        res = dr.close_out(self.card)
        self.assertTrue(res["merged"], res)
        self.assertTrue(res["tests"]["ok"], res)
        self.assertEqual(res["tests"]["python"], str(py))
        self.assertIn(".venv/bin/python", res["tests"]["command"])
        self.assertTrue(
            self.remote_has("master", "tests/test_venvdep.py"))

    def test_gate_skips_venv_without_pytest(self):
        """A venv whose python can't import pytest must not win —
        otherwise the gate can't run and the merge is held unrunnable.
        The fallback interpreter is whatever the resolver lands on
        (system python3, a served-checkout venv, uv) — host-dependent,
        so assert the bad venv lost, not a specific winner."""
        self._pin_repos_conf()
        commit(self.wt, "feature.py", "x=1\n", "work")
        # -S drops site-packages: the shim runs but `import pytest` fails
        bad_py = self._make_venv(self.main,
                                 "#!/bin/sh\nexec python3 -S \"$@\"\n")
        res = dr.close_out(self.card)
        self.assertTrue(res["merged"], res)
        self.assertTrue(res["tests"]["ok"], res["tests"])
        self.assertNotEqual(res["tests"]["python"], str(bad_py),
                            res["tests"])
        self.assertNotIn(str(bad_py), res["tests"]["command"],
                         res["tests"])

    def test_gate_prefers_tree_venv_over_checkout(self):
        """Order: the tree under test's own venv outranks the canonical
        checkout's."""
        self._pin_repos_conf()
        # `-c` probes exit 0 without needing a real pytest — this test
        # only checks candidate order, it never runs the gate.
        shim = '#!/bin/sh\n[ "$1" = "-c" ] && exit 0\nexec python3 "$@"\n'
        wt_py = self._make_venv(self.wt, shim)
        self._make_venv(self.main, shim)
        py = dr.gate_python(self.wt, "chaba",
                            dr.test_gate_config("chaba"))
        self.assertEqual(py, str(wt_py))

    def test_resolve_gate_cmd_pin_and_nonpython(self):
        """An explicit REPO_TESTS "python" pin wins without probing;
        non-python commands pass through untouched."""
        pin = self.tmp / "pinbin" / "python"
        pin.parent.mkdir()
        pin.write_text("#!/bin/sh\nexec python3 \"$@\"\n")
        pin.chmod(0o755)
        cfg = {"python": str(pin)}
        cmd, py = dr._resolve_gate_cmd(
            "python3 -m pytest tests -k x -q", self.wt, "chaba", cfg)
        self.assertEqual(py, str(pin))
        self.assertEqual(cmd, f"{pin} -m pytest tests -k x -q")
        cmd, py = dr._resolve_gate_cmd("make test", self.wt, "chaba", cfg)
        self.assertEqual((cmd, py), ("make test", ""))

    # ----------------------------------------- uv interpreter fallback
    # mn01-class runners (38 'pytest unavailable' held merges
    # 2026-12-01→10, all rescued by merge-sweep): no venv pytest, ambient
    # python3 without pytest, but uv on PATH. The gate rewrites the
    # python-led command to `uv run --with pytest` instead of holding
    # the merge unrunnable.

    def test_uv_gate_cmd_shape(self):
        """Unit: the rewrite keeps the pytest tail, carries the repo's
        uv_with deps, and refuses non-python commands / missing uv."""
        self.assertEqual(dr._uv_gate_cmd("make test", "chaba"), "")
        with mock.patch.object(dr, "_uv_bin", return_value=""):
            self.assertEqual(
                dr._uv_gate_cmd("python3 -m pytest t -q", "chaba"), "")
        with mock.patch.object(dr, "_uv_bin", return_value="/x/uv"):
            cmd = dr._uv_gate_cmd("python3 -m pytest tests -x -q",
                                  "chaba")
            self.assertTrue(
                cmd.startswith("/x/uv run --quiet --no-project"), cmd)
            self.assertIn("--with=pytest", cmd)
            self.assertIn("--with=pyyaml", cmd)
            self.assertTrue(cmd.endswith("python -m pytest tests -x -q"),
                            cmd)
            # unlisted repo falls back to the default dep set
            cmd2 = dr._uv_gate_cmd("python3 -m pytest t -q", "other-repo")
            self.assertIn("--with=pytest", cmd2)
            self.assertIn("--with=pyyaml", cmd2)

    def test_needs_uv_gate(self):
        """The niche is exactly: python-led cmd + no resolved interpreter
        + ambient python3 lacks pytest."""
        with mock.patch.object(dr, "_has_pytest", return_value=True):
            self.assertFalse(
                dr._needs_uv_gate("python3 -m pytest t", ""))
        with mock.patch.object(dr, "_has_pytest", return_value=False):
            self.assertTrue(
                dr._needs_uv_gate("python3 -m pytest t", ""))
            self.assertFalse(
                dr._needs_uv_gate("python3 -m pytest t", "/venv/py"))
            self.assertFalse(dr._needs_uv_gate("make test", ""))

    @unittest.skipUnless(_pytest_on("python3", sys.executable),
                         "pytest not installed")
    def test_gate_uv_fallback_unholds_merge(self):
        """E2e: with no pytest-capable interpreter and a uv binary, the
        close-out merge gate runs the suite under `uv run` and lands —
        instead of the OPS-1191 unrunnable hold."""
        self._pin_repos_conf()
        # fake uv: skip `run` + option tokens, exec the command after
        # `python` (here: real pytest via the ambient interpreter)
        uv = self.tmp / "fakebin" / "uv"
        uv.parent.mkdir(parents=True, exist_ok=True)
        uv.write_text("#!/bin/sh\n"
                      "while [ \"$1\" != python ]; do shift; done\n"
                      "shift\n"
                      "exec python3 \"$@\"\n")
        uv.chmod(0o755)
        commit(self.wt, "feature.py", "x=1\n", "work")
        with mock.patch.object(dr, "_has_pytest", return_value=False), \
                mock.patch.object(dr, "_uv_bin", return_value=str(uv)):
            res = dr.close_out(self.card)
        self.assertTrue(res["merged"], res)
        self.assertTrue(res["tests"]["ok"], res)
        self.assertIn("uv run", res["tests"]["command"])
        self.assertIn("--with=pytest", res["tests"]["command"])
        self.assertEqual(res["tests"]["python"], "uv")
        self.assertTrue(self.remote_has("master", "feature.py"))

    @unittest.skipUnless(
        subprocess.run(["python3", "-c", "import pytest"],
                       capture_output=True).returncode == 0,
        "pytest not installed")
    def test_gate_real_pytest_names_failure(self):
        commit(self.wt, "tests/test_gate_target.py",
               "def test_broke():\n    assert False\n", "red test")
        res = dr.close_out(self.card)
        self.assertFalse(res["merged"], res)
        self.assertTrue(res.get("test_failures"), res)
        self.assertTrue(any("test_broke" in f
                            for f in res["test_failures"]),
                        res["test_failures"])

    # ------------------------------------------ baseline-aware gate
    # Card dispatch-test-baseline-awareness (OPS-0879 — the 2026-10-26
    # OpenCode README-marker incident): a docs-only merge was held by a
    # failure that was already red on origin/master. The gate
    # enumerates the merged tree's full failure set (-x alone reports
    # only the first, so a new failure sorting AFTER a pre-existing
    # one would ride in unseen), re-runs the same focused nodeids on a
    # detached baseline worktree, and holds only for failures absent
    # on base — pre-existing failures are classified, never a veto;
    # new failures are never suppressed.

    def _seed_master_failure(self, name="test_aaa_preexisting"):
        """Push a failing test onto origin/master — the merged tree
        inherits it though the branch never touched it."""
        commit(self.main, f"tests/{name}.py",
               f"def {name}():\n    assert False\n",
               "pre-existing red")
        r = git(self.main, "push", "-q", "origin", "master")
        assert r.returncode == 0, r.stderr

    @unittest.skipUnless(
        subprocess.run(["python3", "-c", "import pytest"],
                       capture_output=True).returncode == 0,
        "pytest not installed")
    def test_gate_baseline_identical_failure_merges(self):
        """The incident itself: only a README-marker-class change, the
        same failure red on base — the merge must land."""
        self._seed_master_failure()
        commit(self.wt, "feature.py", "x=1\n", "marker work")
        res = dr.close_out(self.card)
        self.assertTrue(res["merged"], res)
        self.assertTrue(res["tests"]["ok"], res)
        self.assertIn("pre-existing",
                      res["tests"].get("skipped") or "", res["tests"])
        self.assertIn("test_aaa_preexisting",
                      str(res["tests"].get("baseline_failed")))
        self.assertTrue(self.remote_has("master", "feature.py"))
        notes = dr.close_out_notes(res)
        self.assertTrue(any("pre-existing" in n for n in notes), notes)

    @unittest.skipUnless(
        subprocess.run(["python3", "-c", "import pytest"],
                       capture_output=True).returncode == 0,
        "pytest not installed")
    def test_gate_baseline_new_failure_holds(self):
        """A failure absent on base still vetoes — and the hold names
        the NEW test, not the pre-existing one."""
        self._seed_master_failure()
        commit(self.wt, "tests/test_newregress.py",
               "def test_newregress():\n    assert False\n",
               "new red")
        res = dr.close_out(self.card)
        self.assertFalse(res["merged"], res)
        self.assertEqual(res["test_failures"],
                         ["tests/test_newregress.py::test_newregress"],
                         res["test_failures"])
        self.assertIn("test_aaa_preexisting",
                      str(res["tests"].get("baseline_failed")))
        self.assertFalse(self.remote_has("master",
                                         "tests/test_newregress.py"))
        notes = dr.close_out_notes(res)
        self.assertTrue(any("test_newregress" in n and
                            "pre-existing" in n for n in notes), notes)

    @unittest.skipUnless(
        subprocess.run(["python3", "-c", "import pytest"],
                       capture_output=True).returncode == 0,
        "pytest not installed")
    def test_gate_baseline_late_new_failure_not_suppressed(self):
        """The -x blind spot, closed: the pre-existing failure sorts
        FIRST (test_aaa_*), so failfast never reaches the branch's new
        failure (test_zzz_*). An equality compare of first-failures
        would have let it merge — enumeration must catch it."""
        self._seed_master_failure("test_aaa_preexisting")
        commit(self.wt, "tests/test_zzz_newregress.py",
               "def test_zzz_new():\n    assert False\n",
               "late new red")
        res = dr.close_out(self.card)
        self.assertFalse(res["merged"], res)
        self.assertEqual(res["test_failures"],
                         ["tests/test_zzz_newregress.py::test_zzz_new"],
                         res["test_failures"])

    @unittest.skipUnless(
        subprocess.run(["python3", "-c", "import pytest"],
                       capture_output=True).returncode == 0,
        "pytest not installed")
    def test_gate_baseline_missing_nodeid_is_new(self):
        """A branch-only failing test can't run on base at all — it is
        new by construction and must hold."""
        self._seed_master_failure()
        commit(self.wt, "feature.py", "x=1\n", "work")
        commit(self.wt, "tests/test_branch_only.py",
               "def test_branch_only():\n    assert False\n",
               "branch-only red")
        res = dr.close_out(self.card)
        self.assertFalse(res["merged"], res)
        self.assertIn("test_branch_only",
                      str(res["test_failures"]))


class MergeRetryTest(unittest.TestCase):
    """kanban-dispatch merge_pending_one: a close_out test-gate failure
    rides the same rails as conflicts — verified=False plus an informed
    auto-retry requeue (action.last_failure carries the test names)."""

    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location(
            "kanban_dispatch",
            REPO / "scripts" / "board" / "kanban-dispatch.py")
        cls.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.mod)

    def _merge_card(self, action_yaml: str,
                    res: dict) -> dict:
        mod = self.mod
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        path = Path(td.name) / "gate-card.yml"
        path.write_text(
            "id: gate-card\ncolumn: review\n" + action_yaml)
        with mock.patch.object(dr, "close_out", return_value=res), \
                mock.patch.object(mod, "ops_event"), \
                mock.patch.object(mod, "session_end_notes",
                                  return_value=[]):
            mod.merge_pending_one(path)
        return yaml.safe_load(path.read_text())

    RES = {"merged": False,
           "tests": {"ran": True, "ok": False,
                     "command": "pytest tests",
                     "failed": ["tests/test_x.py::test_broke"]},
           "test_failures": ["tests/test_x.py::test_broke"]}

    def test_testgate_failure_requeues_with_last_failure(self):
        # attempts=1 is the post-claim state (mark_start bumped it); a
        # first failure at the default max_attempts=2 must requeue —
        # the old `att = attempts + 1` double-count made 2 < 2 fail and
        # auto-retry never fired (kanban-autoretry-off-by-one).
        card = self._merge_card(
            "action: {type: dispatch, status: done, task_id: t-gate, "
            "merge_pending: true, attempts: 1}\n", self.RES)
        a = card["action"]
        self.assertEqual(a["status"], "queued")
        self.assertIs(a["verified"], False)
        # attempts is claim-side accounting — merge must not bump it
        self.assertEqual(a["attempts"], 1)
        self.assertIn("test_broke", a["last_failure"])
        self.assertNotIn("task_id", a)
        self.assertTrue(any("attempt 2/2" in (c.get("text") or "")
                            for c in card.get("comms") or []),
                        card.get("comms"))

    def test_retry_budget_exhausted_does_not_requeue(self):
        # attempts == max_attempts (default 2): the budget is spent —
        # no third dispatch, card stays unverified for a human.
        card = self._merge_card(
            "action: {type: dispatch, status: done, task_id: t-gate, "
            "merge_pending: true, attempts: 2}\n", self.RES)
        a = card["action"]
        self.assertNotEqual(a["status"], "queued")
        self.assertIs(a["verified"], False)
        self.assertEqual(a["attempts"], 2)

    def test_max_attempts_override_extends_budget(self):
        # max_attempts: 3 on the card beats the default of 2 — a second
        # failure still leaves one retry slot.
        card = self._merge_card(
            "action: {type: dispatch, status: done, task_id: t-gate, "
            "merge_pending: true, attempts: 2, max_attempts: 3}\n", self.RES)
        a = card["action"]
        self.assertEqual(a["status"], "queued")
        self.assertEqual(a["attempts"], 2)
        self.assertTrue(any("attempt 3/3" in (c.get("text") or "")
                            for c in card.get("comms") or []),
                        card.get("comms"))

    def test_lane_envelope_zero_retries_does_not_requeue(self):
        # ADA-0242 contract: escalation.max_retries:0 caps total
        # dispatches at one — a merge/gate failure must not queue a
        # second attempt even though the generic cap would allow it.
        card = self._merge_card(
            "action: {type: dispatch, status: done, task_id: t-gate, "
            "merge_pending: true, attempts: 1, lane_envelope: {escalation: {max_retries: 0}}}\n",
            self.RES)
        a = card["action"]
        self.assertNotEqual(a["status"], "queued")
        self.assertIs(a["verified"], False)
        self.assertEqual(a["attempts"], 1)
        self.assertFalse(any("auto-retry queued" in (c.get("text") or "")
                             for c in card.get("comms") or []),
                         card.get("comms"))

    def test_autoretry_off_does_not_requeue(self):
        os.environ["KANBAN_AUTORETRY"] = "0"
        self.addCleanup(os.environ.pop, "KANBAN_AUTORETRY")
        card = self._merge_card(
            "action: {type: dispatch, status: done, task_id: t-gate, "
            "merge_pending: true, attempts: 1}\n", self.RES)
        a = card["action"]
        self.assertNotEqual(a["status"], "queued")
        self.assertIs(a["verified"], False)

    def test_clean_merge_stamps_verified(self):
        mod = self.mod
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        path = Path(td.name) / "ok-card.yml"
        path.write_text(
            "id: ok-card\ncolumn: review\n"
            "action: {type: dispatch, status: done, task_id: t-ok, "
            "merge_pending: true}\n")
        res = {"merged": True, "noop": True,
               "session": {"task_id": "t-ok"},
               "note": "dispatch/t-ok already in origin/master"}
        with mock.patch.object(dr, "close_out", return_value=res), \
                mock.patch.object(dr, "unit_exit_evidence",
                                  return_value=(True, "exit_code=0")), \
                mock.patch.object(mod, "session_end_notes",
                                  return_value=[]):
            out = mod.merge_pending_one(path)
        self.assertEqual(out, "noop")
        card = yaml.safe_load(path.read_text())
        self.assertIs(card["action"]["verified"], True)

    def test_transient_merge_failure_keeps_merge_pending(self):
        # dispatch-merge-reconcile: a close_out outcome that is neither
        # merged nor a checked failure (push race exhausted, fetch
        # error, session refs gone) may leave the branch unmerged on
        # origin — the merge_pending marker must SURVIVE phase B so
        # merge-sweep's origin dispatch/* reconcile and the board's
        # 'merge not confirmed' check both see it. Previously the flag
        # was popped unconditionally and the strand was silent.
        card = self._merge_card(
            "action: {type: dispatch, status: done, task_id: t-x, "
            "merge_pending: true, attempts: 1}\n",
            {"merged": False,
             "error": "push rejected after 5 attempt(s) — left for "
                      "merge-sweep: non-fast-forward"})
        a = card["action"]
        self.assertTrue(a.get("merge_pending"))
        self.assertNotEqual(a.get("status"), "queued")
        self.assertNotEqual(a.get("verified"), False)

    def test_noop_close_out_clears_merge_pending(self):
        # a noop session produced nothing to merge — the pending
        # marker has no meaning and must not linger on the card.
        card = self._merge_card(
            "action: {type: dispatch, status: done, task_id: t-np, "
            "merge_pending: true}\n",
            {"merged": False, "noop": True,
             "skipped": "not a dispatch session"})
        self.assertNotIn("merge_pending", card["action"])

    def _finish_card(self, state: str, evidence: tuple) -> dict:
        mod = self.mod
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        path = Path(td.name) / "fin-card.yml"
        path.write_text(
            "id: fin-card\ncolumn: doing\n"
            "action: {type: dispatch, status: running, task_id: t-fin, "
            "runner: tony-dell}\n")
        card = mod.load_card(path)
        with mock.patch.object(mod, "unit_state", return_value=state), \
                mock.patch.object(dr, "unit_exit_evidence",
                                  return_value=evidence):
            msg = mod.finish_one(path, card)
        return card, msg

    def test_finish_marks_done_on_clean_exit(self):
        card, msg = self._finish_card("inactive", (True, "exit_code=0"))
        self.assertEqual(msg, "finished")
        self.assertEqual(card["action"]["status"], "done")
        self.assertEqual(card["column"], "review")
        self.assertTrue(card["action"].get("merge_pending"))

    def test_finish_fails_on_failed_evidence(self):
        # dispatch-empty-closeout-verification-gap: --collect hides
        # Result=exit-code from is-active — the exit_code file is the
        # truth and a failed service is NOT 'finished (ok)'.
        # Stalled-claim lifecycle (dispatch-failed-cards-park-in-doing):
        # a failed claim leaves doing — auto-requeued under the attempts
        # cap, parked failed in backlog only at the cap.
        card, msg = self._finish_card("unknown", (False, "exit_code=1"))
        self.assertEqual(msg, "failed")
        self.assertEqual(card["action"]["status"], "queued")
        self.assertEqual(card.get("column"), "backlog")
        self.assertFalse(card["action"].get("merge_pending"))
        self.assertIn("exit_code=1", card["action"]["result"])
        self.assertIn("exit_code=1",
                      card["action"].get("last_failure", ""))
        self.assertTrue(any("run failed" in c.get("text", "")
                            for c in card.get("comms") or []))
        # at the cap the dead claim parks failed in backlog, not doing
        # (requeue cleared task_id — a fresh claim would re-set it)
        card["action"]["status"] = "running"
        card["action"]["attempts"] = 2
        card["action"]["task_id"] = "t-fin"
        card["column"] = "doing"
        with mock.patch.object(self.mod, "unit_state",
                               return_value="failed"):
            self.assertEqual(self.mod.finish_one(Path("/dev/null"),
                                                 card), "failed")
        self.assertEqual(card["action"]["status"], "failed")
        self.assertEqual(card["column"], "backlog")

    def test_finish_unproven_exit_still_finishes_but_notes(self):
        # no usable record anywhere: finish to review (a killed session
        # can leave real work) but the trail says unproven — the
        # verified stamp stays withheld downstream.
        card, msg = self._finish_card("inactive", (None, "no exit record"))
        self.assertEqual(msg, "finished")
        self.assertEqual(card["action"]["status"], "done")
        self.assertTrue(any("no exit record" in c.get("text", "")
                            for c in card.get("comms") or []))

    def test_merge_with_failed_unit_withholds_verified(self):
        # dispatch-empty-closeout-verification-gap: a merge whose unit
        # FAILED or is unproven must not stamp verified — merge-sweep's
        # gate then holds it for a human instead of auto-closing.
        mod = self.mod
        for evidence in ((False, "exit_code=1"),
                         (None, "no exit record")):
            td = tempfile.TemporaryDirectory()
            self.addCleanup(td.cleanup)
            path = Path(td.name) / "bad-card.yml"
            path.write_text(
                "id: bad-card\ncolumn: review\n"
                "action: {type: dispatch, status: done, task_id: t-x, "
                "merge_pending: true}\n")
            res = {"merged": True, "session": {"task_id": "t-x"},
                   "note": "auto-merged abc12345 (dispatch/t-x) "
                           "→ origin/master"}
            with mock.patch.object(dr, "close_out", return_value=res), \
                    mock.patch.object(dr, "unit_exit_evidence",
                                      return_value=evidence), \
                    mock.patch.object(mod, "session_end_notes",
                                      return_value=[]):
                mod.merge_pending_one(path)
            card = yaml.safe_load(path.read_text())
            self.assertNotEqual(card["action"].get("verified"), True,
                                evidence)
            self.assertTrue(any("verified withheld" in c.get("text", "")
                                for c in card.get("comms") or []),
                            (evidence, card.get("comms")))


class PinContractGateTest(unittest.TestCase):
    """OPS-1326: the merge-sweep pin gate is path-conditional and
    fail-closed. A merge touching a pinned source or the manifest runs
    test_runner_tooling_contract.py; an unrelated merge costs nothing.
    """

    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.wt = Path(self.td.name)
        for args in (["git", "init", "-q", "-b", "master", str(self.wt)],
                     ["git", "-C", str(self.wt), "config", "user.email", "t@t"],
                     ["git", "-C", str(self.wt), "config", "user.name", "t"]):
            r = subprocess.run(args, capture_output=True)
            assert r.returncode == 0, r.stderr
        self.manifest = dr.PIN_MANIFEST
        mpath = self.wt / self.manifest
        mpath.parent.mkdir(parents=True, exist_ok=True)
        mpath.write_text(json.dumps({"tools": {"tool": {
            "source": "scripts/board/tool.py", "dest": "tool.py",
            "sha256": "0" * 64}}}))
        (self.wt / "scripts/board").mkdir(parents=True, exist_ok=True)
        (self.wt / "scripts/board/tool.py").write_text("x=1\n")
        (self.wt / "notes.md").write_text("base\n")
        subprocess.run(["git", "-C", str(self.wt), "add", "-A"], check=True,
                       capture_output=True)
        subprocess.run(["git", "-C", str(self.wt), "commit", "-qm", "base"],
                       check=True, capture_output=True)
        self.base = subprocess.run(
            ["git", "-C", str(self.wt), "rev-parse", "HEAD"],
            capture_output=True, text=True, check=True).stdout.strip()

    def tearDown(self):
        self.td.cleanup()

    def _commit_change(self, path, content):
        p = self.wt / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
        subprocess.run(["git", "-C", str(self.wt), "add", "-A"], check=True,
                       capture_output=True)
        subprocess.run(["git", "-C", str(self.wt), "commit", "-qm", "change"],
                       check=True, capture_output=True)

    @staticmethod
    def _fake_contract(rc=0, output="OK"):
        """Let git through, stub only the contract-test subprocess."""
        real_run = subprocess.run

        def fake(cmd, *args, **kwargs):
            if isinstance(cmd, list) and cmd[:1] == ["git"]:
                return real_run(cmd, *args, **kwargs)
            return subprocess.CompletedProcess(cmd, rc, output, "")

        return mock.patch.object(dr.subprocess, "run", side_effect=fake)

    def test_unrelated_merge_skips_gate(self):
        self._commit_change("notes.md", "new\n")
        with self._fake_contract() as patched:
            result = dr.pin_contract_gate(self.wt, self.base)
        self.assertFalse(any("unittest" in str(c) for c in patched.call_args_list))
        self.assertFalse(result["ran"])
        self.assertTrue(result["ok"])

    def test_pinned_source_change_runs_contract(self):
        self._commit_change("scripts/board/tool.py", "x=2\n")
        with self._fake_contract() as patched:
            result = dr.pin_contract_gate(self.wt, self.base)
        self.assertTrue(result["ran"])
        self.assertTrue(result["ok"])
        self.assertEqual(result["paths"], ["scripts/board/tool.py"])
        cmd = " ".join(patched.call_args.args[0])
        self.assertIn("test_runner_tooling_contract.py", cmd)

    def test_manifest_change_runs_contract(self):
        self._commit_change(self.manifest, '{"tools": {}}')
        with self._fake_contract():
            result = dr.pin_contract_gate(self.wt, self.base)
        self.assertTrue(result["ran"])
        self.assertEqual(result["paths"], [self.manifest])

    def test_contract_failure_holds_merge(self):
        self._commit_change("scripts/board/tool.py", "x=2\n")
        with self._fake_contract(rc=1, output="FAILED test_pin_hashes_match_sources"):
            result = dr.pin_contract_gate(self.wt, self.base)
        self.assertFalse(result["ok"])
        self.assertTrue(result["failed"])

    def test_deleted_manifest_fails_closed(self):
        (self.wt / self.manifest).unlink()
        subprocess.run(["git", "-C", str(self.wt), "add", "-A"], check=True,
                       capture_output=True)
        subprocess.run(["git", "-C", str(self.wt), "commit", "-qm", "del"],
                       check=True, capture_output=True)
        result = dr.pin_contract_gate(self.wt, self.base)
        self.assertFalse(result["ok"])
        self.assertIn("deleted", result["error"])


if __name__ == "__main__":
    unittest.main()
