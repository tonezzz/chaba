"""Lane-health stall sweep + classifier-manual escape (card
ops-dispatch-lane-health — OPS-0138/OPS-0133 evidence 2026-12-19).

OPS-0138 (lab-set-margin-credit-probe): a queue-staged lane_envelope
(executor=opencode, target_host=idc02, profile=ops-readonly) sat
queued ~1h unclaimed — the opencode lane was unserved — until a
manual /card-set executor=devin dropped the stale envelope by hand.
lane_stall_check automates that repair: after KANBAN_LANE_STALL_MIN
the pass writes 'lane stall' comms and falls back ONCE per queue
epoch; a second stall on the fallback route parks awaiting_action
instead of looping. Only the queue-staged classifier contract
auto-falls-back — paid_frontier and author envelopes park for a
human.

OPS-0133 (lab-flow-rotation-overlay): a queue=true create that
classifies manual lands action.status=idle + lane=manual +
lane_source — invisible to load_dispatch_cards. _idle_manual_
candidates + auto_queue_fire give it ONE do=queue through the real
/action door after KANBAN_MANUAL_QUEUE_MIN; every board-api refusal
still applies and the spend is durable on the card comms.

No network, no git, no systemd — every seam is stubbed.
"""

from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "board"))
import dispatch_repos as DR  # noqa: E402
KD_SCRIPT = REPO / "scripts" / "board" / "kanban-dispatch.py"
RA_SCRIPT = REPO / "scripts" / "board" / "runner-agent.py"


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _ict_stamp(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d %H:%M")


def _ict_ago(**kw) -> str:
    return _ict_stamp(datetime.now(DR.CARD_TZ) - timedelta(**kw))


class LaneStallBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kd = _load(KD_SCRIPT, "kanban_dispatch_lane_stall")

    def setUp(self):
        m = self.kd
        self._saved = {k: getattr(m, k) for k in (
            "LANE_STALL_MIN", "MANUAL_QUEUE_MIN", "AUTO_QUEUE_MAX",
            "AUTO_QUEUE_MARK", "HOST", "_NOTIFY")}
        m.LANE_STALL_MIN = 1800          # 30 min
        m.MANUAL_QUEUE_MIN = 900         # 15 min
        m.AUTO_QUEUE_MAX = 1
        m.HOST = "testhost"
        m._NOTIFY.clear()
        self.path = Path("/tmp/stall-card.yml")

    def tearDown(self):
        for k, v in self._saved.items():
            setattr(self.kd, k, v)


def _staged_card(cid="stall-card", age_s=4000, **action_kw):
    """The OPS-0138 shape: a free_lane card whose queue-time staging
    wrote the full classifier envelope — built through the REAL
    lane_envelope_plan so the fixture can't drift from what board-api
    stages."""
    card = {"id": cid, "title": "weekly host health report",
            "spec": "collect the host facts and write the report",
            "column": "backlog", "comms": [],
            "action": {"type": "dispatch", "lane": "free_lane"}}
    plan = DR.lane_envelope_plan(card, "free_lane", REPO)
    assert plan, "fixture: free_lane report card must stage"
    card["action"].update(plan["action"])
    a = card["action"]
    a["status"] = "queued"
    a["queued_at"] = int(time.time()) - age_s
    a["attempts"] = 0
    a.update(action_kw)
    return card


def _texts(card):
    return [str(c.get("text") or "") for c in card.get("comms") or []]


class LaneStallEnvelopeTest(LaneStallBase):
    """Staged-envelope stall -> one executor=devin fallback per epoch
    -> park on second stall."""

    def test_signature_recognizes_queue_staged_envelope(self):
        card = _staged_card()
        self.assertTrue(DR.lane_envelope_queue_staged(card))
        # an author envelope (no queue pins) is NOT classifier output
        card["action"]["lane_envelope"]["unattended"] = False
        self.assertFalse(DR.lane_envelope_queue_staged(card))

    def test_young_envelope_untouched(self):
        card = _staged_card(age_s=60)   # queued 1 min ago
        self.assertEqual(
            self.kd.lane_stall_check(self.path, card, 2), "")
        self.assertIn("lane_envelope", card["action"])
        self.assertEqual(card["action"].get("executor"), "opencode")
        self.assertFalse(card.get("awaiting_action"))
        self.assertEqual(_texts(card), [])

    def test_staged_envelope_falls_back_to_devin(self):
        """The OPS-0138-class scenario: envelope unclaimed >30min ->
        'lane stall' comms + the /card-set executor=devin end-state,
        done automatically."""
        card = _staged_card()
        verdict = self.kd.lane_stall_check(self.path, card, 2)
        self.assertIn("executor=devin", verdict)
        a = card["action"]
        self.assertEqual(a["executor"], "devin")
        for k in ("lane_envelope", "target_host", "agent_profile",
                  "task_class", "artifact"):
            self.assertNotIn(k, a, k)
        self.assertEqual(a["lane"], "free_lane")   # lane kept, like
        # the manual fix — lane=devin isn't a lane at all
        stall = a.get("lane_stall")
        self.assertIsInstance(stall, dict)
        self.assertEqual(stall.get("qts"), a.get("queued_at"))
        self.assertTrue(stall.get("fb_at"))
        self.assertFalse(stall.get("parked"))
        texts = _texts(card)
        self.assertTrue(any(t.startswith("lane stall: envelope ")
                            and "unserved" in t for t in texts), texts)
        self.assertTrue(any("executor=devin" in t for t in texts),
                        texts)
        # the fell-back card carries no routing conflict
        self.assertEqual(DR.lane_envelope_conflict(card), "")

    def test_fallback_card_claims_on_devin_path(self):
        """Done-when: the fell-back card is claimable — runner-agent's
        real claimable() returns 'dispatch' on a devin-capable host,
        the same door kanban-dispatch/runner-agent claims through."""
        ra = _load(RA_SCRIPT, "runner_agent_lane_stall")
        saved = {k: getattr(ra, k) for k in
                 ("OPENCODE_LANES", "DISPATCH", "LABELS", "HOST")}
        saved_fn = {k: getattr(ra, k) for k in
                    ("opencode_bin", "push_capable", "shutil_which")}
        lg = getattr(ra.oc_profiles_module(), "lane_gate", None)
        admit0 = getattr(lg, "admit", None) if lg is not None else None
        try:
            ra.DISPATCH = str(RA_SCRIPT)
            ra.push_capable = lambda repo: True
            ra.shutil_which = lambda name: True
            ra.LABELS = set()
            ra.OPENCODE_LANES = True
            ra.opencode_bin = lambda: "/x/opencode"
            if lg is not None:
                lg.admit = lambda env, **kw: {"admit": True,
                                              "reasons": []}
            card = _staged_card()
            self.kd.lane_stall_check(self.path, card, 2)
            ra.HOST = "idc02"   # even the staged host claims it now —
            # executor=devin routes to the devin path, not opencode
            self.assertEqual(ra.claimable(card), "dispatch")
            self.assertEqual(ra.executor_defer_reason(card), "")
        finally:
            for k, v in {**saved, **saved_fn}.items():
                setattr(ra, k, v)
            if lg is not None and admit0 is not None:
                lg.admit = admit0

    def test_no_infinite_refire_then_parks(self):
        """Once per epoch: an immediate second pass is a no-op; once
        the fallback itself stalls past LANE_STALL_MIN the card parks
        awaiting_action — and stays parked (no loop)."""
        m = self.kd
        card = _staged_card()
        m.lane_stall_check(self.path, card, 2)
        # second pass right away — fb_at is fresh, nothing happens
        self.assertEqual(m.lane_stall_check(self.path, card, 2), "")
        # age the fallback past the stall window — still queued,
        # executor=devin, no envelope: the fallback route also failed
        card["action"]["lane_stall"]["fb_at"] = \
            int(time.time()) - 4000
        verdict = m.lane_stall_check(self.path, card, 2)
        self.assertIn("parked", verdict)
        self.assertTrue(card.get("awaiting_action"))
        self.assertTrue(card["action"]["lane_stall"].get("parked"))
        self.assertTrue(any("fallback also unserved" in t
                            for t in _texts(card)))
        # parked is terminal for this epoch — further passes stay quiet
        self.assertEqual(m.lane_stall_check(self.path, card, 2), "")
        self.assertEqual(card["action"]["status"], "queued")

    def test_new_queue_epoch_rearms_sweep(self):
        """A re-queue re-stamps queued_at — the stall marker records
        the stamp it fired under, so a stale marker can't suppress a
        NEW epoch's fallback."""
        card = _staged_card()
        # stale marker from an older queue epoch + fresh envelope
        card["action"]["lane_stall"] = {
            "qts": int(time.time()) - 99999, "fb_at": int(time.time()),
            "parked": True}
        verdict = self.kd.lane_stall_check(self.path, card, 2)
        self.assertIn("executor=devin", verdict)
        self.assertFalse(card["action"]["lane_stall"].get("parked"))

    def test_untouched_states(self):
        m = self.kd
        for mutate in (
                lambda c: c["action"].update(status="running"),
                lambda c: c["action"].update(runner="other-host"),
                lambda c: c.update(column="done"),
                lambda c: c["action"].update(attempts=9)):
            card = _staged_card()
            mutate(card)
            self.assertEqual(m.lane_stall_check(self.path, card, 2), "",
                             card["action"])

    def test_attempt_cap_owns_capped_card(self):
        """attempts >= cap: the claim loop's cap park handles it this
        same pass — the stall sweep must not mutate routing first.
        (staged envelopes carry escalation.max_retries=1 -> cap 2.)"""
        card = _staged_card(attempts=2)
        self.assertEqual(self.kd.lane_stall_check(self.path, card, 2),
                         "")
        self.assertIn("lane_envelope", card["action"])

    def test_author_envelope_parks_not_voids(self):
        """An envelope that isn't the queue-staged signature is an
        author contract — the stall is surfaced (comms + park) but the
        routing is NOT rewritten."""
        card = _staged_card()
        card["action"]["lane_envelope"]["mcp_allowlist"] = ["mcp_x"]
        verdict = self.kd.lane_stall_check(self.path, card, 2)
        self.assertIn("parked", verdict)
        a = card["action"]
        self.assertEqual(a["executor"], "opencode")   # untouched
        self.assertIn("lane_envelope", a)             # kept
        self.assertTrue(card.get("awaiting_action"))
        self.assertTrue(any("not queue-staged" in t
                            for t in _texts(card)))

    def test_paid_frontier_parks_not_falls_back(self):
        """paid_frontier is spend routing — a human decides, the same
        hold lane_envelope_fallback keeps at queue time."""
        card = {"id": "paid-stall", "title": "weekly host health report",
                "spec": "collect the host facts and write the report",
                "column": "backlog", "comms": [],
                "action": {"type": "dispatch",
                           "lane": "paid_frontier",
                           "paid_approved": True}}
        plan = DR.lane_envelope_plan(card, "paid_frontier", REPO)
        self.assertIsNotNone(plan)
        card["action"].update(plan["action"])
        a = card["action"]
        a["status"] = "queued"
        a["queued_at"] = int(time.time()) - 4000
        a["attempts"] = 0
        verdict = self.kd.lane_stall_check(self.path, card, 2)
        self.assertIn("parked", verdict)
        self.assertNotEqual(card["action"].get("executor"), "devin")
        self.assertIn("lane_envelope", card["action"])

    def test_disabled_by_env(self):
        self.kd.LANE_STALL_MIN = 0
        card = _staged_card()
        self.assertEqual(self.kd.lane_stall_check(self.path, card, 2),
                         "")
        self.assertIn("lane_envelope", card["action"])


class ManualEscapeBase(LaneStallBase):
    def _idle_manual(self, cid="manual-card", age_min=20, comms=None):
        at = _ict_ago(minutes=age_min)
        card = {"id": cid, "title": cid, "column": "backlog",
                "comms": comms if comms is not None else [
                    {"at": at, "from": "chaba",
                     "text": "classified as manual "
                             "(kw:rotation conf 1.00)"}],
                "action": {"type": "dispatch", "status": "idle",
                           "lane": "manual", "lane_source": "kw"},
                "awaiting_action": True}
        return card

    def _write(self, card_dir: Path, card: dict) -> Path:
        p = card_dir / f"{card['id']}.yml"
        p.write_text(yaml.safe_dump(card))
        return p

    def _index(self, card_dir: Path, statuses: dict) -> Path:
        import json
        idx = card_dir / "index.json"
        idx.write_text(json.dumps({
            "version": 1, "root": str(card_dir),
            "cards": {f"{cid}.yml": {"signature": [1, 2, 3, 4],
                                     "status": st}
                      for cid, st in statuses.items()}}))
        return idx


class ManualEscapeCandidateTest(ManualEscapeBase):
    """_idle_manual_candidates — the OPS-0133 cohort detector."""

    def test_idle_manual_card_is_candidate(self):
        with tempfile.TemporaryDirectory() as td:
            cd = Path(td)
            card = self._idle_manual()
            self._write(cd, card)
            idx = self._index(cd, {card["id"]: "idle"})
            out = self.kd._idle_manual_candidates(cd, idx)
            self.assertEqual([c["id"] for _, c in out], [card["id"]])

    def test_non_idle_and_non_manual_skipped(self):
        with tempfile.TemporaryDirectory() as td:
            cd = Path(td)
            manual = self._idle_manual("m1")
            queued = self._idle_manual("q1")
            queued["action"]["status"] = "queued"
            author = self._idle_manual("a1")
            author["action"].pop("lane_source")   # Tony's own manual
            devin = self._idle_manual("d1")
            devin["action"]["lane"] = "devin"
            for c in (manual, queued, author, devin):
                self._write(cd, c)
            idx = self._index(cd, {"m1": "idle", "q1": "queued",
                                   "a1": "idle", "d1": "idle"})
            out = self.kd._idle_manual_candidates(cd, idx)
            self.assertEqual([c["id"] for _, c in out], ["m1"])

    def test_superseded_classify_not_candidate(self):
        """A deliberate act newer than the classify verdict owns the
        card — do=hold's 'put on hold' must not be auto-re-queued."""
        with tempfile.TemporaryDirectory() as td:
            cd = Path(td)
            held = self._idle_manual(comms=[
                {"at": _ict_ago(minutes=30), "from": "chaba",
                 "text": "classified as manual (kw:x conf 1.00)"},
                {"at": _ict_ago(minutes=10), "from": "tony",
                 "text": "put on hold"}])
            self._write(cd, held)
            idx = self._index(cd, {held["id"]: "idle"})
            out = self.kd._idle_manual_candidates(cd, idx)
            self.assertEqual(out, [])

    def test_missing_index_fails_safe(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(
                self.kd._idle_manual_candidates(Path(td),
                                                Path(td) / "nope"),
                [])


class ManualEscapeFireTest(ManualEscapeBase):
    """auto_queue_fire + the once-per-epoch budget."""

    def setUp(self):
        super().setUp()
        self.calls = []
        self.resp = {"message": "queued — kanban-dispatch will claim it"}
        self._api0 = self.kd.api
        self.kd.api = self._fake_api

    def _fake_api(self, path, body=None):
        self.calls.append((path, body))
        return self.resp

    def tearDown(self):
        self.kd.api = self._api0
        super().tearDown()

    def test_fire_posts_action_then_marker(self):
        card = self._idle_manual()
        msg = self.kd.auto_queue_fire(card["id"])
        self.assertIn("queued", msg)
        self.assertEqual(self.calls[0][0], "/action")
        self.assertEqual(self.calls[0][1]["do"], "queue")
        self.assertEqual(self.calls[0][1]["from"], "chaba")
        self.assertEqual(self.calls[1][0], "/comment")
        self.assertIn(self.kd.AUTO_QUEUE_MARK,
                      self.calls[1][1]["text"])
        # the marker makes the spend countable on the card comms
        self.assertEqual(self.kd._auto_queue_fires(
            {"comms": [{"text": self.calls[1][1]["text"]}]}), 1)

    def test_already_queued_race_spends_nothing(self):
        self.resp = {"message": "already queued"}
        self.kd.auto_queue_fire("c1")
        self.assertEqual(len(self.calls), 1)   # no marker comment

    def test_transport_error_spends_nothing(self):
        """A dead board-api never reached the door — no marker, so the
        next pass retries instead of burning the single shot."""
        self.kd.api = lambda p, b=None: {"error": "URLError: refused"}
        msg = self.kd.auto_queue_fire("c1")
        self.assertIn("URLError", msg)
        self.assertEqual(self.calls, [])

    def test_budget_allows_exactly_one(self):
        card = self._idle_manual()
        self.assertEqual(self.kd._auto_queue_fires(card), 0)
        card["comms"].append({"at": _ict_ago(minutes=1), "from": "chaba",
                              "text": f"{self.kd.AUTO_QUEUE_MARK} — "
                                      "classified as manual — queue "
                                      "skipped"})
        self.assertEqual(self.kd._auto_queue_fires(card), 1)
        self.assertGreaterEqual(self.kd._auto_queue_fires(card),
                                self.kd.AUTO_QUEUE_MAX)

    def test_escape_epoch_age_and_supersede(self):
        m = self.kd
        young = self._idle_manual(age_min=5)    # < MANUAL_QUEUE_MIN
        self.assertGreater(m._manual_escape_epoch(young), 0)
        old = self._idle_manual(age_min=30)
        ep = m._manual_escape_epoch(old)
        self.assertGreater(time.time() - ep, m.MANUAL_QUEUE_MIN)
        # a newer routing edit supersedes the classify verdict
        edited = self._idle_manual(comms=[
            {"at": _ict_ago(minutes=40), "from": "chaba",
             "text": "classified as manual (kw:x conf 1.00)"},
            {"at": _ict_ago(minutes=20), "from": "devin",
             "text": "routing edited: executor=devin by devin: x"}])
        self.assertEqual(m._manual_escape_epoch(edited), 0.0)


if __name__ == "__main__":
    unittest.main()
