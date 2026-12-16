"""Claim/start/merge cycle race fixes (audit 2026-12-15, card
kanban-dispatch-claim-cycle-race-fixes).

  S1  start_pending write-back requires status=='starting' +
      runner==HOST — a card held/retried/reclaimed during the ~120s
      unlocked devin-dispatch start keeps its new owner
  S2  devin-dispatch start crash paths: subprocess exceptions route to
      _fail_or_requeue instead of killing the pass; rc==0 + empty
      stdout fails honestly (no IndexError); a task dir left behind by
      a post-mkdir crash recovers the task id (no double-launch)
  S4  merge_pending_one write-back requires status=='done' +
      merge_pending still set — a mid-merge do=retry owns the card now
  S5  claim_sort_key starvation measures action.queued_at (stamped on
      every transition into queued), not card.updated which every
      defer-note/comms write bumps
  S10 duplicate _blocker_released removed; _run_mutex serializes whole
      dispatcher passes (manual run vs timer overlap)
"""

from __future__ import annotations

import fcntl
import importlib.util
import os
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "board"))
import dispatch_repos as dr  # noqa: E402


def _load(name: str, fname: str):
    spec = importlib.util.spec_from_file_location(
        name, REPO / "scripts" / "board" / fname)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


kd = _load("kd_claim_races", "kanban-dispatch.py")


def _write_card(path: Path, card: dict) -> None:
    path.write_text(yaml.safe_dump(card, sort_keys=False))


def _read_card(path: Path) -> dict:
    return yaml.safe_load(path.read_text()) or {}


class _StartPendingBase(unittest.TestCase):
    """start_pending with the slow/IO edges mocked: build_task,
    devin-lane acquire/release, the dispatcher subprocess, and the
    card flock redirected to a tmp file (never the live board lock)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.card_path = self.dir / "race-card.yml"
        self.cid = "race-card-" + str(os.getpid())
        _write_card(self.card_path, {
            "id": self.cid, "column": "doing", "comms": [],
            "action": {"type": "dispatch", "status": "starting",
                       "runner": kd.HOST, "attempts": 1,
                       "repo": "chaba"},
            "claim": {"since": "2026-12-15 20:00"}})
        self.releases = []
        self._saved = (kd.LOCK, kd.build_task, kd.devin_lane_acquire,
                       kd.devin_lane_release, kd.sh, kd.DISPATCH,
                       os.environ.get("DISPATCH_DIR"))
        kd.LOCK = self.dir / "board.lock"
        kd.build_task = lambda card: "task text"
        kd.devin_lane_acquire = lambda cid: (True, "")
        kd.devin_lane_release = lambda cid, ok=None: \
            self.releases.append((cid, ok))
        kd.DISPATCH = "/bin/true"

    def tearDown(self):
        (kd.LOCK, kd.build_task, kd.devin_lane_acquire,
         kd.devin_lane_release, kd.sh, kd.DISPATCH) = self._saved[:6]
        if self._saved[6] is None:
            os.environ.pop("DISPATCH_DIR", None)
        else:
            os.environ["DISPATCH_DIR"] = self._saved[6]
        self._tmp.cleanup()

    def _result(self, rc=0, stdout="20261215-000000-race\n",
                stderr=""):
        return subprocess.CompletedProcess(
            ["devin-dispatch"], rc, stdout=stdout, stderr=stderr)


class StartPendingOwnershipTest(_StartPendingBase):
    """S1 — the phase-B write-back is guarded like _lane_defer_revert."""

    def test_happy_path_stamps_running(self):
        kd.sh = lambda *a, **k: self._result()
        out = kd.start_pending(self.card_path)
        self.assertIn("dispatched 20261215-000000-race", out)
        a = _read_card(self.card_path)["action"]
        self.assertEqual(a["status"], "running")
        self.assertEqual(a["task_id"], "20261215-000000-race")
        self.assertEqual(a["runner"], kd.HOST)

    def test_reclaimed_card_not_overwritten(self):
        """Card re-queued (do=retry) during the unlocked start: apply()
        must bail instead of stamping running/task_id onto the new
        cycle."""
        def fake_sh(*a, **k):
            # simulate board-api do=retry landing mid-launch
            c = _read_card(self.card_path)
            c["action"]["status"] = "queued"
            c["action"].pop("runner", None)
            _write_card(self.card_path, c)
            return self._result()
        kd.sh = fake_sh
        out = kd.start_pending(self.card_path)
        self.assertIn("claim moved on", out)
        a = _read_card(self.card_path)["action"]
        self.assertEqual(a["status"], "queued")
        self.assertNotIn("task_id", a)
        self.assertNotIn("running", str(a))

    def test_foreign_runner_card_not_overwritten(self):
        def fake_sh(*a, **k):
            c = _read_card(self.card_path)
            c["action"]["status"] = "starting"
            c["action"]["runner"] = "other-host"
            _write_card(self.card_path, c)
            return self._result()
        kd.sh = fake_sh
        out = kd.start_pending(self.card_path)
        self.assertIn("claim moved on", out)
        a = _read_card(self.card_path)["action"]
        self.assertEqual(a["runner"], "other-host")
        self.assertNotIn("task_id", a)


class StartPendingCrashTest(_StartPendingBase):
    """S2 — devin-dispatch start exception / empty-output paths."""

    def test_timeout_without_taskdir_requeues_and_releases(self):
        os.environ["DISPATCH_DIR"] = str(self.dir / "dd")
        (self.dir / "dd" / "tasks").mkdir(parents=True)

        def boom(*a, **k):
            raise subprocess.TimeoutExpired(["devin-dispatch"], 120)
        kd.sh = boom
        out = kd.start_pending(self.card_path)
        self.assertIn("crashed", out)
        a = _read_card(self.card_path)["action"]
        self.assertEqual(a["status"], "queued")   # auto-retry under cap
        self.assertEqual(_read_card(self.card_path)["column"], "backlog")
        self.assertIn("crashed", a.get("last_failure") or "")
        self.assertEqual(self.releases, [(self.cid, False)])

    def test_timeout_with_taskdir_recovers_task_id(self):
        """cmd_start died after mkdir: prompt.txt still names the card
        — recover the id and stamp running instead of double-launching
        next pass."""
        troot = self.dir / "dd" / "tasks" / "20261215-010203-race"
        troot.mkdir(parents=True)
        (troot / "prompt.txt").write_text(
            f"rails: kanban card '{self.cid}'\nTask: x\n")
        os.environ["DISPATCH_DIR"] = str(self.dir / "dd")

        def boom(*a, **k):
            raise subprocess.TimeoutExpired(["devin-dispatch"], 120)
        kd.sh = boom
        out = kd.start_pending(self.card_path)
        self.assertIn("dispatched 20261215-010203-race", out)
        a = _read_card(self.card_path)["action"]
        self.assertEqual(a["status"], "running")
        self.assertEqual(a["task_id"], "20261215-010203-race")
        self.assertEqual(self.releases, [])  # lease kept — session live

    def test_meta_json_also_recovers(self):
        troot = self.dir / "dd" / "tasks" / "20261215-040506-race"
        troot.mkdir(parents=True)
        (troot / "meta.json").write_text(
            '{"card": "%s", "repo": "chaba"}' % self.cid)
        os.environ["DISPATCH_DIR"] = str(self.dir / "dd")

        def boom(*a, **k):
            raise subprocess.TimeoutExpired(["devin-dispatch"], 120)
        kd.sh = boom
        out = kd.start_pending(self.card_path)
        self.assertIn("20261215-040506-race", out)

    def test_rc0_empty_stdout_fails_cleanly(self):
        os.environ["DISPATCH_DIR"] = str(self.dir / "dd-empty")
        (self.dir / "dd-empty" / "tasks").mkdir(parents=True)
        kd.sh = lambda *a, **k: self._result(rc=0, stdout="  \n")
        out = kd.start_pending(self.card_path)  # used to IndexError
        self.assertEqual(out, "dispatch failed")
        a = _read_card(self.card_path)["action"]
        self.assertEqual(a["status"], "queued")
        self.assertIn("empty output", a.get("result") or "")
        self.assertEqual(self.releases, [(self.cid, False)])

    def test_rc_nonzero_still_fails_and_releases(self):
        os.environ["DISPATCH_DIR"] = str(self.dir / "dd-rc")
        (self.dir / "dd-rc" / "tasks").mkdir(parents=True)
        kd.sh = lambda *a, **k: self._result(
            rc=1, stdout="", stderr="worktree failed")
        out = kd.start_pending(self.card_path)
        self.assertEqual(out, "dispatch failed")
        a = _read_card(self.card_path)["action"]
        self.assertEqual(a["status"], "queued")
        self.assertEqual(self.releases, [(self.cid, False)])

    def test_stale_taskdir_does_not_match(self):
        """A task dir from an EARLIER attempt (old mtime) must not be
        recovered — only dirs touched by this launch count."""
        troot = self.dir / "dd" / "tasks" / "20200101-000000-old"
        troot.mkdir(parents=True)
        p = troot / "prompt.txt"
        p.write_text(f"kanban card '{self.cid}'\n")
        old = time.time() - 7200
        os.utime(p, (old, old))
        os.utime(troot, (old, old))
        os.environ["DISPATCH_DIR"] = str(self.dir / "dd")

        def boom(*a, **k):
            raise subprocess.TimeoutExpired(["devin-dispatch"], 120)
        kd.sh = boom
        out = kd.start_pending(self.card_path)
        self.assertIn("crashed", out)
        a = _read_card(self.card_path)["action"]
        self.assertEqual(a["status"], "queued")


class MergePendingOwnershipTest(unittest.TestCase):
    """S4 — merge write-back only lands on the done+merge_pending
    state this pass set."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.card_path = self.dir / "merge-card.yml"
        self.cid = "merge-card-" + str(os.getpid())
        _write_card(self.card_path, {
            "id": self.cid, "column": "review", "comms": [],
            "action": {"type": "dispatch", "status": "done",
                       "merge_pending": True, "attempts": 1,
                       "task_id": "t-1", "runner": kd.HOST,
                       "repo": "chaba"}})
        self._saved = (kd.LOCK, kd.dr.close_out, kd.dr.gc_session,
                       kd.dr.unit_exit_evidence, kd.session_probe,
                       kd.dr.close_out_notes)
        kd.LOCK = self.dir / "board.lock"
        kd.dr.close_out = lambda card: {
            "merged": True, "session": {"task_id": "t-1"}}
        kd.dr.gc_session = lambda res: []
        kd.dr.unit_exit_evidence = lambda tid: (True, "exit=0")
        kd.session_probe = lambda card: {}
        kd.dr.close_out_notes = lambda res: []

    def tearDown(self):
        (kd.LOCK, kd.dr.close_out, kd.dr.gc_session,
         kd.dr.unit_exit_evidence, kd.session_probe,
         kd.dr.close_out_notes) = self._saved
        self._tmp.cleanup()

    def test_happy_path_stamps_verified(self):
        out = kd.merge_pending_one(self.card_path)
        self.assertEqual(out, "merged")
        a = _read_card(self.card_path)["action"]
        self.assertIs(a.get("verified"), True)
        self.assertNotIn("merge_pending", a)
        self.assertEqual(a["status"], "done")

    def test_mid_merge_retry_not_overwritten(self):
        """do=retry lands during close_out: status queued +
        merge_pending cleared — the stale write-back must bail."""
        def fake_close_out(card):
            c = _read_card(self.card_path)
            c["action"]["status"] = "queued"
            c["action"].pop("merge_pending", None)
            c["action"].pop("runner", None)
            _write_card(self.card_path, c)
            return {"merged": True, "session": {"task_id": "t-1"}}
        kd.dr.close_out = fake_close_out
        out = kd.merge_pending_one(self.card_path)
        self.assertIn("claim moved on", out)
        a = _read_card(self.card_path)["action"]
        self.assertEqual(a["status"], "queued")
        self.assertNotIn("verified", a)

    def test_merge_pending_cleared_by_other_owner_bails(self):
        """merge-sweep stamped/cleared merge_pending mid-close_out —
        our write-back must not double-stamp."""
        def fake_close_out(card):
            c = _read_card(self.card_path)
            c["action"].pop("merge_pending", None)
            c["action"]["verified"] = True   # sweep's stamp
            _write_card(self.card_path, c)
            return {"merged": False, "error": "push race"}
        kd.dr.close_out = fake_close_out
        out = kd.merge_pending_one(self.card_path)
        self.assertIn("claim moved on", out)
        a = _read_card(self.card_path)["action"]
        self.assertEqual(a.get("verified"), True)  # sweep's, untouched
        self.assertEqual(a["status"], "done")


class StarvationQueuedAtTest(unittest.TestCase):
    """S5 — starvation tier measures queue-entry age, immune to the
    defer-note/comms `updated` churn."""

    def _card(self, cid, updated_h, queued_at=None, priority="low"):
        c = {"id": cid, "priority": priority,
             "updated": (time.strftime(
                 "%Y-%m-%d %H:%M",
                 time.localtime(time.time() - updated_h * 3600)))}
        a = {"type": "dispatch", "status": "queued"}
        if queued_at is not None:
            a["queued_at"] = int(time.time() - queued_at * 3600)
        c["action"] = a
        return c

    def test_queued_at_survives_updated_bump(self):
        """The bug: a chronically-deferred card's `updated` is fresh
        (defer notes write every pass) but it queued 13h ago — it must
        still take the starvation tier."""
        deferred = self._card("deferred", updated_h=0.05, queued_at=13)
        fresh_high = self._card("fresh-high", updated_h=0.05,
                                priority="high")
        order = [c["id"] for c in dr.sort_claimable(
            [fresh_high, deferred], starve_hours=12)]
        self.assertEqual(order, ["deferred", "fresh-high"])

    def test_fresh_queue_entry_does_not_starve(self):
        """Old `updated` but just re-queued: queue age is what counts —
        a card queued an hour ago is NOT starving even if the card
        file is ancient."""
        old_but_fresh = self._card("old-fresh", updated_h=30,
                                   queued_at=1)
        fresh_high = self._card("fresh-high", updated_h=0.05,
                                priority="high")
        order = [c["id"] for c in dr.sort_claimable(
            [old_but_fresh, fresh_high], starve_hours=12)]
        self.assertEqual(order, ["fresh-high", "old-fresh"])

    def test_missing_queued_at_falls_back_to_updated(self):
        """Pre-stamp cards keep the old behavior."""
        old = self._card("old-no-stamp", updated_h=13)
        fresh_high = self._card("fresh-high", updated_h=0.05,
                                priority="high")
        order = [c["id"] for c in dr.sort_claimable(
            [fresh_high, old], starve_hours=12)]
        self.assertEqual(order, ["old-no-stamp", "fresh-high"])

    def test_stamp_queued_sets_epoch(self):
        a = {"status": "queued"}
        before = int(time.time())
        dr.stamp_queued(a)
        self.assertGreaterEqual(a["queued_at"], before)
        self.assertLessEqual(a["queued_at"], int(time.time()) + 1)


class RunMutexTest(unittest.TestCase):
    """S10 — whole-pass mutex."""

    def test_second_pass_exits(self):
        with tempfile.TemporaryDirectory() as td:
            with unittest.mock.patch.object(kd, "RUN_LOCK",
                                            Path(td) / "run.lock"):
                first = kd._run_mutex()
                self.assertIsNotNone(first)
                try:
                    self.assertIsNone(kd._run_mutex())
                finally:
                    first.close()
                # released -> next pass acquires
                second = kd._run_mutex()
                self.assertIsNotNone(second)
                second.close()


class RequeueStampsQueuedAtTest(unittest.TestCase):
    """Every status->queued writer in the claim cycle stamps
    action.queued_at (S5 coverage beyond the sort key)."""

    def test_fail_or_requeue_stamps(self):
        card = {"id": "q1", "column": "doing", "comms": [],
                "action": {"status": "running", "attempts": 1,
                           "runner": "x", "task_id": "t"},
                "claim": {"session": "t"}}
        kd._fail_or_requeue(card, "died")
        self.assertEqual(card["action"]["status"], "queued")
        self.assertIsInstance(card["action"].get("queued_at"), int)

    def test_lane_defer_revert_stamps(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "c.yml"
            _write_card(p, {"id": "q2", "column": "doing", "comms": [],
                            "action": {"status": "starting",
                                       "runner": kd.HOST,
                                       "attempts": 1}})
            with unittest.mock.patch.object(kd, "LOCK",
                                            Path(td) / "l"), \
                 unittest.mock.patch.object(kd, "_defer_note",
                                            lambda *a, **k: False):
                kd._lane_defer_revert(p, "q2", "gate")
            a = _read_card(p)["action"]
            self.assertEqual(a["status"], "queued")
            self.assertIsInstance(a.get("queued_at"), int)


class LaneClassificationPersistTest(unittest.TestCase):
    """S7 — the JEV_LANE classification stamp persists under the card
    flock on a fresh re-read; the lock-free card start_pending loaded
    must never be save_card()'d directly."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.card_path = self.dir / "lane-card.yml"
        _write_card(self.card_path, {
            "id": "lane-card", "column": "doing", "comms": [],
            "action": {"type": "dispatch", "status": "starting",
                       "runner": kd.HOST, "attempts": 1,
                       "repo": "chaba"}})

    def tearDown(self):
        self._tmp.cleanup()

    def test_persists_lane_source_model(self):
        with unittest.mock.patch.object(kd, "LOCK", self.dir / "l"):
            out = kd._persist_lane_classification(
                self.card_path, "free_lane", "kw:ops", "model-x")
        self.assertIn("persisted", out)
        a = _read_card(self.card_path)["action"]
        self.assertEqual(a["lane"], "free_lane")
        self.assertEqual(a["lane_source"], "kw")
        self.assertEqual(a["model"], "model-x")

    def test_existing_lane_wins(self):
        """A lane pinned during the unlocked window (board-api write)
        is seen by the fresh re-read — the classification must not
        stomp it."""
        c = _read_card(self.card_path)
        c["action"]["lane"] = "paid_frontier"
        _write_card(self.card_path, c)
        with unittest.mock.patch.object(kd, "LOCK", self.dir / "l"):
            out = kd._persist_lane_classification(
                self.card_path, "free_lane", "kw:ops", "model-x")
        self.assertIn("not persisted", out)
        a = _read_card(self.card_path)["action"]
        self.assertEqual(a["lane"], "paid_frontier")
        self.assertNotIn("model", a)

    def test_no_pick_leaves_model_unset(self):
        with unittest.mock.patch.object(kd, "LOCK", self.dir / "l"):
            kd._persist_lane_classification(
                self.card_path, "free_lane", "claim", None)
        a = _read_card(self.card_path)["action"]
        self.assertEqual(a["lane"], "free_lane")
        self.assertEqual(a["lane_source"], "claim")
        self.assertNotIn("model", a)


class PushProbeLockedTest(unittest.TestCase):
    """S9 — no `git push --dry-run` probe inside the card flock: a
    cache miss defers the claim instead of probing under the lock."""

    def setUp(self):
        self._saved = (kd.PUSH_GUARD, kd.MY_LABELS)
        kd.PUSH_GUARD = True
        kd.MY_LABELS = set()
        kd._PUSH_PROBE_CACHE.clear()
        self._probe_calls = []
        self._saved_probe = dr.push_probe
        dr.push_probe = lambda repo: (
            self._probe_calls.append(repo), {"pushable": True})[1]

    def tearDown(self):
        kd.PUSH_GUARD, kd.MY_LABELS = self._saved
        kd._PUSH_PROBE_CACHE.clear()
        dr.push_probe = self._saved_probe

    def test_cache_miss_returns_none_without_probe(self):
        self.assertIsNone(kd.push_capable_locked("chaba"))
        self.assertEqual(self._probe_calls, [])

    def test_cache_only_maps_miss_to_unproven_true(self):
        self.assertTrue(kd._push_probe_cache_only("chaba"))
        self.assertEqual(self._probe_calls, [])

    def test_stale_entry_is_a_miss(self):
        kd._PUSH_PROBE_CACHE["chaba"] = (time.time() - 400, True)
        self.assertIsNone(kd.push_capable_locked("chaba"))
        self.assertEqual(self._probe_calls, [])

    def test_fresh_cache_hit_returns_verdict(self):
        kd._PUSH_PROBE_CACHE["chaba"] = (time.time(), False)
        self.assertFalse(kd.push_capable_locked("chaba"))
        self.assertFalse(kd._push_probe_cache_only("chaba"))
        self.assertEqual(self._probe_calls, [])

    def test_declared_label_fast_path(self):
        kd.MY_LABELS = {"push:chaba"}
        self.assertTrue(kd.push_capable_locked("chaba"))
        self.assertEqual(self._probe_calls, [])

    def test_guard_off_always_true(self):
        kd.PUSH_GUARD = False
        self.assertTrue(kd.push_capable_locked("chaba"))
        self.assertEqual(self._probe_calls, [])

    def test_unlocked_push_capable_still_probes_and_caches(self):
        """Outside the flock the live probe remains the ground truth —
        the phase-A0 prescan relies on it to warm the cache."""
        self.assertTrue(kd.push_capable("chaba"))
        self.assertEqual(self._probe_calls, ["chaba"])
        # second call is a cache hit — no second probe
        self.assertTrue(kd.push_capable("chaba"))
        self.assertEqual(self._probe_calls, ["chaba"])
        # and the warmed entry now serves the locked variant
        self.assertTrue(kd.push_capable_locked("chaba"))


if __name__ == "__main__":
    unittest.main()
