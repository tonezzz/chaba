"""End-to-end tests for merge-sweep (scripts/board/merge-sweep.py —
card dispatch-merge-sweep).

Builds a bare origin + a 'served' clone + a separate 'runner' clone with
a dispatch session worktree in a tmpdir — the stranded-branch case: the
runner finished work but never reached origin, so the sweep fetches the
head over the runner's path and merges into the served checkout.

Covers: clean merge lands + verified stamp, strict stop-and-report
conflicts (no side taken), dirty worktree flag, failed-run flag,
in-flight skip, stale-running rescue, comms task_id resolution, the
zombie flag, the verified gate (2026-10-09 nest-mgr incident:
exit==0 evidence + real deliverable + auto_done_when, else fail +
requeue), and the verified drain (2026-10-10 kanban-review-auto-close:
verified verify/absent-kind cards close themselves; decide/triage and
open-request cards hold in review, idempotently). No network, no
systemd — all git ops stay in the tmpdir;
the 'remote runner' is exercised through the local code path (identical
git semantics, ssh is only the transport). The task dir fixture writes
exit_code=0 — the evidence tier the verified gate prefers.
"""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
from unittest import mock
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "board"))
import dispatch_repos as dr  # noqa: E402
import importlib.util  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "merge_sweep", REPO / "scripts" / "board" / "merge-sweep.py")
ms = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ms)

TID = "20990101-000000-test-sweep"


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
    """One fixture per test: origin(bare) + served(clone, the merge
    target) + runner(clone) + session worktree + card dir."""

    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        self._env = {}
        for k in ("DISPATCH_DIR", "CHABA_REPO", "MERGE_SWEEP_TARGETS",
                  "BOARD_API", "ZOMBIE_AGE_H", "ZOMBIE_IDLE_MIN"):
            self._env[k] = os.environ.get(k)
        os.environ["DISPATCH_DIR"] = str(self.tmp / "dispatch")
        os.environ["BOARD_API"] = "http://127.0.0.1:9"  # refuse fast

        # bare origin with a base commit
        self.origin = self.tmp / "origin.git"
        self.origin.mkdir()
        r = subprocess.run(["git", "init", "-q", "--bare", "-b",
                            "master", str(self.origin)],
                           capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        seed = self.tmp / "seed"
        subprocess.run(["git", "clone", "-q", str(self.origin),
                        str(seed)], capture_output=True)
        commit(seed, "file.txt", "base\n", "base")
        r = git(seed, "push", "-q", "-u", "origin", "master")
        assert r.returncode == 0, r.stderr

        # the served checkout (merge target) and the runner's clone
        self.served = self.tmp / "served"
        subprocess.run(["git", "clone", "-q", str(self.origin),
                        str(self.served)], capture_output=True)
        # merges run inside served — needs local identity (global may
        # be unset, e.g. tony-dell has none)
        git(self.served, "config", "user.name", "t")
        git(self.served, "config", "user.email", "t@t")
        self.runner_repo = self.tmp / "runner-repo"
        subprocess.run(["git", "clone", "-q", str(self.origin),
                        str(self.runner_repo)], capture_output=True)

        # session worktree on the 'runner' (linked wt of runner-repo)
        self.wt = self.tmp / f"dispatch-wt-{TID}"
        r = git(self.runner_repo, "worktree", "add", "-q",
                str(self.wt), "-b", f"dispatch/{TID}", "origin/master")
        assert r.returncode == 0, r.stderr

        # task registry on the 'runner' (local probe reads DISPATCH_DIR)
        task = self.tmp / "dispatch" / "tasks" / TID
        task.mkdir(parents=True)
        (task / "meta.json").write_text(json.dumps(
            {"repo": "chaba", "worktree": str(self.wt),
             "branch": f"dispatch/{TID}",
             "default_branch": "master",
             "unit": f"devin-task-{TID}"}))
        # default exit evidence: a clean exit. The verified gate's other
        # tiers (meta.result, unit, journal, finish comms) are exercised
        # by removing/overwriting this file per test.
        (task / "exit_code").write_text("0\n")
        # backdate beyond the KNB-3219 push-grace window: these fixtures
        # simulate long-finished dispatches — a fresh exit_code mtime
        # would (correctly) defer zero-deliverable verdicts one pass
        backdated = time.time() - 2000
        os.utime(task / "exit_code", (backdated, backdated))
        self.task_dir = task

        # cards dir + merge target map (module-level constants patched)
        self.cards = self.tmp / "cards-repo/docs/ssot/kanban/cards"
        self.cards.mkdir(parents=True)
        self._mod = {
            "CARD_DIR": ms.CARD_DIR, "SERVED": dict(ms.SERVED),
            "API": ms.API, "RENDER": ms.RENDER,
            "ZOMBIE_AGE_S": ms.ZOMBIE_AGE_S,
            "ZOMBIE_IDLE_S": ms.ZOMBIE_IDLE_S,
            "CHABA_REPO": ms.CHABA_REPO,
        }
        ms.CARD_DIR = self.cards
        ms.SERVED = {"chaba": str(self.served)}
        ms.API = "http://127.0.0.1:9"
        ms.RENDER = Path("/nonexistent-render")

    def tearDown(self) -> None:
        for k, v in self._mod.items():
            setattr(ms, k, v)
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self._td.cleanup()

    # ------------------------------------------------------- helpers
    def write_card(self, cid: str = "test-card", **kw) -> dict:
        card = {"id": cid, "column": "review",
                "action": {"type": "dispatch", "status": "done",
                           "task_id": TID, "repo": "chaba"},
                "comms": []}
        card.update(kw)
        (self.cards / f"{cid}.yml").write_text(
            yaml.safe_dump(card, allow_unicode=True, sort_keys=False))
        return card

    def read_card(self, cid: str = "test-card") -> dict:
        return yaml.safe_load((self.cards / f"{cid}.yml").read_text())

    def remote_has(self, ref: str, path: str) -> bool:
        r = subprocess.run(
            ["git", "--git-dir", str(self.origin), "show",
             f"{ref}:{path}"], capture_output=True, text=True)
        return r.returncode == 0

    def remote_master_parents(self) -> int:
        r = subprocess.run(
            ["git", "--git-dir", str(self.origin), "cat-file", "-p",
             "master"], capture_output=True, text=True)
        return r.stdout.count("\nparent ")

    # --------------------------------------------------------- tests
    def test_stranded_branch_merges_and_verifies(self):
        commit(self.wt, "feature.py", "print('hi')\n", "work")
        card = self.write_card()
        changed = ms.sweep_card(card, {}, dry=False)
        self.assertTrue(changed)
        self.assertTrue(self.remote_has("master", "feature.py"))
        self.assertGreaterEqual(self.remote_master_parents(), 2)  # --no-ff
        c = self.read_card()
        self.assertIs(c["action"].get("verified"), True)
        self.assertTrue(any("merge-sweep" in m.get("text", "")
                            for m in c.get("comms") or []), c["comms"])

    def test_nothing_produced_fails_and_requeues(self):
        # the nest-mgr repro: clean unit exit, but the branch head is
        # the base tip — zero commits, no outcome doc -> NOT verified;
        # the attempt is marked failed and requeued.
        before = subprocess.run(
            ["git", "--git-dir", str(self.origin), "rev-parse",
             "master"], capture_output=True, text=True).stdout.strip()
        card = self.write_card()  # wt head == base — nothing new
        changed = ms.sweep_card(card, {}, dry=False)
        self.assertTrue(changed)
        c = self.read_card()
        a = c["action"]
        self.assertIs(a.get("verified"), False)  # checked, NOT verified
        self.assertEqual(a.get("status"), "queued")  # retry path
        # attempts counts claims (mark_start) — the gate failure itself
        # doesn't consume a dispatch slot
        self.assertFalse(a.get("attempts"))
        self.assertNotIn("task_id", a)
        self.assertTrue(a.get("last_failure"))
        self.assertTrue(any("verified gate failed" in m.get("text", "")
                            for m in c.get("comms") or []), c["comms"])
        after = subprocess.run(
            ["git", "--git-dir", str(self.origin), "rev-parse",
             "master"], capture_output=True, text=True).stdout.strip()
        self.assertEqual(before, after)

    def test_zero_commit_within_push_grace_defers_then_fails(self):
        # KNB-3219 (OPS-3216 demo): a zero-deliverable verdict inside
        # the push-grace window races the closeout push — failing here
        # spawned a duplicate retry dispatch. First pass must defer
        # quietly (no zero_commit stamp, no requeue); once the exit
        # evidence ages past the grace the normal fail fires.
        card = self.write_card()  # wt head == base — nothing new
        fresh = time.time()
        os.utime(self.task_dir / "exit_code", (fresh, fresh))
        ms.sweep_card(card, {}, dry=False)
        c = self.read_card()
        a = c["action"]
        self.assertFalse((a.get("sweep") or {}).get("zero_commit"),
                         a.get("sweep"))
        self.assertNotEqual(a.get("status"), "queued",
                            "grace pass must not requeue")
        self.assertTrue(any("push may still be in flight" in
                            m.get("text", "") or "re-evaluating next pass"
                            in m.get("text", "")
                            for m in c.get("comms") or []),
                        [m.get("text", "")[:80]
                         for m in c.get("comms") or []])
        # aged past the grace -> the same empty delivery fails normally
        old = time.time() - 2000
        os.utime(self.task_dir / "exit_code", (old, old))
        ms.sweep_card(self.read_card(), {}, dry=False)
        c = self.read_card()
        a = c["action"]
        self.assertTrue((a.get("sweep") or {}).get("zero_commit"),
                        a.get("sweep"))
        self.assertEqual(a.get("status"), "queued")

    def test_empty_session_on_moved_base_fails_and_stamps(self):
        # the exact 2026-10-25/26 burn (dispatch-empty-closeout-
        # verification-gap): zero commits, origin/master moved on after
        # the worktree was cut — the head is an old base commit on the
        # first-parent chain, NOT delivered work. The gate fails the
        # attempt, requeues, and stamps sweep.zero_commit for the QC
        # scoreboard.
        commit(self.served, "moved.txt", "upstream moved\n", "upstream")
        r = git(self.served, "push", "-q", "origin", "master")
        assert r.returncode == 0, r.stderr
        card = self.write_card()  # wt head == old base commit
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        c = self.read_card()
        a = c["action"]
        self.assertIs(a.get("verified"), False)
        self.assertEqual(a.get("status"), "queued")
        self.assertTrue((a.get("sweep") or {}).get("zero_commit"),
                        a.get("sweep"))
        self.assertIn("nothing committed",
                      str(a.get("last_failure") or ""))

    # ------------------------------------------- no-op justification
    # merge-sweep-zero-commit-gate-v2: the 2026-12-05/06 'no delivered
    # work — nothing committed' burns were mostly LEGIT no-ops (spec
    # already satisfied, investigation found nothing to change) with
    # no way to say so — retries exhausted and cards stranded. Gate
    # (b) now accepts an explicit 'no-op: <reason>' comms declaration
    # as the deliverable; zero-commit + no marker fails with a retry
    # hint instead.

    def test_noop_marker_verifies_empty_session(self):
        # zero commits + 'no-op: <reason>' in card comms + clean exit
        # -> verified and auto-closed; no retry burn.
        card = self.write_card(comms=[
            {"at": "2026-12-06 12:00", "from": "devin",
             "text": "no-op: spec already satisfied on master — "
                     "nothing to change"}])
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        c = self.read_card()
        a = c["action"]
        self.assertIs(a.get("verified"), True)
        self.assertEqual(a.get("status"), "done")
        self.assertEqual(c.get("column"), "done")
        self.assertTrue(any("no-op declared" in m.get("text", "")
                            for m in c.get("comms") or []), c["comms"])

    def test_noop_marker_scoped_to_latest_attempt(self):
        # a PREVIOUS attempt's marker can't excuse the current empty
        # run — the comms scan stops at the newest 'started
        # devin-task-' line (the same attempt boundary task_id_for
        # resolves sessions by).
        card = self.write_card(comms=[
            {"at": "2026-12-05 13:00", "from": "devin",
             "text": "no-op: first attempt found nothing to do"},
            {"at": "2026-12-06 12:00", "from": "chaba",
             "text": f"started devin-task-{TID} on {ms.HOST} "
                     "(dispatch)"},
            {"at": "2026-12-06 12:30", "from": "chaba",
             "text": f"finished (ok): exit=0 — devin-dispatch logs {TID}"}])
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        c = self.read_card()
        a = c["action"]
        self.assertIs(a.get("verified"), False)
        self.assertEqual(a.get("status"), "queued")
        self.assertTrue((a.get("sweep") or {}).get("zero_commit"), a)

    def test_noop_marker_must_open_line(self):
        # 'no-op:' quoted mid-sentence is not a declaration — the
        # gate's own retry hint uses exactly that shape and must
        # never self-match on the next pass.
        card = self.write_card(comms=[
            {"at": "2026-12-06 12:00", "from": "chaba",
             "text": "merge-sweep: verified gate failed — no delivered "
                     "work; retry hint: post 'no-op: <reason>' to card "
                     "comms when the session produced nothing"}])
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        a = self.read_card()["action"]
        self.assertIs(a.get("verified"), False)
        self.assertEqual(a.get("status"), "queued")

    def test_noop_marker_does_not_excuse_failed_unit(self):
        # the marker satisfies gate (b) only — a nonzero exit still
        # holds the card for a human, never verifies on the excuse.
        (self.task_dir / "exit_code").write_text("1\n")
        card = self.write_card(comms=[
            {"at": "2026-12-06 12:00", "from": "devin",
             "text": "no-op: nothing to change"}])
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        c = self.read_card()
        a = c["action"]
        self.assertNotEqual(a.get("verified"), True)
        self.assertTrue((a.get("sweep") or {}).get("verify_hold"), a)
        self.assertNotEqual(a.get("status"), "queued")

    def test_zero_commit_retry_hint_names_noop_escape(self):
        # the failure is not a silent strand: the card comms note AND
        # action.last_failure (RETRY_RAILS' prior-failure slot for the
        # next session) both carry the escape hatch.
        card = self.write_card()
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        c = self.read_card()
        a = c["action"]
        self.assertIs(a.get("verified"), False)
        self.assertEqual(a.get("status"), "queued")
        self.assertIn("no-op", str(a.get("last_failure") or ""))
        self.assertTrue(any("no-op" in m.get("text", "")
                            for m in c.get("comms") or []), c["comms"])

    def test_noop_reason_marker_shapes(self):
        # the declaration grammar: 'no-op: <reason>' (any case, common
        # markdown prefixes) with a non-empty reason; bare 'no-op:' and
        # mid-line mentions don't count.
        self.assertEqual(ms.noop_reason({"comms": [
            {"text": "no-op: already fixed upstream"}]}),
            "already fixed upstream")
        self.assertEqual(ms.noop_reason({"comms": [
            {"text": "- NO-OP:  kk-mac offline, blocked"}]}),
            "kk-mac offline, blocked")
        self.assertEqual(ms.noop_reason({"comms": [
            {"text": "no-op:"}]}), "")
        self.assertEqual(ms.noop_reason({"comms": [
            {"text": "note: see no-op: x"}]}), "")
        self.assertEqual(ms.noop_reason({"comms": []}), "")
        self.assertEqual(ms.noop_reason({}), "")

    # ------------------- gitignored-artifact profile-run lane
    # ops-merge-gate-gitignored-artifact (the 2026-12-15 OPS-2558 paid
    # canary): executor=opencode:profile-run's deliverable is the
    # verified artifact under gitignored evals/ — the session branch
    # carries zero commits BY DESIGN. The gate reads the taskdir
    # closeout evidence (profile-verified.json + artifact_landed +
    # verifier pass + artifact.out) instead of a diff: complete
    # evidence verifies without a merge; incomplete evidence HOLDS
    # (never fails/requeues) because finish_profile_dispatch owns the
    # verdict.

    def _profile_run_meta(self) -> None:
        meta = json.loads((self.task_dir / "meta.json").read_text())
        meta["executor"] = "opencode:profile-run"
        (self.task_dir / "meta.json").write_text(json.dumps(meta))

    def _profile_evidence(self, card: str = "test-card",
                          landed: bool = True) -> None:
        (self.task_dir / "profile-verified.json").write_text(json.dumps(
            {"card": card, "job": TID, "stage": "S3",
             "artifact_sha256": "ab" * 32, "run_dir": "/x/runs/1"}))
        (self.task_dir / "artifact.out").write_text("artifact\n")
        (self.task_dir / "usage.json").write_text(json.dumps(
            {"executor": "opencode:profile-run",
             "artifact_landed": landed, "verifier_pass": True,
             "verdict": "pass"}))

    def test_profile_run_verified_artifact_closes_without_merge(self):
        # the OPS-2558 repro: exit=0, verifier pass, sha256 recorded —
        # but evals/opencode-lane/out/ is gitignored so the branch has
        # nothing to merge. verified must stamp anyway.
        self._profile_run_meta()
        self._profile_evidence()
        card = self.write_card()  # wt head == base — zero commits
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        c = self.read_card()
        a = c["action"]
        self.assertIs(a.get("verified"), True)
        self.assertEqual(a.get("status"), "done")
        self.assertEqual(c.get("column"), "done")  # auto-closed
        self.assertTrue(any("profile-run artifact verified" in
                            m.get("text", "") for m in c.get("comms") or []),
                        c.get("comms"))

    def test_profile_run_pending_closeout_holds_not_fails(self):
        # executor=opencode:profile-run exited but the runner closeout
        # hasn't written profile-verified.json yet — merge-sweep must
        # HOLD (verify_hold flag), never fail+requeue over a commit
        # delta that is zero by design.
        self._profile_run_meta()
        card = self.write_card()
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        c = self.read_card()
        a = c["action"]
        self.assertIsNot(a.get("verified"), True)
        self.assertEqual(a.get("status"), "done")  # untouched
        self.assertNotEqual(a.get("status"), "queued")
        self.assertNotEqual(a.get("status"), "failed")
        sw = a.get("sweep") or {}
        self.assertTrue(sw.get("verify_hold"), sw)
        self.assertFalse(sw.get("zero_commit"), sw)
        self.assertEqual(c.get("column"), "review")

    def test_profile_run_pending_with_branch_commits_holds_no_merge(self):
        # OPS-3960 incident (2027-01-01): branch-code runs carry commits
        # BY DESIGN — so a pending closeout verdict with a non-empty
        # branch fell through the old `pending and ok_b is False` hold
        # and auto-merged on exit=0 + files-changed, bypassing the
        # independent_devin attestation entirely. (The OPS-3865 pilot
        # only looked correct — the attestation happened to land before
        # the sweep pass.) Pending must hold whatever the branch delta;
        # the merge belongs to the attestation channel.
        self._profile_run_meta()
        commit(self.wt, "branch_work.py", "x = 1\n", "branch work")
        card = self.write_card()
        ms.sweep_card(card, {}, dry=False)
        c = self.read_card()
        a = c["action"]
        self.assertIsNot(a.get("verified"), True)
        self.assertTrue((a.get("sweep") or {}).get("verify_hold"),
                        (a.get("sweep"), c.get("comms")))
        self.assertFalse(self.remote_has("master", "branch_work.py"))

    def test_profile_run_evidence_for_other_card_holds(self):
        # a profile-verified.json naming a DIFFERENT card is not this
        # card's deliverable — pending, not verified.
        self._profile_run_meta()
        self._profile_evidence(card="some-other-card")
        card = self.write_card()
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        c = self.read_card()
        self.assertIsNot(c["action"].get("verified"), True)
        self.assertTrue((c["action"].get("sweep") or {})
                        .get("verify_hold"))

    def test_profile_run_unlanded_artifact_holds(self):
        # profile-verified.json present but artifact_landed=false —
        # inconsistent evidence stays pending, never verified.
        self._profile_run_meta()
        self._profile_evidence(landed=False)
        card = self.write_card()
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        c = self.read_card()
        self.assertIsNot(c["action"].get("verified"), True)
        self.assertTrue((c["action"].get("sweep") or {})
                        .get("verify_hold"))

    def test_profile_run_pending_keeps_worktree(self):
        # the gitignored run dir lives only in the worktree — the
        # merge lane's worktree GC must not reap it while the
        # artifact verdict is pending (or after verified).
        self._profile_run_meta()
        card = self.write_card()
        # dry-run would print the GC line if it fired; call the guard
        # path directly through sweep (ancestor -> gc_runner_worktree)
        probe = {"meta": {"executor": "opencode:profile-run"},
                 "worktree": str(self.wt), "wt_exists": True,
                 "branch": f"dispatch/{TID}", "usage": {},
                 "profile_verified": None, "artifact_out": False}
        self.assertFalse(ms.gc_runner_worktree(
            card, "", probe, "abc123", TID, dry=False))
        self.assertTrue(self.wt.is_dir())

    def test_terminal_column_preserves_action_state(self):
        # KNB-0893: a card already in done is terminal — the sweep must
        # not rewrite its workflow fields even when action.status
        # disagrees (a stale checkout shows exactly this shape).
        card = self.write_card(
            column="done",
            action={"type": "dispatch", "status": "running",
                    "task_id": TID, "repo": "chaba"})
        self.assertFalse(ms.sweep_card(card, {}, dry=False))
        c = self.read_card()
        self.assertEqual(c["column"], "done")
        self.assertEqual(c["action"]["status"], "running")

    def test_bookkeeping_write_preserves_updated(self):
        # KNB-0893 vector: a stamp/comms write must NOT fabricate a
        # newer `updated` — on a stale checkout that stamp then wins
        # the card-union scalar merge and resurrects upstream's newer
        # column/status. Workflow mutations (fail_attempt) still bump.
        card = self.write_card(
            column="review",
            updated="2026-10-20 00:00",
            action={"type": "dispatch", "status": "done",
                    "task_id": TID, "repo": "chaba"})
        ms.stamp("test-card", "probe_flag", "x", dry=False)
        c = self.read_card()
        self.assertEqual(c.get("updated"), "2026-10-20 00:00")
        self.assertEqual((c["action"].get("sweep") or {})
                         .get("probe_flag"), "x")
        # a real workflow mutation still touches updated
        self.assertTrue(ms.fail_attempt(card, "gate evidence", dry=False))
        c = self.read_card()
        self.assertNotEqual(c.get("updated"), "2026-10-20 00:00")
        self.assertIs(c["action"].get("verified"), False)

    def test_failed_unit_work_not_merged_requeued(self):
        # unit crashed after committing — unmerged partial work is not
        # auto-merged; the card requeues with the exit evidence.
        commit(self.wt, "partial.py", "x=1\n", "partial work")
        (self.task_dir / "exit_code").write_text("1\n")
        card = self.write_card()
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        self.assertFalse(self.remote_has("master", "partial.py"))
        a = self.read_card()["action"]
        self.assertIs(a.get("verified"), False)
        self.assertEqual(a.get("status"), "queued")
        self.assertIn("exit_code=1", a.get("last_failure") or "")

    def test_gate_failure_respects_attempt_cap(self):
        # max_attempts counts total dispatches (attempts is bumped at
        # claim): attempts=2 at the default cap -> marked failed, no
        # requeue.
        (self.task_dir / "exit_code").write_text("1\n")
        commit(self.wt, "p.py", "x=1\n", "partial")
        card = self.write_card(
            action={"type": "dispatch", "status": "done",
                    "task_id": TID, "repo": "chaba", "attempts": 2})
        ms.sweep_card(card, {}, dry=False)
        a = self.read_card()["action"]
        self.assertEqual(a.get("status"), "failed")
        self.assertIs(a.get("verified"), False)
        self.assertFalse(self.remote_has("master", "p.py"))

    def test_gate_failure_lane_envelope_zero_retries_parks(self):
        # ADA-0242 contract: a typed lane_envelope may tighten the retry
        # budget — escalation.max_retries:0 means one dispatch total,
        # so a verified-gate failure parks instead of requeueing.
        (self.task_dir / "exit_code").write_text("1\n")
        commit(self.wt, "p.py", "x=1\n", "partial")
        card = self.write_card(
            action={"type": "dispatch", "status": "done",
                    "task_id": TID, "repo": "chaba", "attempts": 1,
                    "lane_envelope": {"escalation":
                                      {"max_retries": 0}}})
        ms.sweep_card(card, {}, dry=False)
        a = self.read_card()["action"]
        self.assertEqual(a.get("status"), "failed")
        self.assertIs(a.get("verified"), False)
        self.assertEqual(a.get("attempts"), 1)
        self.assertFalse(self.remote_has("master", "p.py"))

    # -------------------- zero-commit retry classification
    # ops-dispatch-zero-commit-retry (the 2026-12-19 lab-book-advisory-
    # overlay burn): exit=0 + zero commits is a mechanical
    # provider/session failure — merge-sweep auto-retries it under the
    # attempt cap with a 'zero-commit retry n/N' comm, parks loudly at
    # the cap or on a consecutive streak, and never retries over
    # salvage evidence.

    def test_zero_commit_retry_comm_and_streak(self):
        # under the cap: queued + 'zero-commit retry n/N' comm +
        # streak counter for the escalation lane.
        card = self.write_card()
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        c = self.read_card()
        a = c["action"]
        self.assertEqual(a.get("status"), "queued")
        self.assertEqual(c.get("column"), "backlog")
        sw = a.get("sweep") or {}
        self.assertTrue(sw.get("zero_commit"))
        self.assertEqual(sw.get("zero_commit_streak"), 1)
        self.assertTrue(any("zero-commit retry 1/2" in m.get("text", "")
                            for m in c.get("comms") or []), c["comms"])

    def test_zero_commit_at_cap_parks_with_investigation_comm(self):
        # attempts already at the cap: failed, NOT queued, and the comm
        # names the provider/session suspicion + investigation — never
        # a silent review park.
        card = self.write_card(
            action={"type": "dispatch", "status": "done",
                    "task_id": TID, "repo": "chaba", "attempts": 2})
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        c = self.read_card()
        a = c["action"]
        self.assertEqual(a.get("status"), "failed")
        self.assertEqual(c.get("column"), "backlog")
        self.assertEqual((a.get("sweep") or {}).get(
            "zero_commit_streak"), 1)
        texts = [m.get("text", "") for m in c.get("comms") or []]
        self.assertTrue(any("zero-commit x1" in t
                            and "needs investigation" in t
                            for t in texts), texts)

    def test_consecutive_zero_commit_escalates(self):
        # second consecutive empty dispatch under the attempt cap:
        # auto-retry stops — likely systemic provider/session fault.
        card = self.write_card(
            action={"type": "dispatch", "status": "done",
                    "task_id": TID, "repo": "chaba", "attempts": 1,
                    "sweep": {"zero_commit_streak": 1}})
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        c = self.read_card()
        a = c["action"]
        self.assertEqual(a.get("status"), "failed")  # NOT requeued
        self.assertEqual((a.get("sweep") or {}).get(
            "zero_commit_streak"), 2)
        texts = [m.get("text", "") for m in c.get("comms") or []]
        self.assertTrue(any("zero-commit x2 consecutive" in t
                            and "auto-retry stopped" in t
                            for t in texts), texts)

    def test_nonzero_failure_resets_zero_commit_streak(self):
        # a real failure (unit exit!=0 on committed work) is not a
        # zero-commit — it requeues on the generic path and breaks the
        # consecutive streak.
        commit(self.wt, "p.py", "x=1\n", "partial")
        (self.task_dir / "exit_code").write_text("1\n")
        card = self.write_card(
            action={"type": "dispatch", "status": "done",
                    "task_id": TID, "repo": "chaba", "attempts": 1,
                    "sweep": {"zero_commit_streak": 1}})
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        a = self.read_card()["action"]
        self.assertEqual(a.get("status"), "queued")
        self.assertEqual((a.get("sweep") or {}).get(
            "zero_commit_streak"), 0)
        c = self.read_card()
        self.assertFalse(any("zero-commit" in m.get("text", "")
                             for m in c.get("comms") or []),
                         c["comms"])

    def test_zero_commit_merge_conflict_not_retried_as_empty(self):
        # 'commits exist but merge failed' keeps the existing path —
        # the conflict request fires, never the zero-commit retry.
        commit(self.wt, "file.txt", "branch\n", "conflicting work")
        other = self.tmp / "other"
        subprocess.run(["git", "clone", "-q", str(self.origin),
                        str(other)], capture_output=True)
        commit(other, "file.txt", "served\n", "served move")
        r = git(other, "push", "-q", "origin", "master")
        assert r.returncode == 0, r.stderr
        # the session branch diverged before base moved — merge_strict
        # hits the file.txt conflict and takes the conflict-request
        # path, never the zero-commit fail_attempt lane
        card = self.write_card()
        ms.sweep_card(card, {}, dry=False)
        c = self.read_card()
        a = c["action"]
        self.assertFalse((a.get("sweep") or {}).get(
            "zero_commit_streak"))
        self.assertFalse(any("zero-commit" in m.get("text", "")
                             for m in c.get("comms") or []),
                         c["comms"])

    def test_zero_commit_salvage_skips_auto_retry(self):
        # verify-pending partial work (uncommitted worktree files whose
        # status probe was unreadable) must not be retried over — the
        # card parks failed with an investigation comm.
        card = self.write_card()
        self.assertTrue(ms.fail_attempt(
            card, "no delivered work — nothing committed", dry=False,
            zero_commit=True, salvage=True))
        c = self.read_card()
        a = c["action"]
        self.assertEqual(a.get("status"), "failed")
        self.assertIs(a.get("verified"), False)
        texts = [m.get("text", "") for m in c.get("comms") or []]
        self.assertTrue(any("salvage" in t and "investigation" in t
                            for t in texts), texts)

    # -------------------- capability-mismatch re-route
    # ops-executor-capability-floor POINT 2 (the 2026-12-19
    # lab-database-catalog burn): OPS-1741 retries a zero-commit
    # dispatch on the SAME executor — right for a provider flake, a
    # deterministic re-failure for a capability mismatch. A floored
    # small executor + repo-code spec + trivially-small session bumps
    # one tier (EXECUTOR_TIER_UP) before re-queue; anything else keeps
    # the executor.

    _REPO_SPEC = ("Database-tier catalog — Extend "
                  "scripts/data-asset-catalog.py -> "
                  "docs/ssot/generated/data-assets-db.yml; "
                  "cash_summary.json is one surface")

    def _meta_executor(self, executor: str, started: str = "") -> None:
        meta = json.loads((self.task_dir / "meta.json").read_text())
        meta["executor"] = executor
        if started:
            meta["started_at"] = started
        (self.task_dir / "meta.json").write_text(json.dumps(meta))

    def test_zero_commit_capability_mismatch_reroutes_devin(self):
        # OPS-2658 replay: kk_mac_local + repo-code spec + ~2k tokens /
        # ~2min session -> the retry stamps executor=devin and drops
        # the old executor's contract fields.
        self._meta_executor("kk_mac_local",
                            started="2026-12-19T05:16:00+00:00")
        (self.task_dir / "usage.json").write_text(json.dumps(
            {"usage": {"prompt_eval_count": 1800,
                       "eval_count": 151}}))
        card = self.write_card(
            title="Database-tier catalog",
            spec=self._REPO_SPEC,
            action={"type": "dispatch", "status": "done",
                    "task_id": TID, "repo": "chaba",
                    "executor": "kk_mac_local", "task_class": "summary",
                    "lane_envelope": {"executor": "opencode",
                                      "profile": "free_lane"}})
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        c = self.read_card()
        a = c["action"]
        self.assertEqual(a.get("status"), "queued")
        self.assertEqual(a.get("executor"), "devin")
        self.assertNotIn("task_class", a)
        self.assertNotIn("lane_envelope", a)
        texts = [m.get("text", "") for m in c.get("comms") or []]
        self.assertTrue(any("capability floor" in t
                            and "kk_mac_local -> devin" in t
                            for t in texts), texts)

    def test_zero_commit_big_session_keeps_executor(self):
        # same executor + repo spec but a LARGE session — provider
        # flake, not capability mismatch: the retry keeps
        # kk_mac_local and posts no floor comm. No started_at: the
        # token count alone must decide (a wall-clock duration would
        # make the test time-dependent).
        self._meta_executor("kk_mac_local")
        (self.task_dir / "usage.json").write_text(json.dumps(
            {"usage": {"prompt_eval_count": 40000,
                       "eval_count": 9000}}))
        card = self.write_card(
            title="Database-tier catalog",
            spec=self._REPO_SPEC,
            action={"type": "dispatch", "status": "done",
                    "task_id": TID, "repo": "chaba",
                    "executor": "kk_mac_local", "task_class": "summary"})
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        c = self.read_card()
        a = c["action"]
        self.assertEqual(a.get("status"), "queued")
        self.assertEqual(a.get("executor"), "kk_mac_local")
        texts = [m.get("text", "") for m in c.get("comms") or []]
        self.assertFalse(any("capability floor" in t
                             for t in texts), texts)

    def test_zero_commit_devin_stays_devin(self):
        # devin is top tier — a tiny zero-commit run on a repo spec is
        # provider_flake: same executor, no floor comm.
        self._meta_executor("devin")
        card = self.write_card(
            title="Fix scripts/x.py", spec=self._REPO_SPEC,
            action={"type": "dispatch", "status": "done",
                    "task_id": TID, "repo": "chaba",
                    "executor": "devin"})
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        c = self.read_card()
        a = c["action"]
        self.assertEqual(a.get("status"), "queued")
        self.assertEqual(a.get("executor"), "devin")
        texts = [m.get("text", "") for m in c.get("comms") or []]
        self.assertFalse(any("capability floor" in t
                             for t in texts), texts)

    def test_no_exit_record_with_work_holds(self):
        # produced work, mergeable, but no usable exit record anywhere
        # (pre-exit_code era) -> merge lands, verified is withheld and
        # flagged for a human instead of stamped on faith.
        (self.task_dir / "exit_code").unlink()
        commit(self.wt, "legacy.py", "x=1\n", "old-session work")
        card = self.write_card(
            column="doing",
            action={"type": "dispatch", "status": "running",
                    "task_id": TID, "repo": "chaba"})
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        self.assertTrue(self.remote_has("master", "legacy.py"))
        c = self.read_card()
        self.assertNotEqual(c["action"].get("verified"), True)
        self.assertTrue((c["action"].get("sweep") or {})
                        .get("verify_hold"))

    def test_auto_done_when_defers_to_kanban_act(self):
        # produced work + clean exit but the card's own contract fails —
        # merge lands, verified is deferred to kanban-act.
        commit(self.wt, "feat.py", "x=1\n", "work")
        card = self.write_card(
            auto_done_when=["file_exists:no-such-file-deadbeef"])
        ms.sweep_card(card, {}, dry=False)
        self.assertTrue(self.remote_has("master", "feat.py"))
        c = self.read_card()
        self.assertNotEqual(c["action"].get("verified"), True)
        self.assertTrue((c["action"].get("sweep") or {})
                        .get("verify_deferred"))

    def test_auto_done_when_verified_true_idiom(self):
        # the documented dispatch idiom: a self 'verified_true:' entry
        # counts the a+b gate itself.
        commit(self.wt, "feat2.py", "x=1\n", "work")
        card = self.write_card(auto_done_when=["verified_true:"])
        ms.sweep_card(card, {}, dry=False)
        self.assertIs(self.read_card()["action"].get("verified"), True)

    def test_outcome_doc_only_counts_as_work(self):
        # research sessions can deliver only dispatch-outcome-<tid>.md
        commit(self.wt, f"dispatch-outcome-{TID}.md", "# done\n",
               "outcome")
        card = self.write_card()
        ms.sweep_card(card, {}, dry=False)
        c = self.read_card()
        self.assertIs(c["action"].get("verified"), True)
        self.assertTrue(
            self.remote_has("master", f"dispatch-outcome-{TID}.md"))

    def test_already_merged_work_verifies(self):
        # branch landed earlier through a merge's second parent: the
        # gate diffs it against that merge's first parent and sees the
        # delivered files.
        commit(self.wt, "landed.py", "x=1\n", "work")
        r = git(self.runner_repo, "push", "-q", "origin",
                f"dispatch/{TID}")
        assert r.returncode == 0, r.stderr
        other = self.tmp / "other"
        subprocess.run(["git", "clone", "-q", str(self.origin),
                        str(other)], capture_output=True)
        git(other, "config", "user.name", "t")
        git(other, "config", "user.email", "t@t")
        r = git(other, "fetch", "-q", "origin", f"dispatch/{TID}")
        assert r.returncode == 0, r.stderr
        r = git(other, "merge", "--no-ff", "--no-edit", "-m", "m",
                "FETCH_HEAD")
        assert r.returncode == 0, r.stderr
        r = git(other, "push", "-q", "origin", "master")
        assert r.returncode == 0, r.stderr
        card = self.write_card()
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        c = self.read_card()
        self.assertIs(c["action"].get("verified"), True)
        self.assertTrue(any("already in" in m.get("text", "")
                            for m in c.get("comms") or []), c["comms"])

    # ------------------- landed-work rescue
    # merge-sweep-zero-commit-false-negative (OPS-3359, the
    # devin-lane-rate-limit-governance burn): a card whose deliverable
    # ALREADY reached master — prior dispatch merge, out-of-band
    # squash/PR, verified close + reopen — gets re-dispatched; the new
    # session correctly produces zero commits and 'no delivered work'
    # must NOT fire. landed_evidence() proves the landing from git +
    # card comms before the zero-commit verdict.

    def _push_master(self, path: str, content: str, msg: str) -> str:
        """Commit on served/master, push, return the new tip sha."""
        commit(self.served, path, content, msg)
        r = git(self.served, "push", "-q", "origin", "master")
        assert r.returncode == 0, r.stderr
        return git(self.served, "rev-parse", "HEAD").stdout.strip()

    def test_landed_comms_sha_verifies_empty_redispatch(self):
        # the card's comms already report a merge whose sha is on
        # master — the re-dispatch's empty branch is 'work already
        # landed', verified + auto-closed, never a zero-commit fail.
        landed = self._push_master("landed1.py", "x=1\n", "prior work")
        tip = self._push_master("other.py", "y=2\n", "later work")
        card = self.write_card(comms=[
            {"at": "2026-12-20 10:00", "from": "chaba",
             "text": f"merge-sweep: merged {landed} (dispatch/"
                     "20200101-000000-prior-task from con01) -> "
                     "origin/master — marked verified (exit_code=0) "
                     "— auto-closed"}])
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        c = self.read_card()
        a = c["action"]
        self.assertIs(a.get("verified"), True)
        self.assertEqual(a.get("status"), "done")
        self.assertEqual(c.get("column"), "done")  # auto-closed
        sw = a.get("sweep") or {}
        self.assertFalse(sw.get("zero_commit"), sw)
        self.assertTrue(any("already landed" in m.get("text", "")
                            for m in c.get("comms") or []), c["comms"])
        self.assertFalse(any("verified gate failed" in m.get("text", "")
                             for m in c.get("comms") or []), c["comms"])

    def test_landed_prior_branch_merge_subject(self):
        # no sha in comms — but a prior attempt's dispatch/<tid> branch
        # is named by a merge commit on master: the tid->branch join
        # proves the landing.
        r = git(self.runner_repo, "checkout", "-qb",
                "dispatch/20200101-000000-prior", "origin/master")
        assert r.returncode == 0, r.stderr
        commit(self.runner_repo, "prior.py", "x=1\n", "prior work")
        r = git(self.runner_repo, "push", "-q", "origin",
                "dispatch/20200101-000000-prior")
        assert r.returncode == 0, r.stderr
        # merge it into master the way close_out does — local branch
        # ref -> "Merge branch 'dispatch/...'" subject on base
        r = git(self.served, "fetch", "-q", "origin")
        assert r.returncode == 0, r.stderr
        r = git(self.served, "branch", "dispatch/20200101-000000-prior",
                "origin/dispatch/20200101-000000-prior")
        assert r.returncode == 0, r.stderr
        r = git(self.served, "merge", "--no-ff", "--no-edit",
                "dispatch/20200101-000000-prior")
        assert r.returncode == 0, r.stderr
        r = git(self.served, "push", "-q", "origin", "master")
        assert r.returncode == 0, r.stderr
        card = self.write_card(comms=[
            {"at": "2026-12-19 10:00", "from": "chaba",
             "text": "started devin-task-20200101-000000-prior on "
                     "con01 (dispatch executor=devin)"}])
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        c = self.read_card()
        self.assertIs(c["action"].get("verified"), True)
        self.assertEqual(c.get("column"), "done")
        self.assertFalse((c["action"].get("sweep") or {})
                         .get("zero_commit"))

    def test_landed_comms_sha_patch_equivalent(self):
        # squash/rebase close-out: the comms-reported sha is NOT an
        # ancestor of master but its patch is (cherry-picked under a
        # different sha) — _sha_on_base's bounded cherry probe lands it.
        r = git(self.runner_repo, "checkout", "-qb", "side",
                "origin/master")
        assert r.returncode == 0, r.stderr
        commit(self.runner_repo, "squashed.py", "x=1\n", "squashed work")
        side_sha = git(self.runner_repo, "rev-parse",
                       "HEAD").stdout.strip()
        r = git(self.runner_repo, "push", "-q", "origin", "side")
        assert r.returncode == 0, r.stderr
        r = git(self.served, "fetch", "-q", "origin", "side")
        assert r.returncode == 0, r.stderr
        # land the same patch on master under a different sha — the
        # amend is REQUIRED, not cosmetic: a cherry-pick inside the
        # same second reproduces author+committer+timestamp and yields
        # the IDENTICAL sha, collapsing the patch-equivalence case
        # into plain ancestry (message doesn't feed patch-id)
        r = git(self.served, "cherry-pick", side_sha)
        assert r.returncode == 0, r.stderr
        r = git(self.served, "commit", "--amend", "-qm",
                "squashed landing")
        assert r.returncode == 0, r.stderr
        r = git(self.served, "push", "-q", "origin", "master")
        assert r.returncode == 0, r.stderr
        card = self.write_card(comms=[
            {"at": "2026-12-20 10:00", "from": "devin",
             "text": "KNB-0000 MERGED (squash) PR #999 -> "
                     f"{side_sha} (CI green)"}])
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        c = self.read_card()
        self.assertIs(c["action"].get("verified"), True)
        self.assertEqual(c.get("column"), "done")
        self.assertFalse((c["action"].get("sweep") or {})
                         .get("zero_commit"))

    def test_landed_comms_sha_not_on_base_still_fails(self):
        # negative: a comms 'merged <sha>' report whose sha resolves
        # but is NOT on master and NOT patch-equivalent — the lie
        # doesn't excuse the empty run.
        r = git(self.runner_repo, "checkout", "-qb", "ghost",
                "origin/master")
        assert r.returncode == 0, r.stderr
        commit(self.runner_repo, "ghost.py", "x=1\n", "never landed")
        ghost_sha = git(self.runner_repo, "rev-parse",
                        "HEAD").stdout.strip()
        r = git(self.runner_repo, "push", "-q", "origin", "ghost")
        assert r.returncode == 0, r.stderr
        r = git(self.served, "fetch", "-q", "origin", "ghost")
        assert r.returncode == 0, r.stderr
        card = self.write_card(comms=[
            {"at": "2026-12-20 10:00", "from": "chaba",
             "text": f"merge-sweep: merged {ghost_sha} (dispatch/"
                     "20200101-000000-ghost from con01) -> origin/"
                     "master — marked verified — auto-closed"}])
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        c = self.read_card()
        a = c["action"]
        self.assertIs(a.get("verified"), False)
        self.assertEqual(a.get("status"), "queued")
        self.assertTrue((a.get("sweep") or {}).get("zero_commit"), a)

    def test_prior_verified_close_holds_in_review(self):
        # heuristic (c): auto_close by a verified closer + recorded
        # reopen + empty re-dispatch -> HOLD for a human (review),
        # never a zero-commit fail/retry.
        card = self.write_card(
            auto_close={"by": "merge-sweep", "at": "2026-12-20 10:00",
                        "note": "verified — evidence checks green"},
            comms=[
                {"at": "2026-12-20 10:00", "from": "chaba",
                 "text": "merge-sweep: verified — auto-closed "
                         "(column -> done)"},
                {"at": "2026-12-21 09:00", "from": "tony",
                 "text": "moved done -> backlog: reopened for "
                         "follow-up"}])
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        c = self.read_card()
        a = c["action"]
        self.assertIsNot(a.get("verified"), True)
        self.assertNotEqual(a.get("status"), "queued")
        self.assertNotEqual(a.get("status"), "failed")
        sw = a.get("sweep") or {}
        self.assertFalse(sw.get("zero_commit"), sw)
        self.assertTrue(sw.get("verify_hold"), sw)
        self.assertEqual(c.get("column"), "review")
        self.assertTrue(any("presumed already on master" in
                            m.get("text", "")
                            for m in c.get("comms") or []), c["comms"])

    def test_landed_evidence_cherry_unit(self):
        # unit-level: session head's commits all patch-equivalent
        # upstream (git cherry all '-') — landed_evidence proves it
        # even though the branch was never merged under its own sha.
        r = git(self.runner_repo, "checkout", "-qb", "side2",
                "origin/master")
        assert r.returncode == 0, r.stderr
        commit(self.runner_repo, "patch.py", "x=1\n", "patch work")
        side_sha = git(self.runner_repo, "rev-parse",
                       "HEAD").stdout.strip()
        r = git(self.runner_repo, "push", "-q", "origin", "side2")
        assert r.returncode == 0, r.stderr
        r = git(self.served, "fetch", "-q", "origin", "side2")
        assert r.returncode == 0, r.stderr
        r = git(self.served, "cherry-pick", side_sha)
        assert r.returncode == 0, r.stderr
        # same-second cherry-picks reproduce the identical sha —
        # amend so the landed commit is a DIFFERENT sha carrying the
        # same patch (the whole point of the cherry probe)
        r = git(self.served, "commit", "--amend", "-qm",
                "landed patch")
        assert r.returncode == 0, r.stderr
        r = git(self.served, "push", "-q", "origin", "master")
        assert r.returncode == 0, r.stderr
        base_tip = git(self.served, "rev-parse",
                       "origin/master").stdout.strip()
        detail = ms.landed_evidence(
            {"comms": []}, self.served, side_sha, "origin/master",
            base_tip, {"ancestor": False, "unmerged": 1}, "tid-x")
        self.assertTrue(detail, "expected cherry all-upstream proof")
        self.assertIn("patch-equivalent", detail)

    def test_verified_card_drains_to_done(self):
        # kanban-review-auto-close: a verified review card closes
        # itself — no git work needed (verified implies merged).
        commit(self.wt, "x.py", "x=1\n", "work")
        card = self.write_card(
            action={"type": "dispatch", "status": "done",
                    "task_id": TID, "repo": "chaba", "verified": True})
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        self.assertFalse(self.remote_has("master", "x.py"))
        c = self.read_card()
        self.assertEqual(c["column"], "done")
        self.assertEqual(c["action"]["status"], "done")
        self.assertEqual((c.get("auto_close") or {}).get("by"),
                         "merge-sweep")
        self.assertTrue(any("auto-closed" in m.get("text", "")
                            for m in c.get("comms") or []), c["comms"])
        # drained — the next pass is a pure skip
        self.assertFalse(ms.sweep_card(self.read_card(), {}, dry=False))

    def _git_cards_repo(self):
        """Turn the fixture cards dir into a real git checkout so the
        locked_edit commit queue (_commit_card_file) has a repo to land
        in — the merge-sweep-writes-uncommitted-autostash-eats fix."""
        repo = self.tmp / "cards-repo"
        r = subprocess.run(["git", "init", "-q", "-b", "master",
                            str(repo)], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        commit(repo, "README.md", "cards\n", "init")
        ms._commit_ctx_cache.clear()
        return repo

    def test_locked_edit_write_lands_commit(self):
        # the autostash-eats-verified-stamps fix: a workflow write must
        # not sit dirty until kanban-commit's ~15min tick — locked_edit
        # commits the card file itself, inside the board flock.
        repo = self._git_cards_repo()
        card = self.write_card(
            action={"type": "dispatch", "status": "done",
                    "task_id": TID, "repo": "chaba", "verified": True})
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        c = self.read_card()
        self.assertEqual(c["column"], "done")
        rel = "docs/ssot/kanban/cards/test-card.yml"
        # the write is committed synchronously — no kanban-commit wait
        log = git(repo, "log", "--format=%s", "-5")
        self.assertTrue(
            any("merge-sweep: test-card" in ln
                for ln in log.stdout.splitlines()), log.stdout)
        st = git(repo, "status", "--porcelain", "--", rel)
        self.assertEqual(st.stdout.strip(), "")
        # and the committed blob carries the drain (column -> done)
        show = git(repo, "show", f"HEAD:{rel}")
        self.assertIn("column: done", show.stdout)

    def test_locked_edit_commit_disabled_by_env(self):
        # MERGE_SWEEP_COMMIT=0 restores the old dirty-until-sweep model
        repo = self._git_cards_repo()
        os.environ["MERGE_SWEEP_COMMIT"] = "0"
        try:
            card = self.write_card(
                action={"type": "dispatch", "status": "done",
                        "task_id": TID, "repo": "chaba",
                        "verified": True})
            self.assertTrue(ms.sweep_card(card, {}, dry=False))
            self.assertEqual(self.read_card()["column"], "done")
            st = git(repo, "status", "--porcelain", "--",
                     "docs/ssot/kanban/cards/test-card.yml")
            self.assertTrue(st.stdout.strip())   # left dirty, as before
        finally:
            os.environ.pop("MERGE_SWEEP_COMMIT", None)

    def test_verified_stale_running_drains(self):
        # the observed stuck state: merged+verified but status still
        # 'running' and column 'doing' — the already-merged path runs
        # the same close decision and flips both. Post-2026-10-26:
        # verified+running is a field regression, not a stale session —
        # NO stale_running flag/noise on a delivered card.
        card = self.write_card(
            column="doing",
            action={"type": "dispatch", "status": "running",
                    "task_id": TID, "repo": "chaba", "verified": True})
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        c = self.read_card()
        self.assertEqual(c["column"], "done")
        self.assertEqual(c["action"]["status"], "done")
        self.assertNotIn("stale_running",
                         c["action"].get("sweep") or {})

    def test_verified_session_gone_drains_not_flags(self):
        # the 2026-10-26 nest-node-hardware resurrection: auto-merged +
        # auto-closed at 07:16, then a union-merge/stale-write
        # regression flipped the file back to doing+running while the
        # runner's worktree was already GC'd. The sweep must re-close
        # the card — never stamp stale_running/session_gone on a
        # delivered one (merge-sweep-resurrects-closed-cards).
        self._kill_session()
        card = self.write_card(
            column="doing",
            auto_close={"by": "merge-sweep", "at": "2026-10-26 07:16",
                        "note": "verified — closing itself"},
            comms=[{"at": "2026-10-26 07:16", "from": "chaba",
                    "text": "merge-sweep: verified — auto-closed "
                            "(column -> done)"}],
            action={"type": "dispatch", "status": "running",
                    "task_id": TID, "repo": "chaba", "verified": True})
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        c = self.read_card()
        self.assertEqual(c["column"], "done")
        self.assertEqual(c["action"]["status"], "done")
        sweep = c["action"].get("sweep") or {}
        self.assertNotIn("stale_running", sweep)
        self.assertNotIn("session_gone", sweep)
        self.assertFalse(any("may be gone" in m.get("text", "")
                             for m in c.get("comms") or []), c["comms"])
        # healed — the next pass leaves it alone
        self.assertFalse(ms.sweep_card(self.read_card(), {}, dry=False))

    def test_terminal_column_never_touched(self):
        # a done card is out of scope even when action.status regressed
        # to running — the sweep must not stamp, comment, or rewrite
        # workflow fields on a card it did not open.
        self.write_card(
            column="done",
            action={"type": "dispatch", "status": "running",
                    "task_id": TID, "repo": "chaba"})
        before = (self.cards / "test-card.yml").read_text()
        card = self.read_card()
        self.assertFalse(ms.sweep_card(card, {}, dry=False))
        self.assertEqual((self.cards / "test-card.yml").read_text(),
                         before)

    def test_deliberate_reopen_not_redrained(self):
        # a verified card reopened on purpose — the lifecycle guard's
        # '[lifecycle] bounced done->doing' (or a human 'moved done
        # ->') — owns its workflow fields; the drain must not fight it.
        self._kill_session()
        card = self.write_card(
            column="doing",
            auto_close={"by": "merge-sweep", "at": "2026-10-26 07:16",
                        "note": "verified — closing itself"},
            comms=[
                {"at": "2026-10-26 07:16", "from": "chaba",
                 "text": "merge-sweep: verified — auto-closed "
                         "(column -> done)"},
                {"at": "2026-10-26 08:49", "from": "chaba",
                 "text": "[lifecycle] bounced done->doing — card "
                         "declares a `verify:` criterion but closed "
                         "with no evidence comms."}],
            action={"type": "dispatch", "status": "done",
                    "task_id": TID, "repo": "chaba", "verified": True})
        self.assertFalse(ms.sweep_card(card, {}, dry=False))
        c = self.read_card()
        self.assertEqual(c["column"], "doing")
        self.assertNotIn("session_gone", c["action"].get("sweep") or {})

    def test_verified_decide_card_holds_in_review(self):
        # review_kind:decide is Tony's call — verified but never
        # auto-closed; a doing card surfaces into review instead.
        card = self.write_card(
            column="doing", review_kind="decide",
            action={"type": "dispatch", "status": "running",
                    "task_id": TID, "repo": "chaba", "verified": True})
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        c = self.read_card()
        self.assertEqual(c["column"], "review")
        self.assertEqual(c["action"]["status"], "done")
        self.assertNotIn("auto_close", c)
        self.assertTrue((c["action"].get("sweep") or {})
                        .get("close_held"))
        # held and stable — the next pass changes nothing, posts nothing
        n_comms = len(self.read_card().get("comms") or [])
        self.assertFalse(ms.sweep_card(self.read_card(), {}, dry=False))
        self.assertEqual(
            len(self.read_card().get("comms") or []), n_comms)

    def test_verified_open_request_holds(self):
        # an open request blocks the close even when everything else
        # is green — same contract kanban-act enforces.
        card = self.write_card(
            requests=[{"id": "q1", "ask": "ok?", "status": "open"}],
            action={"type": "dispatch", "status": "done",
                    "task_id": TID, "repo": "chaba", "verified": True})
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        c = self.read_card()
        self.assertEqual(c["column"], "review")
        self.assertNotIn("auto_close", c)
        self.assertTrue(any("held in review" in m.get("text", "")
                            for m in c.get("comms") or []), c["comms"])
        # the hold explanation posts once, not every pass
        self.assertFalse(ms.sweep_card(self.read_card(), {}, dry=False))

    # ------------------------------------------- approved-apply hold
    # merge-sweep-auto-close-pending-approved-apply (KNB-2689): an
    # answered apply-type request with no post-answer execution
    # evidence holds the verified close; evidence, the staleness
    # window, executed stamps, and negated answers all release it.
    @staticmethod
    def _ts(days_ago: float = 0.0) -> str:
        return time.strftime(
            "%Y-%m-%d %H:%M",
            time.localtime(time.time() - days_ago * 86400))

    def _apply_req(self, answer="Apply idc02+mn01, stop stale scan",
                   rid="apply-x", days_ago=1.0):
        return {"id": rid,
                "ask": "Approve applying the verified fix on the hosts?",
                "status": "answered", "answer": answer,
                "options": ["Apply idc02+mn01, stop stale scan",
                            "Hold — do not apply"],
                "at": self._ts(days_ago + 1), "from": "devin"}

    def _apply_comms(self, rid="apply-x",
                     answer="Apply idc02+mn01, stop stale scan",
                     days_ago=1.0):
        return [{"at": self._ts(days_ago), "from": "tony",
                 "text": f"answered {rid}: {answer}"}]

    def _verified_kwargs(self, **kw):
        kw.setdefault("action", {"type": "dispatch", "status": "done",
                                 "task_id": TID, "repo": "chaba",
                                 "verified": True})
        return kw

    def test_verified_answered_apply_request_holds(self):
        # the 2026-12-13 idc02-aide burn: Tony's apply approval landed
        # 5min before merge-sweep auto-closed — the gated ansible apply
        # never ran. Answered != executed; the close must wait for
        # apply evidence or triage.
        card = self.write_card(**self._verified_kwargs(
            requests=[self._apply_req()],
            comms=self._apply_comms()))
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        c = self.read_card()
        self.assertEqual(c["column"], "review")
        self.assertNotIn("auto_close", c)
        self.assertTrue(any("held in review" in m.get("text", "")
                            and "answered apply" in m.get("text", "")
                            for m in c.get("comms") or []), c["comms"])
        # held under its own sweep key — an earlier open-request hold
        # must not swallow the apply-hold explanation
        self.assertTrue((c["action"].get("sweep") or {})
                        .get("apply_hold"))
        # idempotent — the next pass changes nothing, posts nothing
        n_comms = len(self.read_card().get("comms") or [])
        self.assertFalse(ms.sweep_card(self.read_card(), {}, dry=False))
        self.assertEqual(
            len(self.read_card().get("comms") or []), n_comms)

    def test_verified_apply_answer_with_evidence_closes(self):
        # post-answer apply evidence (the ansible-run comms line the
        # real apply left) releases the hold — the work DID execute.
        comms = self._apply_comms() + [
            {"at": self._ts(0.5), "from": "chaba",
             "text": "ansible-run playbook playbooks/audit-aide-converge.yml"
                     " limit=idc02 apply=True check=False rc=0 dur=57s"}]
        card = self.write_card(**self._verified_kwargs(
            requests=[self._apply_req()], comms=comms))
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        c = self.read_card()
        self.assertEqual(c["column"], "done")
        self.assertEqual((c.get("auto_close") or {}).get("by"),
                         "merge-sweep")

    def test_verified_non_apply_answer_closes(self):
        # a design-answer request ('which cache?') carries no apply
        # intent — answered requests don't block the close.
        req = {"id": "cache-pick", "ask": "Which cache backend?",
               "status": "answered", "answer": "option b — use redis",
               "options": ["option a — memcached", "option b — use redis"],
               "at": self._ts(2), "from": "devin"}
        comms = [{"at": self._ts(1), "from": "tony",
                  "text": "answered cache-pick: option b — use redis"}]
        card = self.write_card(**self._verified_kwargs(
            requests=[req], comms=comms))
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        self.assertEqual(self.read_card()["column"], "done")

    def test_verified_negated_apply_answer_closes(self):
        # 'Hold — do not apply' is a declined apply, not an approved
        # one — the veto keeps it from holding the card hostage.
        comms = self._apply_comms(answer="Hold — do not apply")
        card = self.write_card(**self._verified_kwargs(
            requests=[self._apply_req(answer="Hold — do not apply")],
            comms=comms))
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        self.assertEqual(self.read_card()["column"], "done")

    def test_verified_executed_apply_request_closes(self):
        # answer-sweep stamped `executed` — the answer already became
        # board work; nothing left to guard.
        req = self._apply_req()
        req["executed"] = "2026-12-13 consume"
        card = self.write_card(**self._verified_kwargs(
            requests=[req], comms=self._apply_comms()))
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        self.assertEqual(self.read_card()["column"], "done")

    def test_verified_stale_apply_answer_warns_on_close(self):
        # past the hold window the close proceeds — but never silently:
        # the auto-close comms + auto_close note carry the warning so
        # the unexecuted apply stays visible for triage.
        card = self.write_card(**self._verified_kwargs(
            requests=[self._apply_req(days_ago=30)],
            comms=self._apply_comms(days_ago=30)))
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        c = self.read_card()
        self.assertEqual(c["column"], "done")
        self.assertTrue(any("WARNING" in m.get("text", "")
                            and "answered apply" in m.get("text", "")
                            for m in c.get("comms") or []), c["comms"])
        self.assertIn("WARNING",
                      (c.get("auto_close") or {}).get("note") or "")

    def test_verified_ask_apply_assent_holds(self):
        # card-level ask: a bare 'yes' to an apply-approval question is
        # an approved apply — ask.answered_at dates the answer.
        ask = {"question": "Approve applying the aide rescope?",
               "status": "answered", "answer": "yes",
               "answered_at": self._ts(1)}
        card = self.write_card(**self._verified_kwargs(ask=ask))
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        c = self.read_card()
        self.assertEqual(c["column"], "review")
        self.assertNotIn("auto_close", c)

    def test_verified_triage_card_holds(self):
        # triage = sweep-generated cleanup — also a human skim, not
        # auto-closed (only verify/absent closes).
        card = self.write_card(
            review_kind="triage",
            action={"type": "dispatch", "status": "done",
                    "task_id": TID, "repo": "chaba", "verified": True})
        ms.sweep_card(card, {}, dry=False)
        c = self.read_card()
        self.assertEqual(c["column"], "review")
        self.assertNotIn("auto_close", c)

    def test_verified_unmerged_commits_flag_not_regated(self):
        # anomalous: a verified stamp but new commits sit on the
        # session branch — flag for a human, never requeue or
        # silently merge work the stamp never covered.
        commit(self.wt, "late.py", "x=1\n", "post-verify commits")
        card = self.write_card(
            column="doing",
            action={"type": "dispatch", "status": "running",
                    "task_id": TID, "repo": "chaba", "verified": True})
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        c = self.read_card()
        self.assertIs(c["action"].get("verified"), True)  # stands
        self.assertNotEqual(c["action"].get("status"), "queued")
        self.assertTrue((c["action"].get("sweep") or {})
                        .get("verified_unmerged"))
        self.assertFalse(self.remote_has("master", "late.py"))

    def test_fresh_verify_auto_closes_on_merge(self):
        # the stamp path closes too — a clean merge + green gate ends
        # with the card in done, not review.
        commit(self.wt, "auto.py", "x=1\n", "work")
        card = self.write_card(review_kind="verify")
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        c = self.read_card()
        self.assertIs(c["action"].get("verified"), True)
        self.assertEqual(c["column"], "done")
        self.assertTrue((c.get("auto_close") or {}).get("note"))

    # --------------------------------------------------- patch relay
    # runner-push-cred-gap (the 2026-10-14 ADA-0673 / idc03 daa0e0a
    # incident): a runner without push creds strands its branch; its
    # close-out relays the head as a git bundle through board-api into
    # $DISPATCH_DIR/patch-inbox — the sweep consumes it like the
    # runner's own remote. And the stamp itself is gated on the head
    # being PROVABLY on origin — a runner-local head never verifies.

    def _relay_bundle(self, cid: str = "test-card") -> str:
        """Export the wt's head the way dr.relay_session does and drop
        it in the patch-inbox with the sidecar board-api writes."""
        head = git(self.wt, "rev-parse", "HEAD").stdout.strip()
        inbox = self.tmp / "dispatch" / "patch-inbox"
        inbox.mkdir(parents=True, exist_ok=True)
        b = dr.export_bundle(self.wt, "origin/master", head, ref="HEAD",
                             out_dir=inbox)
        self.assertIn("path", b, b)
        name = f"{cid}-{head[:10]}.bundle"
        b["path"].rename(inbox / name)
        (inbox / (name + ".json")).write_text(json.dumps(
            {"repo": "chaba", "branch": f"dispatch/{TID}",
             "base": "master", "head": head, "task_id": TID,
             "exit_code": "0", "host": "no-push-runner"}))
        return head

    def _kill_session(self) -> None:
        """Make the runner's session unfindable: no meta, no worktree,
        no branch in any whitelisted repo."""
        shutil.rmtree(self.task_dir)
        shutil.rmtree(self.wt)
        git(self.runner_repo, "worktree", "prune")
        git(self.runner_repo, "branch", "-D", f"dispatch/{TID}")

    def test_relay_bundle_lands_and_verifies(self):
        # runner gone, push impossible — the relayed bundle carries the
        # work to origin anyway, and the stamp is honest about the path
        commit(self.wt, "relay.py", "x=1\n", "work")
        head = self._relay_bundle()
        self._kill_session()
        card = self.write_card()
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        self.assertTrue(self.remote_has("master", "relay.py"))
        c = self.read_card()
        self.assertIs(c["action"].get("verified"), True)
        # the salvaged session branch lands on origin too — 'the branch
        # is on origin' holds literally, not just 'in base history'
        r = git(self.served, "ls-remote", "--heads", "origin",
                f"dispatch/{TID}")
        self.assertIn(f"{head}", r.stdout)
        self.assertTrue(any("patch-relay" in m.get("text", "")
                            for m in c.get("comms") or []), c["comms"])

    def test_session_gone_without_relay_still_flags(self):
        # unchanged behavior: no session AND no bundle -> the honest
        # 'may be gone' flag, never a verified stamp (the flag fires;
        # sweep_card's return stays False like before)
        commit(self.wt, "gone.py", "x=1\n", "work")
        self._kill_session()
        card = self.write_card()
        ms.sweep_card(card, {}, dry=False)
        c = self.read_card()
        self.assertNotEqual(c["action"].get("verified"), True)
        self.assertFalse(self.remote_has("master", "gone.py"))
        self.assertTrue((c["action"].get("sweep") or {})
                        .get("session_gone"))

    # ------------------------------------------- repo resolution
    # merge-sweep-repo-field-unknown-no-land (the AUD-1799 strand):
    # dispatch defaults action.repo to chaba but never wrote it back,
    # so a card with no action.repo AND no meta.repo resolved to '' —
    # 'no served checkout for repo ?' — and the pushed branch sat
    # unmerged until a human landed it by hand.

    def test_repo_less_card_lands_via_probe_repo_name(self):
        # meta.repo AND action.repo both absent — the probe maps
        # repo_root back through repos.conf, the branch still lands,
        # and action.repo is repaired on the card.
        commit(self.wt, "feature.py", "print('hi')\n", "work")
        meta = json.loads((self.task_dir / "meta.json").read_text())
        meta.pop("repo", None)
        (self.task_dir / "meta.json").write_text(json.dumps(meta))
        (self.tmp / "dispatch" / "repos.conf").write_text(
            f"chaba {self.runner_repo} master\n")
        card = self.write_card(
            action={"type": "dispatch", "status": "done",
                    "task_id": TID})
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        self.assertTrue(self.remote_has("master", "feature.py"))
        c = self.read_card()
        self.assertEqual(c["action"].get("repo"), "chaba")
        self.assertIs(c["action"].get("verified"), True)
        self.assertTrue(any("action.repo" in m.get("text", "")
                            for m in c.get("comms") or []), c["comms"])

    def test_unreachable_runner_lands_via_origin_branch(self):
        # the AUD-1799 shape: the session probe returns nothing and the
        # card names no repo — the session branch on origin identifies
        # the repo, lands through the normal verify gate, and repairs
        # action.repo.
        commit(self.wt, "feature.py", "print('hi')\n", "work")
        r = git(self.runner_repo, "push", "-q", "origin",
                f"dispatch/{TID}")
        assert r.returncode == 0, r.stderr
        self._kill_session()
        card = self.write_card(
            action={"type": "dispatch", "status": "done",
                    "task_id": TID})
        # repos() -> {} keeps _merge_candidates to SERVED only — the
        # builtin entries would ls-remote real checkouts (network)
        with mock.patch.object(ms, "session_probe", return_value={}), \
                mock.patch.object(ms.dr, "repos", return_value={}):
            self.assertTrue(ms.sweep_card(card, {}, dry=False))
        self.assertTrue(self.remote_has("master", "feature.py"))
        c = self.read_card()
        self.assertEqual(c["action"].get("repo"), "chaba")
        self.assertIs(c["action"].get("verified"), True)

    def test_gone_session_lands_via_origin_branch_synth(self):
        # OPS-2291/dispatch-merge-reconcile: the runner pushed
        # dispatch/<tid>, auto-merge lost the non-FF race, then the
        # worktree+meta were GC'd — the old sweep reported 'no
        # session/worktree found ... may be gone' while the branch sat
        # pushed-but-unmerged on origin. resolve_repo now synthesizes
        # the probe from the origin ref and the normal merge lane
        # lands it.
        commit(self.wt, "feature.py", "x=1\n", "work")
        r = git(self.runner_repo, "push", "-q", "origin",
                f"dispatch/{TID}")
        assert r.returncode == 0, r.stderr
        gone = {"meta": {}, "task_dir": False,
                "branch": f"dispatch/{TID}", "runner": "",
                "worktree": "", "wt_exists": False, "repo_name": "",
                "repo_root": "", "exit_code": None, "unit": {},
                "journal_result": ""}
        card = self.write_card()
        # repos() -> {} keeps _merge_candidates to SERVED only — the
        # builtin entries would ls-remote real checkouts (network)
        with mock.patch.object(ms, "session_probe", return_value=gone), \
                mock.patch.object(ms.dr, "repos", return_value={}):
            self.assertTrue(ms.sweep_card(card, {}, dry=False))
        self.assertTrue(self.remote_has("master", "feature.py"))
        c = self.read_card()
        self.assertIs(c["action"].get("verified"), True)

    def test_stranded_branch_scan_lands_comms_mapped_card(self):
        # the reconcile pass: session identity is gone entirely (no
        # task_id on the card) but comms still name the pushed branch
        # — sweep_stranded_branches finds the unmerged origin ref and
        # lands it through the same _merge_head lane.
        commit(self.wt, "feature.py", "x=1\n", "work")
        r = git(self.runner_repo, "push", "-q", "origin",
                f"dispatch/{TID}")
        assert r.returncode == 0, r.stderr
        card = self.write_card(
            cid="stranded-scan",
            action={"type": "dispatch", "status": "done",
                    "repo": "chaba"},
            comms=[{"at": "2026-12-13 10:00", "from": "devin",
                    "text": f"pushed dispatch/{TID} to origin — "
                            "work complete"}])
        with mock.patch.object(ms.dr, "repos", return_value={}):
            self.assertTrue(
                ms.sweep_stranded_branches([card], {}, dry=False))
        self.assertTrue(self.remote_has("master", "feature.py"))
        c = self.read_card("stranded-scan")
        self.assertIs(c["action"].get("verified"), True)

    def test_stranded_branch_scan_ignores_unmapped_branch(self):
        # an origin dispatch/* ref that maps to no in-scope card is
        # left alone — the scan never guesses a landing card.
        commit(self.wt, "feature.py", "x=1\n", "work")
        r = git(self.runner_repo, "push", "-q", "origin",
                f"dispatch/{TID}")
        assert r.returncode == 0, r.stderr
        card = self.write_card(
            cid="other-card",
            action={"type": "dispatch", "status": "done",
                    "repo": "chaba"},
            comms=[{"at": "2026-12-13 10:00", "from": "devin",
                    "text": "finished — nothing to merge"}])
        with mock.patch.object(ms.dr, "repos", return_value={}):
            self.assertFalse(
                ms.sweep_stranded_branches([card], {}, dry=False))
        self.assertFalse(self.remote_has("master", "feature.py"))

    # ------------------------------------------- verified-strand lane
    # ada-voice-stranded-dispatch-branch-5055f33 (the 2026-12-19
    # ada-ocb-eval strand): a dispatch nested an ada-voice worktree
    # inside a chaba dispatch — the chaba-side merge verified+closed
    # the card while the ada-voice dispatch/* head sat unmerged, and
    # the live lane only maps doing/review cards. done+verified cards
    # now ride the same ref scan through the merge-only
    # _merge_verified_strand lane.

    def _done_verified_card(self, cid="verified-strand",
                            column="done", **action_extra):
        action = {"type": "dispatch", "status": "done",
                  "task_id": TID, "repo": "chaba", "verified": True}
        action.update(action_extra)
        return self.write_card(cid=cid, column=column, action=action)

    def test_verified_strand_branch_lands_without_touching_card(self):
        # the headline case: done+verified card, unmerged origin
        # dispatch/* head -> merge_strict lands it and the closed
        # card's workflow fields stay exactly as they were.
        commit(self.wt, "feature.py", "x=1\n", "work")
        r = git(self.runner_repo, "push", "-q", "origin",
                f"dispatch/{TID}")
        assert r.returncode == 0, r.stderr
        card = self._done_verified_card()
        with mock.patch.object(ms.dr, "repos", return_value={}):
            self.assertTrue(
                ms.sweep_stranded_branches([card], {}, dry=False))
        self.assertTrue(self.remote_has("master", "feature.py"))
        c = self.read_card("verified-strand")
        self.assertEqual(c["column"], "done")
        self.assertEqual(c["action"].get("status"), "done")
        self.assertIs(c["action"].get("verified"), True)
        self.assertFalse(c.get("requests"))
        self.assertTrue(any("landed stranded verified-work" in
                            m.get("text", "")
                            for m in c.get("comms") or []), c["comms"])

    def test_verified_strand_ignores_unverified_done_card(self):
        # done but NOT verified — unverified work is never
        # auto-merged, same rule the live lane applies to failed
        # attempts.
        commit(self.wt, "feature.py", "x=1\n", "work")
        r = git(self.runner_repo, "push", "-q", "origin",
                f"dispatch/{TID}")
        assert r.returncode == 0, r.stderr
        card = self._done_verified_card(verified=False)
        with mock.patch.object(ms.dr, "repos", return_value={}):
            self.assertFalse(
                ms.sweep_stranded_branches([card], {}, dry=False))
        self.assertFalse(self.remote_has("master", "feature.py"))

    def test_verified_strand_ignores_parked_card(self):
        # parked is terminal but human-owned — a parked card's branch
        # is not the sweep's to land.
        commit(self.wt, "feature.py", "x=1\n", "work")
        r = git(self.runner_repo, "push", "-q", "origin",
                f"dispatch/{TID}")
        assert r.returncode == 0, r.stderr
        card = self._done_verified_card(column="parked")
        with mock.patch.object(ms.dr, "repos", return_value={}):
            self.assertFalse(
                ms.sweep_stranded_branches([card], {}, dry=False))
        self.assertFalse(self.remote_has("master", "feature.py"))

    def test_verified_strand_conflict_notes_once_no_request(self):
        # a conflicting verified strand can't take the live lane's
        # merge-conflict request (the card is closed) — it posts one
        # deduped comms note per conflict signature instead.
        commit(self.wt, "file.txt", "branch-version\n", "branch work")
        r = git(self.runner_repo, "push", "-q", "origin",
                f"dispatch/{TID}")
        assert r.returncode == 0, r.stderr
        commit(self.served, "file.txt", "master-version\n",
               "master moved")
        r = git(self.served, "push", "-q", "origin", "master")
        assert r.returncode == 0, r.stderr
        card = self._done_verified_card()
        with mock.patch.object(ms.dr, "repos", return_value={}):
            self.assertTrue(
                ms.sweep_stranded_branches([card], {}, dry=False))
            # second pass: same conflict signature -> deduped, and
            # still no merge, no request on the closed card
            card = self.read_card("verified-strand")
            self.assertFalse(
                ms.sweep_stranded_branches([card], {}, dry=False))
        c = self.read_card("verified-strand")
        self.assertEqual(c["column"], "done")
        self.assertFalse(c.get("requests"))
        notes = [m.get("text", "") for m in c.get("comms") or []
                 if "strand-conflict" in m.get("text", "")]
        self.assertEqual(len(notes), 1, c["comms"])
        r = subprocess.run(
            ["git", "--git-dir", str(self.origin), "show",
             "master:file.txt"], capture_output=True, text=True)
        self.assertEqual(r.stdout, "master-version\n")

    # ------------------------------------------- cross-repo patch relay
    # the 2026-12-26 ada-voice strand: a chaba dispatch nested an
    # ada-voice worktree, the fix was relayed via board-api
    # /patch-relay as a bundle (push guard-blocked), but
    # inbox_relay only consumes bundles into the card's resolved repo
    # — a bundle whose sidecar repo differs from action.repo was a
    # dead letter. sweep_stranded_branches now scans patch-inbox per
    # merge candidate and lands the head in the sidecar's repo.

    def _foreign_repo(self, name="ada-voice"):
        """A second origin+served+runner triple standing in for a
        non-chaba dispatch repo. Returns (origin, served, runner, wt)
        with wt on branch dispatch/<name>-tid."""
        origin = self.tmp / f"{name}-origin.git"
        origin.mkdir()
        r = subprocess.run(["git", "init", "-q", "--bare", "-b",
                            "master", str(origin)],
                           capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        seed = self.tmp / f"{name}-seed"
        subprocess.run(["git", "clone", "-q", str(origin), str(seed)],
                       capture_output=True)
        commit(seed, "file.txt", "base\n", "base")
        r = git(seed, "push", "-q", "-u", "origin", "master")
        assert r.returncode == 0, r.stderr
        served = self.tmp / f"{name}-served"
        subprocess.run(["git", "clone", "-q", str(origin), str(served)],
                       capture_output=True)
        git(served, "config", "user.name", "t")
        git(served, "config", "user.email", "t@t")
        runner = self.tmp / f"{name}-runner"
        subprocess.run(["git", "clone", "-q", str(origin), str(runner)],
                       capture_output=True)
        branch = f"dispatch/{name}-tid"
        wt = self.tmp / f"dispatch-wt-{name}"
        r = git(runner, "worktree", "add", "-q", str(wt), "-b",
                branch, "origin/master")
        assert r.returncode == 0, r.stderr
        return origin, served, runner, wt, branch

    def _relay_bundle_for(self, cid, wt, branch, repo_name,
                          base="master"):
        head = git(wt, "rev-parse", "HEAD").stdout.strip()
        inbox = self.tmp / "dispatch" / "patch-inbox"
        inbox.mkdir(parents=True, exist_ok=True)
        b = dr.export_bundle(wt, "origin/master", head, ref="HEAD",
                             out_dir=inbox)
        self.assertIn("path", b, b)
        name = f"{cid}-{head[:10]}.bundle"
        b["path"].rename(inbox / name)
        (inbox / (name + ".json")).write_text(json.dumps(
            {"repo": repo_name, "branch": branch, "base": base,
             "head": head, "task_id": f"{repo_name}-tid",
             "exit_code": "0", "host": "no-push-runner"}))
        return head

    def test_relay_bundle_lands_in_sidecar_repo(self):
        # headline: verified review-column card (the ada-voice card's
        # exact shape — action.repo=chaba, bundle repo=ada-voice)
        # gets its relayed head merged into the FOREIGN served
        # checkout's origin, merge-only, card untouched.
        origin2, served2, _runner2, wt2, branch = \
            self._foreign_repo()
        commit(wt2, "drivefix.py", "x=1\n", "ada-voice work")
        self._relay_bundle_for("foreign-card", wt2, branch, "ada-voice")
        ms.SERVED = {"chaba": str(self.served),
                     "ada-voice": str(served2)}
        card = self.write_card(
            cid="foreign-card", column="review",
            action={"type": "dispatch", "status": "done",
                    "task_id": "ada-voice-tid", "repo": "chaba",
                    "verified": True})
        with mock.patch.object(ms.dr, "repos", return_value={}):
            self.assertTrue(ms.sweep_stranded_branches(
                [card], {}, dry=False,
                by_id={"foreign-card": card}))
        r = subprocess.run(
            ["git", "--git-dir", str(origin2), "show",
             "master:drivefix.py"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        c = self.read_card("foreign-card")
        self.assertEqual(c["column"], "review")
        self.assertIs(c["action"].get("verified"), True)
        self.assertTrue(any("landed stranded verified-work" in
                            m.get("text", "")
                            for m in c.get("comms") or []), c["comms"])

    def test_relay_bundle_wrong_repo_not_consumed(self):
        # a bundle keyed to ada-voice must not be fetched into the
        # chaba checkout — and with no ada-voice merge candidate the
        # sweep is a no-op for it.
        _o, _s, _r, wt2, branch = self._foreign_repo()
        commit(wt2, "drivefix.py", "x=1\n", "ada-voice work")
        self._relay_bundle_for("foreign-card", wt2, branch, "ada-voice")
        card = self.write_card(
            cid="foreign-card", column="done",
            action={"type": "dispatch", "status": "done",
                    "task_id": "ada-voice-tid", "repo": "chaba",
                    "verified": True})
        with mock.patch.object(ms.dr, "repos", return_value={}):
            self.assertFalse(ms.sweep_stranded_branches(
                [card], {}, dry=False,
                by_id={"foreign-card": card}))
        # nothing leaked into the chaba origin either
        self.assertFalse(self.remote_has("master", "drivefix.py"))

    def test_inbox_relay_skips_foreign_repo_bundle(self):
        # sweep_card's own relay fallback must refuse a bundle whose
        # sidecar repo isn't the resolved checkout's repo — fetching
        # it would import a foreign history into chaba.
        _o, served2, _r, wt2, branch = self._foreign_repo()
        commit(wt2, "drivefix.py", "x=1\n", "ada-voice work")
        self._relay_bundle_for("test-card", wt2, branch, "ada-voice")
        ms.SERVED = {"chaba": str(self.served),
                     "ada-voice": str(served2)}
        # a chaba-resolved repo + a foreign-repo bundle -> no probe
        self.assertEqual(ms.inbox_relay(self.served,
                                        {"id": "test-card"}), {})
        # sanity: the same bundle IS visible to the ada-voice checkout
        probe = ms.inbox_relay(served2, {"id": "test-card"})
        self.assertTrue(probe.get("head"), probe)

    def test_branch_repo_ambiguity_holds_for_human(self):
        # two known repos' origins carry the same branch ref — the
        # sweep must NOT guess which repo to land into.
        commit(self.wt, "feature.py", "x=1\n", "work")
        r = git(self.runner_repo, "push", "-q", "origin",
                f"dispatch/{TID}")
        assert r.returncode == 0, r.stderr
        other = self.tmp / "other-repo"
        subprocess.run(["git", "clone", "-q", str(self.origin),
                        str(other)], capture_output=True)
        card = self.write_card(
            action={"type": "dispatch", "status": "done",
                    "task_id": TID})
        fake_repos = {"other": {"path": other,
                                "default_branch": "master"}}
        with mock.patch.object(ms, "session_probe", return_value={}), \
                mock.patch.object(ms.dr, "repos",
                                  return_value=fake_repos):
            ms.sweep_card(card, {}, dry=False)
        c = self.read_card()
        self.assertFalse(self.remote_has("master", "feature.py"))
        self.assertNotIn("repo", c["action"])
        self.assertTrue((c["action"].get("sweep") or {}).get("no_repo"))

    def test_head_absent_from_origin_is_not_verified(self):
        # the card's headline regression: a merge reported 'landed' but
        # the head is provably NOT on origin (push creds dead) — the
        # verified stamp must be withheld, flag_once'd, never faked.
        commit(self.wt, "x.py", "x=1\n", "work")
        head = git(self.wt, "rev-parse", "HEAD").stdout.strip()
        # the served repo's creds die between fetch and push — merge
        # claims landed but nothing reached origin
        git(self.served, "remote", "set-url", "origin",
            str(self.tmp / "gone.git"))
        fake = {"merged": True,
                "sha": "0" * 40}
        card = self.write_card()
        with mock.patch.object(ms, "merge_strict", return_value=fake):
            self.assertTrue(ms.sweep_card(card, {}, dry=False))
        c = self.read_card()
        self.assertNotEqual(c["action"].get("verified"), True, c)
        self.assertTrue((c["action"].get("sweep") or {})
                        .get("verify_no_origin"), c)
        self.assertTrue(any("not provable on origin" in
                            m.get("text", "")
                            for m in c.get("comms") or []), c["comms"])
        self.assertFalse(self.remote_has("master", "x.py"))

    def test_merge_failure_with_landed_head_reports_already_merged(self):
        # OPS-2438 (card merge-sweep-check-ancestry-before-declar):
        # merge_strict reports failure but the head is already an
        # ancestor of origin/master — landed via another path mid-
        # merge. The sweep must stamp verified with an honest
        # 'already in base' comm, never a false 'landing failed'.
        commit(self.wt, "feature.py", "x=1\n", "work")

        def fake_strict(repo, sha, base_ref, base):
            # the race: the head reaches origin while this merge is
            # 'in flight', then the merge itself reports failure
            r = git(self.served, "fetch", "-q", str(self.wt), "HEAD")
            assert r.returncode == 0, r.stderr
            r = git(self.served, "merge", "--no-ff", "--no-edit",
                    "-m", "sweep-side merge", "FETCH_HEAD")
            assert r.returncode == 0, r.stderr
            r = git(self.served, "push", "-q", "origin", "master")
            assert r.returncode == 0, r.stderr
            return {"merged": False, "error": "push: rejected (non-ff)"}

        card = self.write_card()
        with mock.patch.object(ms, "merge_strict",
                               side_effect=fake_strict):
            self.assertTrue(ms.sweep_card(card, {}, dry=False))
        self.assertTrue(self.remote_has("master", "feature.py"))
        c = self.read_card()
        self.assertIs(c["action"].get("verified"), True, c)
        texts = [m.get("text", "") for m in c.get("comms") or []]
        self.assertTrue(any("already in" in t and "ancestor" in t
                            for t in texts), texts)
        self.assertFalse(any("landing devin-task" in t and "failed" in t
                             for t in texts), texts)

    def test_merge_failure_with_unmerged_head_reports_stranded(self):
        # the reverse trap: merge fails AND the head still carries
        # commits outside origin/master — the real stranded case; the
        # comm must name the unmerged count, not cry 'already merged'.
        commit(self.wt, "feature.py", "x=1\n", "work")
        card = self.write_card()
        with mock.patch.object(
                ms, "merge_strict",
                return_value={"merged": False,
                              "error": "merge: bad ref - not something "
                                       "we can merge"}):
            ms.sweep_card(card, {}, dry=False)
        self.assertFalse(self.remote_has("master", "feature.py"))
        c = self.read_card()
        self.assertNotEqual(c["action"].get("verified"), True, c)
        texts = [m.get("text", "") for m in c.get("comms") or []]
        hit = [t for t in texts if "landing devin-task" in t
               and "failed" in t]
        self.assertTrue(hit, texts)
        self.assertIn("stranded", hit[0])
        self.assertIn("1 commit(s) not in origin/master", hit[0])

    def test_merge_refusal_is_error_not_conflict(self):
        # a merge that refuses outright (unresolvable rev, no
        # conflicted paths) must return error, NOT conflicts — the
        # 'conflicts' slot files a merge-conflict request, which a
        # refusal does not deserve (OPS-2438 class)
        res = ms.merge_strict(self.served, "0" * 40,
                              "origin/master", "master")
        self.assertFalse(res.get("merged"))
        self.assertIn("error", res)
        self.assertNotIn("conflicts", res)

    # ---------------- tmp worktree hygiene (leak card 2a503f) -------
    def _mwt_dirs(self):
        return set(Path(tempfile.gettempdir()).glob("merge-sweep-*"))

    def test_merge_strict_failure_leaves_no_tmp_dir(self):
        # card merge-sweep-leaks-tmp-workdirs-85-stale-2a503f: every
        # exit path must remove the mkdtemp dir — the old finally only
        # ran 'git worktree remove', which leaks when it refuses or
        # the dir never registered.
        before = self._mwt_dirs()
        res = ms.merge_strict(self.served, "0" * 40,
                              "origin/master", "master")
        self.assertFalse(res.get("merged"))
        self.assertEqual(self._mwt_dirs(), before)

    def test_merge_strict_bad_base_ref_leaves_no_tmp_dir(self):
        # worktree add fails before the dir ever registers as a
        # worktree — 'worktree remove' can't touch it; the rmtree
        # fallback must.
        before = self._mwt_dirs()
        res = ms.merge_strict(self.served, "0" * 40,
                              "origin/no-such-ref", "master")
        self.assertFalse(res.get("merged"))
        self.assertIn("error", res)
        self.assertEqual(self._mwt_dirs(), before)

    def test_cleanup_mwts_removes_tracked_dirs(self):
        # the atexit/SIGTERM backstop: tracked dirs die with the
        # process even when a finally never ran
        d = Path(tempfile.mkdtemp(prefix="merge-sweep-"))
        (d / "f").write_text("x")
        ms._ACTIVE_MWTS.add(d)
        try:
            ms._cleanup_mwts()
            self.assertFalse(d.exists())
            self.assertNotIn(d, ms._ACTIVE_MWTS)
        finally:
            ms._ACTIVE_MWTS.discard(d)
            if d.exists():
                shutil.rmtree(d, ignore_errors=True)

    def test_conflict_posts_request_not_wrong_merge(self):
        commit(self.wt, "file.txt", "session\n", "session change")
        # upstream moves the same path after the branch was cut
        other = self.tmp / "other"
        subprocess.run(["git", "clone", "-q", str(self.origin),
                        str(other)], capture_output=True)
        commit(other, "file.txt", "upstream\n", "upstream change")
        r = git(other, "push", "-q", "origin", "master")
        assert r.returncode == 0, r.stderr

        card = self.write_card()
        changed = ms.sweep_card(card, {}, dry=False)
        self.assertTrue(changed)
        c = self.read_card()
        # master still carries upstream — no side was silently taken
        body = subprocess.run(
            ["git", "--git-dir", str(self.origin), "show",
             "master:file.txt"], capture_output=True, text=True).stdout
        self.assertIn("upstream", body)
        reqs = c.get("requests") or []
        mc = next(r for r in reqs if r.get("id") == "merge-conflict")
        self.assertIn("file.txt", mc.get("ask") or "")
        # KNB-0178 execute-answer: the options carry explicit actions so
        # answer-sweep can resolve/drop/hold without a human middleman.
        self.assertEqual(
            [(o["id"], o["action"]) for o in mc["options"]],
            [("resolve", "queue"), ("drop", "retry"),
             ("hold", "hold")], mc["options"])
        self.assertNotEqual(c["action"].get("verified"), True)
        # a second sweep doesn't raise a duplicate while it stays open
        card2 = self.read_card()
        ms.sweep_card(card2, {}, dry=False)
        c2 = self.read_card()
        self.assertEqual(
            sum(1 for r in c2.get("requests") or []
                if str(r.get("id", "")).startswith("merge-conflict")), 1)

    def _seed_conflict(self):
        """Set up the stranded branch + upstream edit that conflicts on
        file.txt; shared by the conflict-request flood tests (KNB-0178)."""
        commit(self.wt, "file.txt", "session\n", "session change")
        other = self.tmp / "other"
        subprocess.run(["git", "clone", "-q", str(self.origin),
                        str(other)], capture_output=True)
        commit(other, "file.txt", "upstream\n", "upstream change")
        r = git(other, "push", "-q", "origin", "master")
        assert r.returncode == 0, r.stderr

    def _conflict_reqs(self, card: dict) -> list:
        return [r for r in card.get("requests") or []
                if str(r.get("id", "")).startswith("merge-conflict")]

    def test_conflict_answered_request_not_reposted(self):
        # KNB-0178 (2026-11-21): the old open_conflict_req() gate counted
        # only UNANSWERED requests, so once a human answered, every 15-min
        # pass minted another merge-conflict-N (~50 duplicates across 3
        # cards). Answering is not a new event — only a changed head/paths
        # is. Three passes after answering must add nothing.
        self._seed_conflict()
        self.assertTrue(ms.sweep_card(self.write_card(), {}, dry=False))
        c = self.read_card()
        sig = (c["action"].get("sweep") or {}).get("conflict_sig")
        self.assertTrue(sig, c)
        self.assertEqual(len(self._conflict_reqs(c)), 1, c.get("requests"))

        for r in self._conflict_reqs(c):
            r["status"] = "answered"
            r["answer"] = "let devin resolve the conflict and land it"
        (self.cards / "test-card.yml").write_text(
            yaml.safe_dump(c, allow_unicode=True, sort_keys=False))
        for _ in range(3):
            self.assertTrue(ms.sweep_card(self.read_card(), {}, dry=False))
        c2 = self.read_card()
        self.assertEqual(len(self._conflict_reqs(c2)), 1,
                         c2.get("requests"))
        self.assertEqual(
            (c2["action"].get("sweep") or {}).get("conflict_sig"), sig)

    def test_conflict_new_head_reposts_exactly_once(self):
        # A genuinely new conflict (new commits on the dispatch branch →
        # new head) must still raise exactly one fresh request, then go
        # quiet again on the same signature.
        self._seed_conflict()
        self.assertTrue(ms.sweep_card(self.write_card(), {}, dry=False))
        c = self.read_card()
        old_sig = (c["action"].get("sweep") or {}).get("conflict_sig")
        self.assertTrue(old_sig, c)

        commit(self.wt, "file.txt", "session v2\n", "session change 2")
        self.assertTrue(ms.sweep_card(self.read_card(), {}, dry=False))
        c2 = self.read_card()
        reqs = self._conflict_reqs(c2)
        self.assertEqual(len(reqs), 2, c2.get("requests"))
        self.assertEqual(reqs[-1]["id"], "merge-conflict-2")
        self.assertNotEqual(
            (c2["action"].get("sweep") or {}).get("conflict_sig"), old_sig)

        # stable again — the new signature suppresses further reposts
        self.assertTrue(ms.sweep_card(self.read_card(), {}, dry=False))
        c3 = self.read_card()
        self.assertEqual(len(self._conflict_reqs(c3)), 2,
                         c3.get("requests"))

    def _commit_symlink(self, name: str, target: str,
                        msg: str) -> None:
        os.symlink(target, self.wt / name)
        git(self.wt, "add", name)
        r = git(self.wt, "-c", "user.name=t", "-c", "user.email=t@t",
                "commit", "-qm", msg)
        assert r.returncode == 0, r.stderr

    def test_venv_symlink_shadow_blocks_merge(self):
        # the 2026-10-10 incident: `.venv/` in .gitignore never matched
        # the committed `.venv` SYMLINK — the guard must hold the merge.
        commit(self.wt, ".gitignore", ".venv/\n", "ignore venv dir")
        self._commit_symlink(".venv", "/nonexistent/venv", "worktree venv")
        commit(self.wt, "real.py", "x=1\n", "real work")
        card = self.write_card()
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        self.assertFalse(self.remote_has("master", ".venv"))
        self.assertFalse(self.remote_has("master", "real.py"))
        c = self.read_card()
        self.assertNotEqual(c["action"].get("verified"), True)
        head = dr._rev_parse(self.runner_repo, f"dispatch/{TID}") or ""
        self.assertEqual((c["action"].get("sweep") or {})
                         .get("shadow_blocked"), head[:12])
        self.assertTrue(any("shadow" in m.get("text", "")
                            and ".venv" in m.get("text", "")
                            for m in c.get("comms") or []), c["comms"])
        # same head — next pass does not re-merge or re-post
        n_comms = len(c.get("comms") or [])
        self.assertFalse(ms.sweep_card(self.read_card(), {}, dry=False))
        self.assertEqual(len(self.read_card().get("comms") or []),
                         n_comms)

    def test_dirpattern_file_shadow_blocks_merge(self):
        # a plain file whose name is ignored only as a directory —
        # `.venv/` covers `cache/` here — is the same shadow class.
        commit(self.wt, ".gitignore", "cache/\n", "ignore cache dir")
        commit(self.wt, "cache", "not a dir\n", "oops a file")
        commit(self.wt, "ok.py", "x=1\n", "real work")
        card = self.write_card()
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        self.assertFalse(self.remote_has("master", "cache"))
        c = self.read_card()
        self.assertTrue((c["action"].get("sweep") or {})
                        .get("shadow_blocked"))
        self.assertTrue(any("cache/" in m.get("text", "")
                            for m in c.get("comms") or []), c["comms"])

    def test_shadow_fixed_branch_merges_next_pass(self):
        # after flagging, a new head without the shadow must merge —
        # the stamp is head-keyed, not permanent.
        commit(self.wt, ".gitignore", ".venv/\n", "ignore")
        self._commit_symlink(".venv", "/nonexistent", "bad")
        card = self.write_card()
        ms.sweep_card(card, {}, dry=False)
        self.assertTrue((self.read_card()["action"].get("sweep") or {})
                        .get("shadow_blocked"))
        # fix: untrack the symlink (bare rule added too, like 172f25e)
        git(self.wt, "rm", "-q", "--cached", ".venv")
        os.unlink(self.wt / ".venv")
        commit(self.wt, ".gitignore", ".venv/\n.venv\n", "bare name")
        commit(self.wt, "good.py", "x=1\n", "work")
        self.assertTrue(ms.sweep_card(self.read_card(), {}, dry=False))
        self.assertTrue(self.remote_has("master", "good.py"))
        self.assertFalse(self.remote_has("master", ".venv"))
        self.assertIs(self.read_card()["action"].get("verified"), True)

    def test_dirty_worktree_flagged_not_fetched(self):
        commit(self.wt, "feature.py", "x=1\n", "work")
        (self.wt / "leftover.md").write_text("uncommitted\n")
        card = self.write_card()
        self.assertFalse(ms.sweep_card(card, {}, dry=False))
        self.assertFalse(self.remote_has("master", "feature.py"))
        c = self.read_card()
        self.assertTrue(any("dirty" in m.get("text", "")
                            for m in c.get("comms") or []))
        self.assertEqual(
            (c["action"].get("sweep") or {}).get("dirty"), 1)

    def test_failed_run_flagged_not_merged(self):
        commit(self.wt, "partial.py", "x=1\n", "partial")
        card = self.write_card(
            action={"type": "dispatch", "status": "failed",
                    "task_id": TID, "repo": "chaba"})
        self.assertFalse(ms.sweep_card(card, {}, dry=False))
        self.assertFalse(self.remote_has("master", "partial.py"))
        c = self.read_card()
        self.assertTrue((c["action"].get("sweep") or {})
                        .get("failed_noted"))

    def test_running_active_skipped(self):
        commit(self.wt, "live.py", "x=1\n", "wip")
        card = self.write_card(
            column="doing",
            action={"type": "dispatch", "status": "running",
                    "task_id": TID, "repo": "chaba"})
        active = {TID: {"unit": f"devin-task-{TID}", "age_s": 60,
                        "idle_s": 5}}
        self.assertFalse(ms.sweep_card(card, active, dry=False))
        self.assertFalse(self.remote_has("master", "live.py"))

    def test_stale_running_branch_rescued(self):
        commit(self.wt, "done.py", "x=1\n", "finished-but-unreported")
        card = self.write_card(
            column="doing",
            action={"type": "dispatch", "status": "running",
                    "task_id": TID, "repo": "chaba"})
        self.assertTrue(ms.sweep_card(card, {}, dry=False))
        self.assertTrue(self.remote_has("master", "done.py"))
        c = self.read_card()
        self.assertTrue((c["action"].get("sweep") or {})
                        .get("stale_running"))
        self.assertIs(c["action"].get("verified"), True)

    def test_task_id_from_comms(self):
        commit(self.wt, "comms.py", "x=1\n", "work")
        card = {"id": "test-card", "column": "review",
                "action": {"type": "dispatch", "status": "done",
                           "runner": "nowhere"},
                "comms": [{"at": "2026-01-01 00:00", "from": "nowhere",
                           "text": f"started devin-task-{TID} on "
                                   f"nowhere (dispatch)"}]}
        (self.cards / "test-card.yml").write_text(
            yaml.safe_dump(card, allow_unicode=True, sort_keys=False))
        # prove tid resolved from comms and the merge pipeline ran —
        # the 'nowhere' runner can't really fetch, so stub the
        # transport to the local path (same git semantics)
        probed = {}
        orig_probe, orig_fetch = ms.session_probe, ms.fetch_session

        def spy_probe(host, tid):
            probed["tid"] = tid
            return orig_probe("", tid)

        def spy_fetch(repo, host, probe):
            return orig_fetch(repo, "", probe)
        ms.session_probe, ms.fetch_session = spy_probe, spy_fetch
        try:
            ms.sweep_card(card, {}, dry=False)
        finally:
            ms.session_probe, ms.fetch_session = orig_probe, orig_fetch
        self.assertEqual(probed.get("tid"), TID)
        self.assertTrue(self.remote_has("master", "comms.py"))

    def test_task_id_prefers_latest_comms(self):
        # a retried card's comms carry every attempt's devin-task id —
        # the sweep must track the newest session, not the dead first one
        card = {"id": "retry-card", "column": "review",
                "action": {"type": "dispatch", "status": "done",
                           "runner": "nowhere"},
                "comms": [
                    {"at": "2026-01-01 00:00", "from": "nowhere",
                     "text": "started devin-task-20990101-000000-old-attempt "
                             "on nowhere"},
                    {"at": "2026-01-02 00:00", "from": "nowhere",
                     "text": "started devin-task-20990102-000000-new-attempt "
                             "on nowhere"}]}
        self.assertEqual(ms.task_id_for(card, "nowhere"),
                         "20990102-000000-new-attempt")

    def test_task_id_extends_comms_truncated_tid(self):
        # finish/sweep comms are text-capped — the newest devin-task
        # mention can be a strict prefix of the same run's full id on
        # its 'started' line (OPS-1898: sweep probed '...nesttoo' while
        # '...nesttools-parit' sat merged on master)
        card = {"id": "trunc-card", "column": "review",
                "action": {"type": "dispatch", "status": "done",
                           "runner": "nowhere"},
                "comms": [
                    {"at": "2026-01-01 00:00", "from": "nowhere",
                     "text": "started devin-task-25691206-191622-"
                             "source-reports-nesttools-parit on nowhere"},
                    {"at": "2026-01-01 00:10", "from": "nowhere",
                     "text": "finished (ok): exit=0 t/transcript.json | "
                             "devin-task-25691206-191622-source-reports-"
                             "nesttoo"}]}
        self.assertEqual(
            ms.task_id_for(card, "nowhere"),
            "25691206-191622-source-reports-nesttools-parit")

    def test_task_id_truncated_tid_does_not_cross_attempts(self):
        # a truncated newest mention must extend only within its own
        # run — an older attempt's id differs at the timestamp and can
        # never prefix-match
        card = {"id": "trunc-card2", "column": "review",
                "action": {"type": "dispatch", "status": "done",
                           "runner": "nowhere"},
                "comms": [
                    {"at": "2026-01-01 00:00", "from": "nowhere",
                     "text": "started devin-task-20990101-000000-"
                             "old-attempt-long-slug on nowhere"},
                    {"at": "2026-01-02 00:00", "from": "nowhere",
                     "text": "started devin-task-20990102-000000-"
                             "new-attempt on nowhere"},
                    {"at": "2026-01-02 00:10", "from": "nowhere",
                     "text": "finished (ok): exit=0 | devin-task-"
                             "20990102-000000-new-att"}]}
        self.assertEqual(ms.task_id_for(card, "nowhere"),
                         "20990102-000000-new-attempt")

    def test_zombie_flag_once(self):
        card = self.write_card(
            column="doing",
            action={"type": "dispatch", "status": "running",
                    "task_id": TID, "repo": "chaba"})
        host_units = {"mn01": [{"task": TID,
                                "unit": f"devin-task-{TID}.service",
                                "age_s": 30 * 3600,
                                "idle_s": 3 * 3600}]}
        n = ms.sweep_zombies(host_units, {TID: card}, dry=False)
        self.assertEqual(n, 1)
        c = self.read_card()
        self.assertTrue(any("zombie" in m.get("text", "")
                            for m in c.get("comms") or []))
        # second sweep — already flagged, no repeat
        card2 = self.read_card()
        n2 = ms.sweep_zombies(host_units, {TID: card2}, dry=False)
        self.assertEqual(n2, 0)

    def test_runner_probe_feeds_script_on_stdin(self):
        # regression: `python3 -` reads the program from stdin — an
        # earlier version never passed input= so every probe silently
        # ran an empty program and returned {}
        res = ms.runner_probe("", "import json;print(json.dumps({'ok':1}))")
        self.assertEqual(res, {"ok": 1})
        res = ms.runner_probe("", "import json,sys;"
                                  "print(json.dumps({'a':sys.argv[1]}))",
                              "hello")
        self.assertEqual(res, {"a": "hello"})

    def test_zombie_below_threshold_ignored(self):
        card = self.write_card()
        host_units = {"mn01": [{"task": TID, "unit": "u",
                                "age_s": 7 * 3600,   # old enough…
                                "idle_s": 60}]}       # …but still alive
        n = ms.sweep_zombies(host_units, {TID: card}, dry=False)
        self.assertEqual(n, 0)

    def test_outcome_archive_moves_only_aged_root_docs(self):
        # OPS-3165: aged root dispatch-outcome-*.md move to
        # docs/dispatch-outcomes/<YYYY-MM>/; recent ones stay at root.
        ms.CHABA_REPO = self.served
        old = "dispatch-outcome-20200101-000000-ancient.md"
        recent = (f"dispatch-outcome-{time.strftime('%Y%m%d')}"
                  "-000000-fresh.md")
        commit(self.served, old, "# old\n", "old outcome")
        commit(self.served, recent, "# fresh\n", "fresh outcome")
        r = git(self.served, "push", "-q", "origin", "master")
        assert r.returncode == 0, r.stderr
        n = ms.archive_outcome_docs(dry=False)
        self.assertEqual(n, 1)
        self.assertTrue(self.remote_has(
            "master", f"docs/dispatch-outcomes/2020-01/{old}"))
        self.assertFalse(self.remote_has("master", old))
        self.assertTrue(self.remote_has("master", recent))
        # second pass is a no-op — nothing left to archive
        self.assertEqual(ms.archive_outcome_docs(dry=False), 0)


class TmpSweepCase(unittest.TestCase):
    """_sweep_stale_mwts — the in-job aging rule for leaked
    merge-sweep-* tempdirs (card merge-sweep-leaks-tmp-workdirs-85-
    stale-2a503f: 85 stale dirs ~35G filled idc03 /tmp to 100%)."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        self._patches = [
            mock.patch.object(ms.tempfile, "gettempdir",
                              return_value=str(self.tmp)),
            mock.patch.object(ms, "MWT_STALE_S", 3600),
        ]
        for p in self._patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self._patches])
        self.addCleanup(self._td.cleanup)

    def _mk(self, name, age_s):
        d = self.tmp / name
        d.mkdir()
        (d / "f").write_text("x")
        old = time.time() - age_s
        os.utime(d, (old, old))
        return d

    def test_sweep_removes_only_stale(self):
        stale = self._mk("merge-sweep-old", 7200)
        fresh = self._mk("merge-sweep-new", 60)
        other = self._mk("other-dir", 7200)
        link = self.tmp / "merge-sweep-link"
        link.symlink_to(stale)
        tracked = self._mk("merge-sweep-tracked", 7200)
        ms._ACTIVE_MWTS.add(tracked)
        try:
            n = ms._sweep_stale_mwts(dry=False)
        finally:
            ms._ACTIVE_MWTS.discard(tracked)
        self.assertEqual(n, 1)
        self.assertFalse(stale.exists())
        self.assertTrue(fresh.exists())
        self.assertTrue(other.exists())
        self.assertTrue(tracked.exists())
        self.assertTrue(link.is_symlink())

    def test_sweep_dry_run_removes_nothing(self):
        stale = self._mk("merge-sweep-old", 7200)
        n = ms._sweep_stale_mwts(dry=True)
        self.assertEqual(n, 1)
        self.assertTrue(stale.exists())


class TaskIdReTest(unittest.TestCase):
    """TASK_ID_RE must resolve both tid shapes from comms: devin-dispatch
    20261026-173617-<slug> AND runner-agent OpenCode lanes
    <card-id>-<epoch> (the 2026-10-26 devnest-fl-pilot-report stranded
    branch — finish consumed state.json before the sweep merged, and the
    comms fallback couldn't parse the opencode tid)."""

    def _hit(self, text):
        m = ms.TASK_ID_RE.search(text)
        return m.group(1) if m else None

    def test_devin_dispatch_tid(self):
        self.assertEqual(
            self._hit("started devin-task-20261026-173617-pilot-classes-1"
                      "-docs-config-ch on idc02 (dispatch)"),
            "20261026-173617-pilot-classes-1-docs-config-ch")

    def test_opencode_lane_tid(self):
        self.assertEqual(
            self._hit("started devin-task-devnest-fl-pilot-report-"
                      "1793011692 on tony-dell (dispatch)"),
            "devnest-fl-pilot-report-1793011692")

    def test_opencode_probe_tid(self):
        self.assertEqual(
            self._hit("devin-task-opencode-closeout-probe-dell-"
                      "1792968507"),
            "opencode-closeout-probe-dell-1792968507")

    def test_no_false_positives(self):
        for s in ("devin-task-short-123", "devin-task-abc",
                  "no unit here", "devin-task-123"):
            self.assertIsNone(self._hit(s))


class SpecGapAutoCardTest(unittest.TestCase):
    """_maybe_card_spec_gap (merge-sweep-spec-gap-60char-selfcollision-
    400-loop): a >=60-char parent id used to produce child == cid, the
    /card POST 400'd 'already exists', and api_post's bare HTTPError
    string never matched the dedupe check — spec_cov_carded never
    stamped and every sweep pass re-POSTed + re-noted (the 2026-12-22
    -spe spam). No git fixture needed: the function only touches
    CARD_DIR (locked_edit), api_post, and by_id."""

    SPE = ("opencode-lane-enable-opencode-lanes-1-on-16be2f"
           "-spec-gap-spe")
    GAP = {"kind": "uncovered", "tid": "20261222-000000-x",
           "doc": "dispatch-outcome-20261222-000000-x.md",
           "uncovered": ["item one", "item two"]}

    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        self.cards = self.tmp / "cards"
        self.cards.mkdir()
        self._mod = {"CARD_DIR": ms.CARD_DIR, "API": ms.API}
        ms.CARD_DIR = self.cards
        ms.API = "http://127.0.0.1:9"
        ms._commit_ctx_cache.clear()

    def tearDown(self) -> None:
        for k, v in self._mod.items():
            setattr(ms, k, v)
        self._td.cleanup()

    def _write(self, card: dict) -> None:
        (self.cards / f"{card['id']}.yml").write_text(
            yaml.safe_dump(card, allow_unicode=True, sort_keys=False))

    def _read(self, cid: str) -> dict:
        return yaml.safe_load(
            (self.cards / f"{cid}.yml").read_text())

    def _parent(self, cid: str) -> dict:
        return {"id": cid, "column": "review",
                "action": {"type": "dispatch", "status": "done",
                           "task_id": "20261222-000000-x",
                           "repo": "chaba"},
                "spec": "multi\nphase spec", "comms": []}

    # ---------------------------------------------------- child id
    def test_child_id_plain_suffix_when_it_fits(self):
        self.assertEqual(ms._spec_gap_child_id("short-card"),
                         "short-card-spec-gap")
        cid = "c" * 51
        self.assertEqual(ms._spec_gap_child_id(cid), cid + "-spec-gap")
        self.assertEqual(len(ms._spec_gap_child_id(cid)), 60)

    def test_child_id_hashed_when_suffix_overflows(self):
        for n in (52, 55, 59, 60, 80):
            cid = "c" * n
            child = ms._spec_gap_child_id(cid)
            self.assertLessEqual(len(child), 60)
            self.assertNotEqual(child, cid)
            self.assertIn("-spec-gap-", child)
            # deterministic — the dedupe contract depends on it
            self.assertEqual(child, ms._spec_gap_child_id(cid))
            self.assertNotEqual(child,
                                ms._spec_gap_child_id("d" * n))

    # ---------------------------------------------------- api_post
    def test_api_post_surfaces_http_error_body(self):
        # board-api's 400 carries {"error": "card <id> already exists"}
        # — the dedupe check can only fire if api_post surfaces it
        fp = io.BytesIO(b'{"error": "card abc already exists"}')
        err = urllib.error.HTTPError("http://x/card", 400,
                                     "Bad Request", {}, fp)
        with mock.patch("urllib.request.urlopen", side_effect=err):
            r = ms.api_post("/card", {"id": "abc"})
        self.assertIn("already exists", str(r.get("error")))

    def test_api_post_non_json_error_body_falls_back(self):
        fp = io.BytesIO(b"<html>oops</html>")
        err = urllib.error.HTTPError("http://x/card", 502,
                                     "Bad Gateway", {}, fp)
        with mock.patch("urllib.request.urlopen", side_effect=err):
            r = ms.api_post("/card", {"id": "abc"})
        self.assertIn("HTTPError", str(r.get("error")))

    # ------------------------------------------------- auto-carding
    def test_60char_parent_never_self_collides_and_stamps(self):
        self.assertEqual(len(self.SPE), 60)
        card = self._parent(self.SPE)
        self._write(card)
        posts = []

        def fake_post(path, body):
            posts.append((path, dict(body)))
            if path == "/card":
                return {"error": "HTTP 400: card "
                        f"{body.get('id')} already exists"}
            return {"message": "ok"}

        with mock.patch.object(ms, "api_post", fake_post):
            ms._maybe_card_spec_gap(card, self.GAP, dry=False,
                                    by_id={self.SPE: card})
            # a real second pass reloads the card — the stamp must
            # stop the retry
            card = self._read(self.SPE)
            ms._maybe_card_spec_gap(card, self.GAP, dry=False,
                                    by_id={self.SPE: card})
        card_posts = [b for p, b in posts if p == "/card"]
        self.assertEqual(len(card_posts), 1)
        child = card_posts[0]["id"]
        self.assertNotEqual(child, self.SPE)
        self.assertLessEqual(len(child), 60)
        self.assertIn("-spec-gap-", child)
        saved = self._read(self.SPE)
        self.assertEqual(
            saved["action"]["sweep"]["spec_cov_carded"], child)

    def test_child_inherits_parent_ansible_disposition(self):
        # OPS-3150: a spec-gap remainder does the same class of work as
        # its parent — an absent `ansible:` makes the child an instant
        # A1/A2 wound when it queues (2026-12-30 drain: half the
        # offenders were spec-gap children of stamped parents)
        card = self._parent("ansible-parent-card")
        card["ansible"] = "ansible/playbooks/jobs-units-converge.yml"
        self._write(card)
        posts = []

        def fake_post(path, body):
            posts.append((path, dict(body)))
            return {"message": "ok"}

        with mock.patch.object(ms, "api_post", fake_post):
            ms._maybe_card_spec_gap(card, self.GAP, dry=False,
                                    by_id={card["id"]: card})
        card_posts = [b for p, b in posts if p == "/card"]
        self.assertEqual(len(card_posts), 1)
        self.assertEqual(card_posts[0]["ansible"],
                         "ansible/playbooks/jobs-units-converge.yml")

    def test_child_omits_ansible_when_parent_has_none(self):
        card = self._parent("no-ansible-parent")
        self._write(card)
        posts = []

        def fake_post(path, body):
            posts.append((path, dict(body)))
            return {"message": "ok"}

        with mock.patch.object(ms, "api_post", fake_post):
            ms._maybe_card_spec_gap(card, self.GAP, dry=False,
                                    by_id={card["id"]: card})
        card_posts = [b for p, b in posts if p == "/card"]
        self.assertEqual(len(card_posts), 1)
        self.assertNotIn("ansible", card_posts[0])

    def test_identical_live_spec_gap_dedupes_by_signature(self):
        # the -spe card's two items are identical to the live
        # -spec-gap parent's — a second auto-card is a duplicate
        # vehicle; stamp the existing card instead of POSTing
        card = self._parent(self.SPE)
        self._write(card)
        dup = {"id": "opencode-lane-enable-opencode-lanes-1-on-"
                     "16be2f-spec-gap",
               "column": "doing", "tags": ["process", "spec-gap"],
               "spec": ("REMAINDER of parent — context\n\n"
                        "UNCOVERED SPEC ITEMS:\n"
                        "- item one\n- item two\n\n"
                        "--- parent spec (context) ---\nparent spec")}
        by_id = {self.SPE: card, dup["id"]: dup}
        posts = []

        def fake_post(path, body):
            posts.append(path)
            return {"message": "ok"}

        gap = dict(self.GAP, uncovered=["item two", "item one"])
        with mock.patch.object(ms, "api_post", fake_post):
            ms._maybe_card_spec_gap(card, gap, dry=False, by_id=by_id)
        self.assertNotIn("/card", posts)
        saved = self._read(self.SPE)
        self.assertEqual(
            saved["action"]["sweep"]["spec_cov_carded"], dup["id"])

    def test_done_spec_gap_does_not_dedupe(self):
        # a terminal spec-gap card is not a live vehicle — its
        # identical items don't block a fresh remainder card
        card = self._parent("m" * 60)
        self._write(card)
        dup = {"id": "old-spec-gap-card", "column": "done",
               "spec": ("UNCOVERED SPEC ITEMS:\n"
                        "- item one\n- item two\n\n"
                        "--- parent spec (context) ---\nparent spec")}
        posts = []

        def fake_post(path, body):
            posts.append(path)
            return {"error": "HTTP 500: boom"} if path == "/card" \
                else {"message": "ok"}

        with mock.patch.object(ms, "api_post", fake_post):
            ms._maybe_card_spec_gap(card, self.GAP, dry=False,
                                    by_id={"m" * 60: card,
                                           dup["id"]: dup})
        self.assertIn("/card", posts)

    def test_api_error_without_already_exists_retries(self):
        # a genuine API failure must NOT stamp — the next pass retries
        cid = "a" * 60
        card = self._parent(cid)
        self._write(card)
        posts = []

        def fake_post(path, body):
            posts.append(path)
            return {"error": "HTTP 500: backend exploded"} \
                if path == "/card" else {"message": "ok"}

        with mock.patch.object(ms, "api_post", fake_post):
            ms._maybe_card_spec_gap(card, self.GAP, dry=False)
            card = self._read(cid)
            ms._maybe_card_spec_gap(card, self.GAP, dry=False)
        self.assertEqual(posts.count("/card"), 2)
        saved = self._read(cid)
        self.assertNotIn("spec_cov_carded",
                         (saved.get("action") or {}).get("sweep") or {})


class SpecGapChainBudgetTest(unittest.TestCase):
    """Chain-wide attempt/progress budget for spec-gap follow-ups
    (merge-sweep-spec-gap-chain-budget — the PR #394 review thread
    'Unbounded dispatches for unchanged spec gaps'). Each auto-carded
    child used to start a fresh dispatch budget, so a follow-up
    re-reporting the SAME uncovered items recursed forever (the
    ops-report-distill-*spec-gap* and mddb-embed-throughput chains).
    Ancestry comes from the spec's REMAINDER-of/Parent-card pointers +
    the carried spec-gap-chain marker — never id truncation."""

    ITEMS = ["Verify: sustained p95 < 5s over 24h", "queue depth < 100"]
    GAP = {"kind": "uncovered", "tid": "20261223-000000-x",
           "doc": "dispatch-outcome-20261223-000000-x.md",
           "uncovered": ITEMS}

    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        self.cards = self.tmp / "cards"
        self.cards.mkdir()
        self._mod = {"CARD_DIR": ms.CARD_DIR, "API": ms.API}
        ms.CARD_DIR = self.cards
        ms.API = "http://127.0.0.1:9"
        ms._commit_ctx_cache.clear()
        self.posts = []

    def tearDown(self) -> None:
        for k, v in self._mod.items():
            setattr(ms, k, v)
        self._td.cleanup()

    # ---------------------------------------------------- fixtures
    def _write(self, card: dict) -> None:
        (self.cards / f"{card['id']}.yml").write_text(
            yaml.safe_dump(card, allow_unicode=True, sort_keys=False))

    def _read(self, cid: str) -> dict:
        return yaml.safe_load(
            (self.cards / f"{cid}.yml").read_text())

    def _chain_card(self, cid: str, parent_id: str, items,
                    column: str = "done", marker=None) -> dict:
        """An auto-carded spec-gap child as merge-sweep writes it:
        REMAINDER-of + Parent-card header, optional chain marker,
        UNCOVERED block, embedded parent spec."""
        sig = ms._spec_gap_sig(items)
        head = [
            f"REMAINDER of {parent_id} — spec_coverage gap declared "
            "by dispatch t-1 (outcome doc d.md).",
            f"Parent card: docs/ssot/kanban/cards/{parent_id}.yml — "
            "read its spec and comms for full context; deliver ONLY "
            "the uncovered items below.",
        ]
        if marker:
            gen, root, run = marker
            head.append(f"spec-gap-chain: gen={gen} root={root} "
                        f"sig={sig} run={run}")
        spec = ("\n".join(head) + "\n\nUNCOVERED SPEC ITEMS:\n"
                + "".join(f"- {i}\n" for i in items)
                + "\n--- parent spec (context) ---\nparent spec")
        return {"id": cid, "column": column, "spec": spec,
                "tags": ["process", "dispatch", "spec-gap"],
                "comms": [],
                "action": {"type": "dispatch", "status": "done",
                           "repo": "chaba"}}

    def _fake_post(self, path, body):
        self.posts.append((path, dict(body)))
        if path == "/request":
            # behave like board-api: persist the request on the card
            p = self.cards / f"{body.get('id')}.yml"
            c = yaml.safe_load(p.read_text())
            c.setdefault("requests", []).append(
                {"id": body.get("request_id"), "ask": body.get("ask"),
                 "status": "open", "options": body.get("options"),
                 "suggested": body.get("suggested"),
                 "at": "2026-12-23 00:00", "from": "chaba"})
            p.write_text(yaml.safe_dump(
                c, allow_unicode=True, sort_keys=False))
        return {"message": "ok", "id": body.get("id")}

    def _posts_to(self, path):
        return [b for p, b in self.posts if p == path]

    # ------------------------------------------------- ancestry parse
    def test_parent_id_ignores_nested_ancestor_blocks(self):
        # a spec whose own header lacks REMAINDER-of but embeds a
        # parent's spec containing one must NOT inherit that link —
        # only the card's own header counts
        spec = ("plain spec\n\n--- parent spec (context) ---\n"
                "REMAINDER of some-other-card — context\n"
                "UNCOVERED SPEC ITEMS:\n- x\n")
        self.assertEqual(ms._spec_gap_parent_id({"spec": spec}), "")
        own = ("REMAINDER of real-parent — ctx\n\n"
               "--- parent spec (context) ---\n"
               "REMAINDER of other — nested\n")
        self.assertEqual(
            ms._spec_gap_parent_id({"spec": own}), "real-parent")

    def test_id_depth_counts_legacy_and_hash_forms(self):
        self.assertEqual(ms._spec_gap_id_depth("plain-card"), 0)
        self.assertEqual(
            ms._spec_gap_id_depth("a-spec-gap-spec-gap"), 2)
        h = ms._spec_gap_child_id("r" * 55)
        self.assertIn("-spec-gap-", h)
        self.assertEqual(ms._spec_gap_id_depth(h), 1)
        self.assertEqual(ms._spec_gap_id_depth(h + "-spec-gap"), 2)
        # pre-#394 truncated '-spe' tail still counts once
        self.assertEqual(
            ms._spec_gap_id_depth("x-spec-gap-spec-gap-spe"), 3)

    # ------------------------------------------------- budget paths
    def test_short_legacy_chain_same_gap_exhausts(self):
        # root -> c1 -> c2 -> c3(current): every generation re-reported
        # the identical uncovered set; ancestors are done (the state
        # that lets chains recurse — live-dup only sees live cards)
        items = list(self.ITEMS)
        root = {"id": "chain-root", "column": "done",
                "spec": "multi phase spec", "comms": []}
        c1 = self._chain_card("chain-root-spec-gap", "chain-root",
                              items)
        c2 = self._chain_card("chain-root-spec-gap-spec-gap",
                              "chain-root-spec-gap", items)
        c3 = self._chain_card(
            "chain-root-spec-gap-spec-gap-spec-gap",
            "chain-root-spec-gap-spec-gap", items, column="review")
        by_id = {c["id"]: c for c in (root, c1, c2, c3)}
        for c in (root, c1, c2, c3):
            self._write(c)
        card = self._read(c3["id"])
        with mock.patch.object(ms, "api_post", self._fake_post):
            ms._maybe_card_spec_gap(card, dict(self.GAP), dry=False,
                                    by_id=by_id)
        self.assertEqual(self._posts_to("/card"), [])
        reqs = self._posts_to("/request")
        self.assertEqual(len(reqs), 1)
        self.assertEqual(reqs[0]["request_id"], "spec-gap-budget")
        self.assertTrue(reqs[0]["options"])
        self.assertTrue(reqs[0]["suggested"])
        saved = self._read(c3["id"])
        sweep = (saved.get("action") or {}).get("sweep") or {}
        spent = next(v for k, v in sweep.items()
                     if k.startswith("spec_gap_budget_"))
        self.assertEqual(spent["sig"], ms._spec_gap_sig(items))
        self.assertGreater(spent["run"], ms.SPEC_GAP_SAME_RUN)
        # second pass: tombstone + open request -> fully silent
        self.posts.clear()
        card = self._read(c3["id"])
        with mock.patch.object(ms, "api_post", self._fake_post):
            ms._maybe_card_spec_gap(card, dict(self.GAP), dry=False,
                                    by_id=by_id)
        self.assertEqual(self._posts_to("/card"), [])
        self.assertEqual(self._posts_to("/request"), [])

    def test_hash_suffixed_chain_ancestry_via_spec_not_id(self):
        # 55-char root forces '-spec-gap-<sha6>' child ids whose 44-char
        # prefixes are identical across generations — id parsing cannot
        # see depth; the REMAINDER-of pointer carries it
        root_id = "r" * 55
        root = {"id": root_id, "column": "done",
                "spec": "multi phase spec", "comms": []}
        c1id = ms._spec_gap_child_id(root_id)
        c2id = ms._spec_gap_child_id(c1id)
        c3id = ms._spec_gap_child_id(c2id)
        self.assertNotIn(root_id, c3id)   # ancestry is NOT in the id
        items = list(self.ITEMS)
        c1 = self._chain_card(c1id, root_id, items)
        c2 = self._chain_card(c2id, c1id, items)
        c3 = self._chain_card(c3id, c2id, items, column="review")
        by_id = {c["id"]: c for c in (root, c1, c2, c3)}
        for c in (root, c1, c2, c3):
            self._write(c)
        card = self._read(c3id)
        with mock.patch.object(ms, "api_post", self._fake_post):
            ms._maybe_card_spec_gap(card, dict(self.GAP), dry=False,
                                    by_id=by_id)
        self.assertEqual(self._posts_to("/card"), [])
        self.assertEqual(len(self._posts_to("/request")), 1)

    def test_progress_transition_resets_run_then_bounds(self):
        # root reported {A,B}; c1 covered A and reported {B}; the
        # identical-set run starts at c1's report — c2/c3 re-reports
        # are inside budget, c4's is the one that exhausts
        a_items = ["item A done later", "Verify: sustained p95"]
        b_items = ["Verify: sustained p95"]
        root = {"id": "prog-root", "column": "done",
                "spec": "multi phase spec", "comms": []}
        c1 = self._chain_card("prog-root-spec-gap", "prog-root",
                              a_items)
        c2 = self._chain_card("prog-root-spec-gap-spec-gap",
                              "prog-root-spec-gap", b_items)
        c3 = self._chain_card(
            "prog-root-spec-gap-spec-gap-spec-gap",
            "prog-root-spec-gap-spec-gap", b_items)
        c4 = self._chain_card(
            "prog-root-spec-gap-spec-gap-spec-gap-spec-gap",
            "prog-root-spec-gap-spec-gap-spec-gap", b_items,
            column="review")
        base = [root, c1, c2, c3]
        for c in base + [c4]:
            self._write(c)
        gap_b = dict(self.GAP, uncovered=b_items)
        # c3 (run=3) is still inside budget -> cards the next gen,
        # marker carries gen=4 run=3
        by_id3 = {c["id"]: c for c in base}
        with mock.patch.object(ms, "api_post", self._fake_post):
            ms._maybe_card_spec_gap(self._read(c3["id"]),
                                    dict(gap_b), dry=False, by_id=by_id3)
        cards = self._posts_to("/card")
        self.assertEqual(len(cards), 1)
        self.assertIn("spec-gap-chain: gen=4", cards[0]["spec"])
        self.assertIn("run=3", cards[0]["spec"])
        # c4 re-reports the same {B} -> run=4 -> exhausted
        self.posts.clear()
        by_id4 = {c["id"]: c for c in base + [c4]}
        with mock.patch.object(ms, "api_post", self._fake_post):
            ms._maybe_card_spec_gap(self._read(c4["id"]),
                                    dict(gap_b), dry=False, by_id=by_id4)
        self.assertEqual(self._posts_to("/card"), [])
        self.assertEqual(len(self._posts_to("/request")), 1)

    def test_changed_gap_text_is_new_evidence(self):
        # deep in a same-sig chain, a DIFFERENT uncovered set resets the
        # run — new evidence may continue within the depth cap
        items = list(self.ITEMS)
        root = {"id": "chg-root", "column": "done",
                "spec": "multi phase spec", "comms": []}
        c1 = self._chain_card("chg-root-spec-gap", "chg-root", items)
        c2 = self._chain_card("chg-root-spec-gap-spec-gap",
                              "chg-root-spec-gap", items)
        c3 = self._chain_card(
            "chg-root-spec-gap-spec-gap-spec-gap",
            "chg-root-spec-gap-spec-gap", items, column="review")
        by_id = {c["id"]: c for c in (root, c1, c2, c3)}
        for c in (root, c1, c2, c3):
            self._write(c)
        new_items = ["brand new uncovered item"]
        gap = dict(self.GAP, uncovered=new_items)
        with mock.patch.object(ms, "api_post", self._fake_post):
            ms._maybe_card_spec_gap(self._read(c3["id"]), gap,
                                    dry=False, by_id=by_id)
        cards = self._posts_to("/card")
        self.assertEqual(len(cards), 1)
        self.assertIn("spec-gap-chain: gen=4", cards[0]["spec"])
        self.assertIn("run=1", cards[0]["spec"])

    def test_marker_carries_budget_without_by_id(self):
        # ancestors archived out of cards/ -> walk sees nothing; the
        # spec-gap-chain marker still bounds the chain
        sig = ms._spec_gap_sig(self.ITEMS)
        card = self._chain_card(
            "archived-ancestor-child", "gone-parent", self.ITEMS,
            column="review", marker=(7, "old-root", 3))
        self._write(card)
        # marker run=3 + same sig -> run=4 > SAME_RUN -> exhausted
        with mock.patch.object(ms, "api_post", self._fake_post):
            ms._maybe_card_spec_gap(self._read(card["id"]),
                                    dict(self.GAP), dry=False,
                                    by_id=None)
        self.assertEqual(self._posts_to("/card"), [])
        self.assertEqual(len(self._posts_to("/request")), 1)
        # a fresh-sig report on a gen-7 card still cards (run resets)
        self.posts.clear()
        gap = dict(self.GAP, uncovered=["different items now"])
        with mock.patch.object(ms, "api_post", self._fake_post):
            ms._maybe_card_spec_gap(self._read(card["id"]), gap,
                                    dry=False, by_id=None)
        self.assertEqual(len(self._posts_to("/card")), 1)

    def test_depth_cap_bounds_sig_alternating_chains(self):
        # run stays 1 (sig changes every generation) but depth hits the
        # cap — the backstop for whack-a-mole chains
        sig = ms._spec_gap_sig(self.ITEMS)
        card = self._chain_card(
            "deep-chain-child", "gone", self.ITEMS, column="review",
            marker=(ms.SPEC_GAP_MAX_DEPTH, "old-root", 1))
        self._write(card)
        gap = dict(self.GAP, uncovered=["yet another new item"])
        with mock.patch.object(ms, "api_post", self._fake_post):
            ms._maybe_card_spec_gap(self._read(card["id"]), gap,
                                    dry=False, by_id=None)
        self.assertEqual(self._posts_to("/card"), [])
        self.assertEqual(len(self._posts_to("/request")), 1)
        # one below the cap -> allowed, marker carries gen+1
        self.posts.clear()
        card2 = self._chain_card(
            "deep-chain-child-2", "gone", self.ITEMS, column="review",
            marker=(ms.SPEC_GAP_MAX_DEPTH - 1, "old-root", 1))
        self._write(card2)
        with mock.patch.object(ms, "api_post", self._fake_post):
            ms._maybe_card_spec_gap(self._read(card2["id"]), gap,
                                    dry=False, by_id=None)
        cards = self._posts_to("/card")
        self.assertEqual(len(cards), 1)
        self.assertIn(
            f"gen={ms.SPEC_GAP_MAX_DEPTH}", cards[0]["spec"])

    def test_live_dup_still_dedupes_before_budget(self):
        # a live spec-gap card carrying the identical remainder remains
        # the vehicle — dedupe precedes the budget check
        root = {"id": "dup-root", "column": "done",
                "spec": "multi phase spec", "comms": []}
        c1 = self._chain_card("dup-root-spec-gap", "dup-root",
                              self.ITEMS)
        cur = self._chain_card(
            "dup-root-spec-gap-spec-gap", "dup-root-spec-gap",
            self.ITEMS, column="review")
        live = self._chain_card("dup-root-spec-gap-dup", "dup-root",
                                self.ITEMS, column="doing")
        by_id = {c["id"]: c for c in (root, c1, cur, live)}
        for c in (root, c1, cur, live):
            self._write(c)
        with mock.patch.object(ms, "api_post", self._fake_post):
            ms._maybe_card_spec_gap(self._read(cur["id"]),
                                    dict(self.GAP), dry=False,
                                    by_id=by_id)
        self.assertEqual(self._posts_to("/card"), [])
        self.assertEqual(self._posts_to("/request"), [])
        saved = self._read(cur["id"])
        self.assertEqual(
            (saved.get("action") or {}).get("sweep", {})
            .get("spec_cov_carded"), live["id"])


class NonGitExecutorSkipTest(unittest.TestCase):
    """Non-git executors (hermes, nlm_batch) never create worktrees or
    branches — sweep_card must skip them without probing or flagging."""

    def test_skips_hermes_and_nlm_batch_without_probe_or_flag(self):
        cases = (
            ("hermes", "doing", "running"),
            ("hermes", "review", "done"),
            ("nlm_batch", "doing", "running"),
            ("nlm_batch", "review", "done"),
        )
        for ex, col, st in cases:
            card = {
                "id": f"nongit-{ex}-{col}",
                "column": col,
                "action": {
                    "type": "dispatch",
                    "executor": ex,
                    "status": st,
                    "runner": "idc02",
                    "task_id": f"nongit-{ex}-123",
                },
            }
            with self.subTest(executor=ex, column=col, status=st):
                with mock.patch.object(ms, "session_probe") as mp, \
                        mock.patch.object(ms, "flag_once") as mf:
                    self.assertFalse(ms.sweep_card(card, {}, dry=False))
                    mp.assert_not_called()
                    mf.assert_not_called()


if __name__ == "__main__":
    unittest.main()
