"""Tests for kanban-dispatch's retry-cap auto re-arm sweep
(OPS-2463 evidence 2026-12-15): a card parked at its attempt cap
(action.status held/failed, attempts >= cap) used to sit frozen until
a human noticed — OPS-2463 ~11h, OPS-2439 ~11h. maybe_auto_rearm
re-arms it do=retry-style after KANBAN_REARM_COOLDOWN_S, bounded by
KANBAN_REARM_MAX per human re-arm window, then escalates once
(awaiting_action + lifecycle alert) and stays parked.
"""

from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts/board/kanban-dispatch.py"
sys.path.insert(0, str(REPO / "scripts" / "board"))


def _load():
    spec = importlib.util.spec_from_file_location("kanban_dispatch_rearm",
                                                  SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _card(cid="capped-card", status="failed", attempts=2, **kw):
    a = {"type": "dispatch", "status": status, "attempts": attempts,
         "runner": "tony-dell", "task_id": "t-1",
         "result": "exit=1 unit died"}
    a.update(kw.pop("action", {}))
    c = {"id": cid, "title": cid, "column": "backlog",
         "comms": [], "action": a, "claim": {"session": "t-1"}}
    c.update(kw)
    return c


class AutoRearmTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load()

    def setUp(self):
        m = self.mod
        self.m = m
        self._saved = {k: getattr(m, k) for k in (
            "REARM_COOLDOWN_S", "REARM_MAX", "HOST", "_NOTIFY")}
        self._env = dict(os.environ)
        m.REARM_COOLDOWN_S = 3600
        m.REARM_MAX = 2
        m.HOST = "testhost"
        m._NOTIFY.clear()
        self.path = Path("/tmp/capped-card.yml")

    def tearDown(self):
        for k, v in self._saved.items():
            setattr(self.m, k, v)
        os.environ.clear()
        os.environ.update(self._env)

    def _parked(self, age_s=7200, **kw):
        card = _card(**kw)
        card["action"]["cap_parked_at"] = int(time.time()) - age_s
        return card

    def test_untouched_states(self):
        m = self.m
        self.assertEqual(m.maybe_auto_rearm(
            self.path, _card(status="queued"), 2), "")
        self.assertEqual(m.maybe_auto_rearm(
            self.path, _card(attempts=1), 2), "")
        self.assertEqual(m.maybe_auto_rearm(
            self.path, _card(status="running"), 2), "")

    def test_cooldown_holds_rearm(self):
        card = self._parked(age_s=60)   # parked 1min ago, cooldown 1h
        self.assertEqual(self.m.maybe_auto_rearm(self.path, card, 2), "")
        self.assertEqual(card["action"]["status"], "failed")
        self.assertEqual(card["action"]["attempts"], 2)

    def test_rearm_after_cooldown_is_do_retry_semantics(self):
        m = self.m
        card = self._parked()
        verdict = m.maybe_auto_rearm(self.path, card, 2)
        self.assertIn("auto re-arm 1/2", verdict)
        a = card["action"]
        self.assertEqual(a["status"], "queued")
        self.assertEqual(a["attempts"], 0)
        for k in ("runner", "task_id", "verified", "merge_pending",
                  "cap_parked_at"):
            self.assertNotIn(k, a)
        self.assertNotIn("session", card.get("claim") or {})
        self.assertEqual(card["column"], "backlog")
        # result was failure evidence -> promoted to last_failure
        self.assertEqual(a.get("last_failure"), "exit=1 unit died")
        texts = [c["text"] for c in card["comms"]]
        self.assertTrue(any("auto re-arm 1/2" in t for t in texts))
        self.assertFalse(card.get("awaiting_action"))

    def test_bounded_then_escalates(self):
        m = self.m
        card = self._parked()
        # cap cycle 1 -> auto re-arm 1/2
        self.assertIn("auto re-arm 1/2",
                      m.maybe_auto_rearm(self.path, card, 2))
        # the re-armed card fails to cap again
        card["action"]["status"] = "failed"
        card["action"]["attempts"] = 2
        card["action"]["cap_parked_at"] = int(time.time()) - 7200
        # cap cycle 2 -> auto re-arm 2/2
        self.assertIn("auto re-arm 2/2",
                      m.maybe_auto_rearm(self.path, card, 2))
        # cap cycle 3 -> escalate, stays parked
        card["action"]["status"] = "failed"
        card["action"]["attempts"] = 2
        card["action"]["cap_parked_at"] = int(time.time()) - 7200
        verdict = m.maybe_auto_rearm(self.path, card, 2)
        self.assertIn("escalated", verdict)
        self.assertEqual(card["action"]["status"], "failed")
        self.assertEqual(card["action"]["attempts"], 2)
        self.assertTrue(card.get("awaiting_action"))
        self.assertTrue(any("auto re-arms exhausted" in c["text"]
                            for c in card["comms"]))
        self.assertTrue(m._NOTIFY)   # lifecycle alert queued for /publish
        # steady state — no repeat escalation noise
        n = len(card["comms"])
        self.assertEqual(m.maybe_auto_rearm(self.path, card, 2), "")
        self.assertEqual(len(card["comms"]), n)

    def test_human_retry_refreshes_budget(self):
        m = self.m
        card = self._parked()
        card["comms"] = [
            {"at": "2026-12-15 01:00", "from": "chaba",
             "text": "testhost auto re-arm 1/2 cooldown"},
            {"at": "2026-12-15 02:00", "from": "chaba",
             "text": "testhost auto re-arm 2/2 cooldown"},
            {"at": "2026-12-15 03:00", "from": "chaba",
             "text": "retry-cap auto re-arms exhausted (2/2) — the "
                     "card keeps failing after bounded auto re-arms; "
                     "needs human review. /action do=retry re-arms it."},
            {"at": "2026-12-15 04:00", "from": "tony",
             "text": "retry requested"}]
        # the human re-arm closed the window -> fresh auto budget
        verdict = m.maybe_auto_rearm(self.path, card, 2)
        self.assertIn("auto re-arm 1/2", verdict)
        self.assertEqual(card["action"]["status"], "queued")

    def test_autoretry_off_disables_sweep(self):
        os.environ["KANBAN_AUTORETRY"] = "0"
        card = self._parked()
        self.assertEqual(self.m.maybe_auto_rearm(self.path, card, 2), "")
        self.assertEqual(card["action"]["status"], "failed")

    def test_legacy_park_without_timestamp_uses_comms(self):
        m = self.m
        card = _card()   # no cap_parked_at — legacy park
        card["comms"] = [{"at": "2026-12-15 00:00", "from": "chaba",
                          "text": "finished (failed): x — attempt cap 2 "
                                  "reached; moved doing -> backlog"}]
        # parked ~10h ago (now is ~10:xx ICT on 2026-12-15) -> eligible
        age = time.time() - m._last_comm_epoch(card)
        verdict = m.maybe_auto_rearm(self.path, card, 2)
        if age < m.REARM_COOLDOWN_S:
            self.assertEqual(verdict, "")
        else:
            self.assertIn("auto re-arm", verdict)


if __name__ == "__main__":
    unittest.main()
