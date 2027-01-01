"""Audit 2026-12-15 S3+S6 (card board-api-claim-enforcement-gaps):

  S3  do_action(hold) on a card with a live claim (running/starting/
      claimed) used to set status=idle + column=backlog — the card
      dropped out of load_dispatch_cards so finish_one never saw the
      still-running devin-task unit again, do_finish refused
      (status!=running), and the session finished into a worktree
      nobody closed out. Hold now refuses with a comms note.

  S6  do_claim only enforced status/human-lane/envelope/cap/host-pin —
      a buggy or stale runner could claim a blocked_by-held,
      wrong-host, or fleet-unclaimable card first-wins and lock out
      the honest hosts. do_claim now replicates the gates kanban-
      dispatch's claim loop and runner-agent._claimable apply:
      column in (backlog,doing), runner/target_host pins, action.
      labels+types vs the claiming host's declared fleet surface,
      blocked_by release, and dr.unsatisfiable_reasons fleet-wide.

Also covers the _blocker_released restoration: the S10 dedup
(060c372) removed BOTH copies, leaving kanban-dispatch calling an
undefined name — any queued blocked_by card would NameError the
claim pass. The predicate now lives in dispatch_repos.blocker_released.
"""

from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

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


api = _load("claim_gates_api", "board-api.py")
kd = _load("claim_gates_kd", "kanban-dispatch.py")

FLEET_YML = """\
dispatch:
  rules:
    runner_fleet: "tony-dell: cap 3 labels desktop,cpu,push:chaba \
(dispatch+script); tony-omen: cap 3 labels gpu,desktop,cpu \
(dispatch+container+script); mn01: cap 1 labels low-mem,edge,small \
(dispatch+container+script); idc02: cap 3 labels ssd,cpu,push:chaba \
(dispatch+script); tony-macbook: cap 2 labels macbook,local-8c, \
always-home (script)"
"""


def _queued(cid: str, column: str = "backlog", **fields) -> dict:
    card_fields = {"blocked_by": fields.pop("blocked_by", None)}
    card_fields = {k: v for k, v in card_fields.items() if v is not None}
    a = {"type": "dispatch", "status": "queued"}
    a.update(fields)
    return {"id": cid, "column": column, "comms": [],
            **card_fields, "action": a}


class HoldLiveClaimTest(unittest.TestCase):
    """S3 — hold refuses while a claim is live."""

    def _running(self, status="running"):
        return {"id": "hold-card", "column": "doing", "comms": [],
                "action": {"type": "dispatch", "status": status,
                           "runner": "idc02", "task_id": "t-1"}}

    def test_hold_refuses_running(self):
        c = self._running()
        msg = api.do_action(c, "hold", "tony")
        self.assertIn("hold refused", msg)
        self.assertIn("running", msg)
        # nothing moved — the live claim still owns the card
        self.assertEqual(c["action"]["status"], "running")
        self.assertEqual(c["column"], "doing")
        self.assertTrue(any("hold refused" in m["text"]
                            for m in c["comms"]))

    def test_hold_refuses_starting_and_claimed(self):
        for st in ("starting", "claimed"):
            c = self._running(status=st)
            msg = api.do_action(c, "hold", "tony")
            self.assertIn("hold refused", msg, st)
            self.assertEqual(c["action"]["status"], st)

    def test_hold_still_works_on_dead_claims(self):
        for st in ("queued", "idle", "failed", "held"):
            c = {"id": f"hold-{st}", "column": "doing", "comms": [],
                 "action": {"type": "dispatch", "status": st}}
            msg = api.do_action(c, "hold", "tony")
            self.assertEqual(msg, "back to backlog", st)
            self.assertEqual(c["action"]["status"], "idle")
            self.assertEqual(c["column"], "backlog")


class ClaimColumnScopeTest(unittest.TestCase):
    """S6 — the claim queue is column-scoped (backlog,doing)."""

    def test_off_queue_columns_refused(self):
        for col in ("review", "done", "lab"):
            c = _queued(f"col-{col}", column=col)
            with self.assertRaises(ValueError) as ctx:
                api.do_claim(c, {"host": "tony-dell"})
            self.assertIn("off the claim queue", str(ctx.exception))
            self.assertEqual(c["action"]["status"], "queued")

    def test_missing_column_refused(self):
        c = {"id": "col-none", "comms": [],
             "action": {"type": "dispatch", "status": "queued"}}
        with self.assertRaises(ValueError) as ctx:
            api.do_claim(c, {"host": "tony-dell"})
        self.assertIn("off the claim queue", str(ctx.exception))

    def test_doing_column_claimable(self):
        c = _queued("col-doing", column="doing")
        self.assertEqual(api.do_claim(c, {"host": "tony-dell"}),
                         "claimed")
        self.assertEqual(c["column"], "doing")


class ClaimBlockedByTest(unittest.TestCase):
    """S6 — blocked_by gate at the atomic door."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self._old = api.CARD_DIR
        api.CARD_DIR = self.dir

    def tearDown(self):
        api.CARD_DIR = self._old
        self._tmp.cleanup()

    def _blocker(self, cid, column="doing", status="running",
                 verified=None):
        a = {"type": "dispatch", "status": status}
        if verified is not None:
            a["verified"] = verified
        card = {"id": cid, "column": column, "action": a}
        (self.dir / f"{cid}.yml").write_text(
            yaml.safe_dump(card, sort_keys=False))
        return card

    def test_unreleased_blocker_refuses(self):
        self._blocker("blk-live", status="running")
        c = _queued("dep", blocked_by="blk-live")
        with self.assertRaises(ValueError) as ctx:
            api.do_claim(c, {"host": "tony-dell"})
        self.assertIn("blocked_by blk-live", str(ctx.exception))
        self.assertEqual(c["action"]["status"], "queued")

    def test_done_blocker_releases(self):
        self._blocker("blk-done", column="done", status="done",
                      verified=True)
        c = _queued("dep", blocked_by="blk-done")
        self.assertEqual(api.do_claim(c, {"host": "tony-dell"}),
                         "claimed")

    def test_failed_merge_blocker_holds(self):
        # dependents need the blocker's code on origin — a done card
        # whose merge verified False keeps holding
        self._blocker("blk-badmerge", column="review", status="done",
                      verified=False)
        c = _queued("dep", blocked_by="blk-badmerge")
        with self.assertRaises(ValueError) as ctx:
            api.do_claim(c, {"host": "tony-dell"})
        self.assertIn("not released", str(ctx.exception))

    def test_missing_blocker_releases(self):
        # KNB-2104: a dangling ref releases — dead config, not a gate
        c = _queued("dep", blocked_by="ghost-blocker")
        self.assertEqual(api.do_claim(c, {"host": "tony-dell"}),
                         "claimed")

    def test_blocker_filename_id_drift_resolves(self):
        # id:/filename drift — the ref resolves through the id scan,
        # same as card_path's fallback (live cards only)
        p = self.dir / "odd-name.yml"
        p.write_text(yaml.safe_dump(
            {"id": "blk-drift", "column": "doing",
             "action": {"status": "running"}}, sort_keys=False))
        c = _queued("dep", blocked_by="blk-drift")
        with self.assertRaises(ValueError):
            api.do_claim(c, {"host": "tony-dell"})

    def test_list_blocked_by_releases_like_runners(self):
        # runner-agent str() lookup misses non-scalar refs -> released;
        # the door must not diverge
        c = _queued("dep", blocked_by=["a", "b"])
        self.assertEqual(api.do_claim(c, {"host": "tony-dell"}),
                         "claimed")


class ClaimHostContractTest(unittest.TestCase):
    """S6 — per-host pins: runner, target_host, labels, served types."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._ssot = Path(self._tmp.name) / "ssot.kanban.yml"
        self._ssot.write_text(FLEET_YML)
        self._env = patch.dict(
            os.environ, {"KANBAN_SSOT": str(self._ssot)})
        self._env.start()

    def tearDown(self):
        self._env.stop()
        self._tmp.cleanup()

    def test_target_host_mismatch_refuses(self):
        c = _queued("th", target_host="mn01")
        with self.assertRaises(ValueError) as ctx:
            api.do_claim(c, {"host": "tony-dell"})
        self.assertIn("target_host=mn01", str(ctx.exception))
        self.assertEqual(c["action"]["status"], "queued")

    def test_target_host_match_claims(self):
        c = _queued("th", target_host="tony-dell")
        self.assertEqual(api.do_claim(c, {"host": "tony-dell"}),
                         "claimed")

    def test_foreign_runner_pin_refuses(self):
        c = _queued("rp", runner="mn01")
        with self.assertRaises(ValueError) as ctx:
            api.do_claim(c, {"host": "tony-dell"})
        self.assertIn("claimed on mn01", str(ctx.exception))

    def test_same_runner_pin_claims(self):
        c = _queued("rp", runner="tony-dell")
        self.assertEqual(api.do_claim(c, {"host": "tony-dell"}),
                         "claimed")

    def test_labels_host_lacks_refuses(self):
        # gpu is declared only on tony-omen — tony-dell can't claim it
        c = _queued("lab", labels=["gpu"])
        with self.assertRaises(ValueError) as ctx:
            api.do_claim(c, {"host": "tony-dell"})
        self.assertIn("lacks labels", str(ctx.exception))
        self.assertIn("gpu", str(ctx.exception))

    def test_labels_host_has_claims(self):
        c = _queued("lab", labels=["gpu"])
        self.assertEqual(api.do_claim(c, {"host": "tony-omen"}),
                         "claimed")

    def test_labels_no_declared_runner_refuses_everyone(self):
        # 'quantum' is on no host's declared labels — the per-host
        # label gate refuses each claimant before the fleet-wide
        # unsatisfiable check even runs
        c = _queued("lab", labels=["quantum"])
        for host in ("tony-dell", "tony-omen", "mn01"):
            with self.assertRaises(ValueError) as ctx:
                api.do_claim(c, {"host": host})
            self.assertIn("lacks labels", str(ctx.exception))
            self.assertIn("quantum", str(ctx.exception))

    def test_undeclared_host_labeled_refuses(self):
        c = _queued("lab", labels=["ssd"])
        with self.assertRaises(ValueError) as ctx:
            api.do_claim(c, {"host": "ghost-host"})
        self.assertIn("not in the declared runner fleet",
                      str(ctx.exception))

    def test_undeclared_host_unlabeled_claims(self):
        c = _queued("open")
        self.assertEqual(api.do_claim(c, {"host": "ghost-host"}),
                         "claimed")

    def test_served_type_gate(self):
        # tony-macbook declares script-only — a dispatch card is not
        # its claim even though it is in the fleet
        c = _queued("typ")
        with self.assertRaises(ValueError) as ctx:
            api.do_claim(c, {"host": "tony-macbook"})
        self.assertIn("not dispatch", str(ctx.exception))

    def test_canon_host_forms_match(self):
        # pins compare canonically — tony_omen == tony-omen
        c = _queued("canon", target_host="tony_omen")
        self.assertEqual(api.do_claim(c, {"host": "tony-omen"}),
                         "claimed")

    def test_soft_pin_overflows_to_foreign_host(self):
        # fleet-soft-host-pin: pin_soft stamps convenience pins — any
        # capable host may claim when the pin host can't serve
        c = _queued("soft", target_host="mn01", pin_soft=True)
        self.assertEqual(api.do_claim(c, {"host": "tony-dell"}),
                         "claimed")

    def test_soft_pin_still_serves_pinned_host(self):
        c = _queued("soft2", target_host="mn01", pin_soft=True)
        self.assertEqual(api.do_claim(c, {"host": "mn01"}),
                         "claimed")

    def test_soft_pin_with_envelope_stays_absolute(self):
        # lane_envelope pool membership is a contract, not preference
        c = _queued("softenv", target_host="mn01", pin_soft=True,
                    lane_envelope={"profile": "ops-readonly"})
        with self.assertRaises(ValueError) as ctx:
            api.do_claim(c, {"host": "tony-dell"})
        self.assertIn("target_host=mn01", str(ctx.exception))

    def test_unstamped_pin_stays_absolute(self):
        c = _queued("hard", target_host="mn01")
        with self.assertRaises(ValueError) as ctx:
            api.do_claim(c, {"host": "tony-dell"})
        self.assertIn("target_host=mn01", str(ctx.exception))


DENY_YML = FLEET_YML + """\
    runner_claim_deny:
      kk-mac: stale runner-agent test deny
"""


class ClaimDenyTest(unittest.TestCase):
    """runner_claim_deny — host-level claim refusal enforced at the
    atomic /claim door (card kk-mac-stale-runner-agent-claims-lane-
    en-d2762d: kk-mac's stale launchd runner crash-claims opencode
    cards; no remote fix path, so the board refuses it)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._ssot = Path(self._tmp.name) / "ssot.kanban.yml"
        self._ssot.write_text(DENY_YML)
        self._env = patch.dict(
            os.environ, {"KANBAN_SSOT": str(self._ssot)})
        self._env.start()

    def tearDown(self):
        self._env.stop()
        self._tmp.cleanup()

    def test_denied_host_refuses_every_card(self):
        for cid in ("plain", "staged"):
            c = _queued(cid)
            if cid == "staged":
                c["action"]["lane_envelope"] = {"stage": "S1"}
            with self.assertRaises(ValueError) as ctx:
                api.do_claim(c, {"host": "kk-mac"})
            self.assertIn("claim-denied", str(ctx.exception))
            self.assertIn("stale runner-agent test deny",
                          str(ctx.exception))
            self.assertEqual(c["action"]["status"], "queued")

    def test_denied_host_canon_forms(self):
        # kk_mac == kk-mac — the deny keys canonicalize like pins
        c = _queued("canon")
        with self.assertRaises(ValueError):
            api.do_claim(c, {"host": "kk_mac"})

    def test_other_hosts_unaffected(self):
        c = _queued("open")
        self.assertEqual(api.do_claim(c, {"host": "tony-dell"}),
                         "claimed")

    def test_pin_toward_denied_host_still_refuses(self):
        # a card pinned AT the denied host can't be claimed by it —
        # and no other host can claim it either (target_host gate)
        c = _queued("pinned", target_host="kk-mac")
        with self.assertRaises(ValueError):
            api.do_claim(c, {"host": "kk-mac"})
        with self.assertRaises(ValueError):
            api.do_claim(c, {"host": "tony-dell"})

    def test_claim_denied_hosts_parser(self):
        self.assertEqual(
            dr.claim_denied_hosts(),
            {"kk_mac": "stale runner-agent test deny"})


class BlockerReleasedSharedTest(unittest.TestCase):
    """dr.blocker_released — the predicate all three claim gates share."""

    def test_predicate_matrix(self):
        self.assertTrue(dr.blocker_released(None))
        self.assertTrue(dr.blocker_released({}))
        self.assertTrue(dr.blocker_released({"column": "done"}))
        self.assertTrue(dr.blocker_released(
            {"column": "doing",
             "action": {"status": "done", "verified": True}}))
        self.assertTrue(dr.blocker_released(
            {"column": "doing", "action": {"status": "done"}}))
        self.assertFalse(dr.blocker_released(
            {"column": "doing",
             "action": {"status": "done", "verified": False}}))
        self.assertFalse(dr.blocker_released(
            {"column": "doing", "action": {"status": "running"}}))
        self.assertFalse(dr.blocker_released({"id": "b"}))

    def test_kanban_dispatch_blocker_released_restored(self):
        """Regression: the S10 dedup (060c372) removed BOTH copies of
        _blocker_released — kanban-dispatch called an undefined name.
        Missing file releases; a live unfinished blocker holds."""
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            with patch.object(kd, "CARD_DIR", d):
                self.assertTrue(kd._blocker_released("ghost"))
                (d / "blk.yml").write_text(yaml.safe_dump(
                    {"id": "blk", "column": "doing",
                     "action": {"status": "running"}},
                    sort_keys=False))
                self.assertFalse(kd._blocker_released("blk"))
                (d / "blk.yml").write_text(yaml.safe_dump(
                    {"id": "blk", "column": "done",
                     "action": {"status": "done"}},
                    sort_keys=False))
                self.assertTrue(kd._blocker_released("blk"))


if __name__ == "__main__":
    unittest.main()
