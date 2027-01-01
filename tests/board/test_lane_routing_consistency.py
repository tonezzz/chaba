"""Tests for the lane-routing consistency fixes (card
lane-routing-consistency-fixes-stale-lan, OPS-2612 — the OPS-2601
miss):

  1. STALE ENVELOPE — /card-set edits to action.lane/action.executor
     drop action.lane_envelope (classifier output, not author intent —
     same provenance rule as lane_source) plus the fields staging
     wrote alongside it, while author-set pins survive.
  2. CLAIM-TIME CONSISTENCY — dr.lane_envelope_conflict /
     board-api do_claim / runner-agent claimable refuse a card whose
     staged envelope executor disagrees with its routing.
  3. DATA-LOCALITY ROUTING — spec 'Runs on: <host>'/'host: <host>'
     pins action.target_host at queue time; classify_lane vetoes
     free_lane when the spec names host-local repo data or pins a
     host the staged opencode window can't serve.

No network, no git — jevos is stubbed where classification falls
through to it.
"""

from __future__ import annotations

import importlib.util
import os
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

os.environ["BOARD_API_COMMIT"] = "0"  # tmp card dirs aren't repo files

REPO = Path(__file__).resolve().parents[2]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(
        name.replace("-", "_"),
        REPO / "scripts" / "board" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _card(**action_kw):
    a = {"type": "dispatch", "status": "queued", "repo": "chaba"}
    a.update(action_kw)
    return {"id": "lr-card", "title": "lane routing test",
            "spec": "do a thing", "column": "backlog", "action": a}


ENV = {"id": "lr-card", "executor": "opencode", "profile": "ops-readonly",
       "task_class": "report", "stage": "S3", "target_host": "idc02",
       "artifact": {"path": "evals/opencode-lane/out/lr-card.json"}}


class DrDataLocalityTest(unittest.TestCase):
    """dr.spec_host_pin / spec_data_local / free_lane_blocked /
    lane_envelope_conflict — the shared routing primitives."""

    @classmethod
    def setUpClass(cls):
        cls.dr = _load("dispatch_repos")

    def test_spec_host_pin_runs_on(self):
        for spec in ("Runs on: tony-dell — the data lives there",
                     "runs on tony_dell",
                     "host: idc02"):
            pin = self.dr.spec_host_pin({"spec": spec})
            self.assertTrue(pin, spec)
        self.assertEqual(
            self.dr.spec_host_pin({"spec": "Runs on: tony-dell"}),
            "tony-dell")
        self.assertEqual(
            self.dr.spec_host_pin({"spec": "host: idc02"}), "idc02")

    def test_spec_host_pin_ignores_non_hosts_and_field_names(self):
        for spec in ("the host: a generic machine",
                     "target_host: idc02 in the action block",
                     "subject_host: tony-dell",
                     "no host mention at all"):
            self.assertEqual(self.dr.spec_host_pin({"spec": spec}), "",
                             spec)

    def test_pin_is_soft_stamp_semantics(self):
        # fleet-soft-host-pin: only the queue-time stamp on a
        # spec-derived pin with no lane_envelope is soft
        soft = {"action": {"target_host": "idc02", "pin_soft": True}}
        self.assertTrue(self.dr.pin_is_soft(soft))
        for bad in (
            {"action": {"target_host": "idc02"}},                    # unstamped
            {"action": {"target_host": "idc02", "pin_soft": False}},
            {"action": {"pin_soft": True}},                          # no pin
            {"action": {"target_host": "idc02", "pin_soft": True,
                        "lane_envelope": {"profile": "p"}}},         # contract
        ):
            self.assertFalse(self.dr.pin_is_soft(bad), bad)

    def test_spec_data_local_surfaces(self):
        for spec in ("evaluate set_pit_stocks.py over experiments/ "
                     "gold-thb-usd-causality/data",
                     "run the PIT stock panel backtest",
                     "score the point-in-time panel"):
            self.assertTrue(self.dr.spec_data_local({"spec": spec}), spec)
        self.assertFalse(self.dr.spec_data_local(
            {"spec": "write a summary report of the queue"}))

    def test_free_lane_blocked_reasons(self):
        # 'macbook' is a fleet host outside the staged lane pool —
        # tony-dell joined the pool 2026-12-29 so it can no longer
        # serve as the foreign-pin example
        self.assertEqual(self.dr.free_lane_blocked(
            {"spec": "Runs on: macbook eval the panel"}),
            "host-pin:macbook")
        self.assertEqual(self.dr.free_lane_blocked(
            {"spec": "evaluate set_pit_stocks.py on experiments/ data"}),
            "data-local")
        # idc02 IS the staged lane host — no host-pin veto (a
        # data-local spec still vetoes on its own)
        self.assertEqual(self.dr.free_lane_blocked(
            {"spec": "Runs on: idc02 write a report"}), "")
        self.assertEqual(self.dr.free_lane_blocked(
            {"spec": "write a report"}), "")

    def test_lane_envelope_conflict(self):
        f = self.dr.lane_envelope_conflict
        # the OPS-2601 shape: executor=devin + stale opencode envelope
        self.assertIn("routing conflict", f(
            _card(executor="devin", lane="free_lane",
                  lane_envelope=dict(ENV))))
        # consistent pairs pass
        self.assertEqual(f(_card(executor="opencode", lane="free_lane",
                                 lane_envelope=dict(ENV))), "")
        self.assertEqual(f(_card(executor="devin",
                                 lane_envelope=dict(ENV))),
                         "routing conflict, needs requeue: "
                         "lane_envelope.executor=opencode vs "
                         "action.executor=devin")
        # unset executor resolves through the lane tables
        self.assertEqual(f(_card(lane="free_lane",
                                 lane_envelope=dict(ENV))), "")
        self.assertIn("routing conflict", f(
            _card(lane="devin", lane_envelope=dict(ENV))))
        # no envelope -> never a conflict
        self.assertEqual(f(_card(executor="devin")), "")
        # envelope without an executor key is opencode-bound by
        # definition (kanban-free-lane-routing-contract)
        self.assertIn("routing conflict", f(
            _card(executor="devin", lane_envelope={"id": "e"})))


class ClassifyDataLocalityTest(unittest.TestCase):
    """classify_lane must not let free_lane win OPS-2601-class cards —
    evals needing host-local data route to devin on FIRST queue, no
    manual /card-set."""

    @classmethod
    def setUpClass(cls):
        cls.dr = _load("dispatch_repos")
        cls.ra = _load("runner-agent")

    def setUp(self):
        self._p = patch("urllib.request.urlopen",
                        side_effect=OSError("jevos stubbed"))
        self._p.start()
        self.addCleanup(self._p.stop)

    def test_ops2601_class_card_routes_devin(self):
        """The acceptance case: a SET daily-gainer eval needing the
        tony-dell PIT stock panel. 'evaluate' is a free_lane keyword —
        without the veto this classified free_lane -> opencode/idc02
        ops-readonly and needed a manual executor=devin card-set."""
        card = {"id": "ops2601-like", "column": "backlog",
                "title": "SET daily-gainer eval",
                "spec": "evaluate the SET daily-gainer screen against "
                        "the PIT stock panel. Runs on: tony-dell — the "
                        "point-in-time data lives in "
                        "experiments/gold-thb-usd-causality/data on "
                        "that host only.",
                "action": {"type": "dispatch"}}
        lane, src, conf = self.dr.classify_lane(card, with_detail=True)
        self.assertEqual(lane, "devin")
        # vendored runner-agent classifier agrees (lockstep)
        self.assertEqual(self.ra.classify_lane(card), "devin")

    def test_data_local_without_host_pin_routes_devin(self):
        card = {"id": "dl", "title": "evaluate set_pit_stocks.py",
                "spec": "run the backtest over experiments/ data and "
                        "report the hit rate",
                "action": {"type": "dispatch"}}
        self.assertEqual(self.dr.classify_lane(card), "devin")
        self.assertEqual(self.ra.classify_lane(card), "devin")

    def test_free_lane_still_wins_on_idc02_pin(self):
        """'Runs on: idc02' names the staged lane host — free_lane
        stays eligible (the veto is host-mismatch + data-local, not
        any host mention)."""
        card = {"id": "fl", "title": "write the ops report",
                "spec": "Runs on: idc02 — produce the weekly ops "
                        "report artifact",
                "action": {"type": "dispatch"}}
        self.assertEqual(self.dr.classify_lane(card), "free_lane")

    def test_plain_free_lane_unchanged(self):
        card = {"id": "fl2", "title": "write the checklist",
                "spec": "draft the migration checklist doc",
                "action": {"type": "dispatch"}}
        self.assertEqual(self.dr.classify_lane(card), "free_lane")

    def test_explicit_lane_pin_beats_veto(self):
        card = {"id": "ex", "title": "evaluate set_pit_stocks.py",
                "spec": "Runs on: tony-dell",
                "action": {"type": "dispatch", "lane": "free_lane"}}
        self.assertEqual(self.dr.classify_lane(card), "free_lane")

    def test_jevos_free_lane_vetoed(self):
        """The veto covers the jevos fallback too — a data-local card
        JEV picks free_lane still resolves devin."""
        # spec avoids every devin keyword ("experiments/" would kw-hit)
        # so the kw loop reaches jevos, which picks free_lane — vetoed.
        card = {"id": "jv", "title": "ambiguous eval task",
                "spec": "evaluate set_pit_stocks coverage and report",
                "action": {"type": "dispatch"}}
        with patch.object(self.dr, "jevos_lane",
                          return_value={"choice": "free_lane",
                                        "confidence": 0.9}):
            self.assertEqual(self.dr.classify_lane(card), "devin")


class CardSetEnvelopeDropTest(unittest.TestCase):
    """Fix 1: /card-set lane|executor edits drop the stale envelope."""

    @classmethod
    def setUpClass(cls):
        cls.api = _load("board-api")

    def setUp(self):
        m = self.api
        self._saved = {k: getattr(m, k) for k in
                       ("valid_lanes",)}
        m.valid_lanes = lambda: {"free_lane", "paid_frontier",
                                 "devin", "codemod", "manual",
                                 "nlm_batch"}

    def tearDown(self):
        for k, v in self._saved.items():
            setattr(self.api, k, v)

    def _staged(self):
        return {"id": "cs", "comms": [], "tags": [],
                "action": {"type": "dispatch", "status": "queued",
                           "lane": "free_lane", "lane_source": "kw",
                           "executor": "opencode",
                           "agent_profile": "ops-readonly",
                           "task_class": "report",
                           "target_host": "idc02",
                           "artifact": ENV["artifact"]["path"],
                           "lane_envelope": dict(ENV)}}

    def test_executor_edit_drops_envelope_and_derived(self):
        card = self._staged()
        msg = self.api.do_card_set(
            card, {"set": {"executor": "devin"},
                   "reason": "needs host-local data"}, "devin")
        a = card["action"]
        self.assertEqual(a["executor"], "devin")
        self.assertNotIn("lane_envelope", a)
        # envelope-derived fields dropped (they equalled env values)
        self.assertNotIn("agent_profile", a)
        self.assertNotIn("task_class", a)
        self.assertNotIn("target_host", a)
        self.assertNotIn("artifact", a)
        self.assertIn("stale envelope dropped", msg)
        self.assertTrue(any("stale envelope" in c["text"]
                            for c in card["comms"]))

    def test_lane_edit_drops_envelope(self):
        # KNB-3541 / #611: a lane-only edit would leave executor=opencode
        # with no staged envelope — the unstaged-opencode guard refuses
        # the whole edit rather than half-applying the drop.
        card = self._staged()
        with self.assertRaises(ValueError) as ctx:
            self.api.do_card_set(
                card, {"set": {"lane": "devin"}, "reason": "reroute"},
                "devin")
        self.assertIn("lane_envelope", str(ctx.exception))
        self.assertIn("lane_envelope", card["action"])

    def test_lane_and_executor_edit_drops_envelope(self):
        card = self._staged()
        self.api.do_card_set(
            card, {"set": {"lane": "devin", "executor": "devin"},
                   "reason": "reroute"}, "devin")
        a = card["action"]
        self.assertEqual(a["lane"], "devin")
        self.assertEqual(a["executor"], "devin")
        self.assertNotIn("lane_envelope", a)
        self.assertNotIn("lane_source", a)

    def test_author_set_fields_survive(self):
        """A target_host the author pinned independently (differs from
        the envelope's) is not envelope-derived — it stays."""
        card = self._staged()
        card["action"]["target_host"] = "tony-dell"
        self.api.do_card_set(
            card, {"set": {"executor": "devin"}, "reason": "reroute"},
            "devin")
        self.assertEqual(card["action"]["target_host"], "tony-dell")
        self.assertNotIn("lane_envelope", card["action"])

    def test_non_routing_edit_keeps_envelope(self):
        card = self._staged()
        self.api.do_card_set(
            card, {"set": {"tags": {"add": ["ops"]}},
                   "reason": "tag it"}, "devin")
        self.assertIn("lane_envelope", card["action"])
        self.assertEqual(card["action"]["executor"], "opencode")


class ClaimConsistencyTest(unittest.TestCase):
    """Fix 2: claim paths refuse lane_envelope/executor mismatches."""

    @classmethod
    def setUpClass(cls):
        cls.api = _load("board-api")
        cls.runner = _load("runner-agent")

    def setUp(self):
        m = self.api
        self._saved_api = {k: getattr(m, k) for k in
                           ("queue_wait_reason", "comms_add")}
        m.queue_wait_reason = lambda c: ""
        m.comms_add = lambda card, frm, text: card.setdefault(
            "comms", []).append({"from": frm, "text": text})
        r = self.runner
        self._saved_r = {k: getattr(r, k) for k in
                         ("OPENCODE_LANES", "DISPATCH", "LABELS",
                          "HOST", "push_capable", "opencode_bin",
                          "shutil_which")}
        r.HOST = "testhost"
        r.LABELS = set()
        r.OPENCODE_LANES = True
        r.DISPATCH = "/bin/true"
        r.push_capable = lambda repo: True
        r.opencode_bin = lambda: "/x/opencode"
        r.shutil_which = lambda name: True

    def tearDown(self):
        for k, v in self._saved_api.items():
            setattr(self.api, k, v)
        for k, v in self._saved_r.items():
            setattr(self.runner, k, v)

    def test_do_claim_refuses_conflict_with_comms(self):
        card = _card(executor="devin", lane="free_lane",
                     lane_envelope=dict(ENV))
        card["comms"] = []
        with self.assertRaises(self.api.RoutingConflictError) as ctx:
            self.api.do_claim(card, {"host": "idc02"})
        self.assertIn("routing conflict", str(ctx.exception))
        # card stays queued — no claim mutation happened
        self.assertEqual(card["action"]["status"], "queued")
        self.assertNotIn("runner", card["action"])
        self.assertTrue(any("routing conflict" in c["text"]
                            for c in card["comms"]))

    def test_do_claim_consistent_envelope_claims(self):
        card = _card(executor="opencode", lane="free_lane",
                     lane_envelope=dict(ENV))
        card["comms"] = []
        out = self.api.do_claim(card, {"host": "idc02"})
        self.assertEqual(out, "claimed")
        self.assertEqual(card["action"]["status"], "running")

    def test_runner_claimable_holds_conflict(self):
        card = _card(executor="devin", lane="free_lane",
                     lane_envelope=dict(ENV))
        self.assertEqual(self.runner.claimable(card), "")
        r = self.runner.executor_defer_reason(card)
        self.assertIn("routing conflict", r)

    def test_runner_claimable_consistent_still_claims(self):
        card = _card(executor="opencode", lane="free_lane",
                     agent_profile="ops-readonly",
                     lane_envelope=dict(ENV))
        # envelope target_host pins idc02 — claimable on any pool
        # host whose lane admits it (KNB-2727: idc02 + con01)
        self.runner.HOST = "idc02"
        fake = MagicMock()
        fake.lane_gate.admit.return_value = {"admit": True,
                                             "reasons": []}
        # KNB-3781 contract probe calls ocp.load_profile — SystemExit is
        # the 'bad profile ref' path that bows the probe out (same stub
        # as test_executor_contract._no_profile, OPS-3809/#621).
        fake.load_profile.side_effect = SystemExit("profile load not stubbed")
        with patch.object(self.runner, "oc_profiles_module",
                          return_value=fake):
            self.assertEqual(self.runner.claimable(card), "dispatch")
            self.runner.HOST = "con01"
            self.assertEqual(self.runner.claimable(card), "dispatch")
            # a host outside the pool declines (kk-macbook is not a
            # staged pool member — tony-dell joined 2026-12-29)
            self.runner.HOST = "kk-macbook"
            self.assertEqual(self.runner.claimable(card), "")


class QueueHostPinTest(unittest.TestCase):
    """Fix 3a: 'Runs on: <host>' stamps action.target_host at queue
    time so the claim lands where the data lives."""

    @classmethod
    def setUpClass(cls):
        cls.dr = _load("dispatch_repos")
        cls.api = _load("board-api")
        cls.api.dr = cls.dr

    def setUp(self):
        self.api.CARD_DIR = Path("/tmp/nonexistent")
        self.api.now = lambda: "2026-12-16T00:00:00Z"
        self.api.comms_add = lambda card, frm, text: card.setdefault(
            "comms", []).append({"from": frm, "text": text})
        self.api.save = lambda p, c: None
        self.api.queue_starve_warn = lambda c: ""
        self.api.queue_unclaimable_warn = lambda c: ""
        self.api.HOST = "localhost"
        self._p = patch("urllib.request.urlopen",
                        side_effect=OSError("jevos stubbed"))
        self._p.start()
        self.addCleanup(self._p.stop)

    def test_runs_on_pins_target_host_and_routes_devin(self):
        card = {"id": "hp1", "column": "backlog",
                "title": "SET daily-gainer eval",
                "spec": "evaluate the daily-gainer screen. "
                        "Runs on: tony-dell — the PIT panel data is "
                        "host-local there.",
                "action": {"type": "dispatch"}}
        res = self.api.do_action(card, "queue", "devin")
        a = card["action"]
        self.assertEqual(a["target_host"], "tony-dell")
        self.assertEqual(a["lane"], "devin")
        self.assertNotIn("lane_envelope", a)
        self.assertTrue(any("spec host pin" in c["text"]
                            for c in card["comms"]))
        self.assertTrue(res.startswith("queued"))

    def test_author_host_pin_wins(self):
        card = {"id": "hp2", "column": "backlog",
                "title": "eval task", "spec": "Runs on: tony-dell",
                "action": {"type": "dispatch",
                           "target_host": "idc03"}}
        self.api.do_action(card, "queue", "devin")
        self.assertEqual(card["action"]["target_host"], "idc03")


if __name__ == "__main__":
    unittest.main()
