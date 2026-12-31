"""KNB-3541 — executor=opencode requires action.lane_envelope at the
write doors.

The incident shape was a queued card with an explicit opencode executor
and no typed envelope: every capable runner deferred deterministically
and the card starved without a write-time error. These tests pin the
fail-closed contract at /card, /card-set, and /action queue/retry, plus
the explicit repair path (re-pin to devin or drop the executor).

No network, no git — card dirs are temporary and commit is disabled.
"""

from __future__ import annotations

import importlib.util
import os
import tempfile
import unittest
from pathlib import Path

os.environ["BOARD_API_COMMIT"] = "0"

REPO = Path(__file__).resolve().parents[2]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(
        name.replace("-", "_"),
        REPO / "scripts" / "board" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class OpenCodeEnvelopeGateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.api = _load("board-api")

    def setUp(self):
        self.api.CARD_DIR = Path("/tmp/nonexistent")
        self.api.comms_add = lambda card, frm, text: card.setdefault(
            "comms", []).append({"from": frm, "text": text})
        self.api.queue_starve_warn = lambda c: ""
        self.api.queue_unclaimable_warn = lambda c: ""
        self.api.queue_collision_warn = lambda c: ""
        self.api._apply_classify_at_queue = lambda c, a: None

    def _card(self, **action_kw):
        a = {"type": "dispatch", "status": "queued", "repo": "chaba"}
        a.update(action_kw)
        return {"id": "oc-gate", "title": "gate test", "column": "backlog",
                "comms": [], "action": a}

    def test_card_set_refuses_new_unstaged_opencode_pin(self):
        card = self._card()
        with self.assertRaises(ValueError) as ctx:
            self.api.do_card_set(
                card, {"set": {"executor": "opencode", "lane": "free_lane"},
                       "reason": "bad reroute"}, "devin")
        self.assertIn("requires action.lane_envelope", str(ctx.exception))
        self.assertNotIn("executor", card["action"])
        self.assertNotIn("lane", card["action"])

    def test_card_set_model_edit_keeps_valid_envelope(self):
        env = {"executor": "opencode", "id": "oc-gate"}
        card = self._card(executor="opencode", lane_envelope=dict(env))
        msg = self.api.do_card_set(
            card, {"set": {"model": "litellm/agent-local"},
                   "reason": "pick an opencode model"}, "devin")
        self.assertIn("model=litellm/agent-local", msg)
        self.assertEqual(card["action"]["lane_envelope"], env)

    def test_card_set_can_repair_legacy_card_to_devin(self):
        card = self._card(executor="opencode",
                          model="litellm/or-free-nemotron-ultra",
                          task_class="verify_only")
        msg = self.api.do_card_set(
            card, {"set": {"executor": "devin", "model": "",
                           "task_class": ""},
                   "reason": "repair unstaged opencode pin"}, "devin")
        self.assertIn("executor=devin", msg)
        a = card["action"]
        self.assertEqual(a["executor"], "devin")
        self.assertNotIn("model", a)
        self.assertNotIn("task_class", a)

    def test_action_queue_refuses_legacy_unstaged_card(self):
        card = self._card(status="idle", executor="opencode")
        with self.assertRaises(ValueError) as ctx:
            self.api.do_action(card, "queue", "devin")
        self.assertIn("requires action.lane_envelope", str(ctx.exception))
        self.assertEqual(card["action"]["status"], "idle")

    def test_action_retry_refuses_legacy_unstaged_card(self):
        card = self._card(status="failed", executor="opencode")
        with self.assertRaises(ValueError) as ctx:
            self.api.do_action(card, "retry", "devin")
        self.assertIn("requires action.lane_envelope", str(ctx.exception))
        self.assertEqual(card["action"]["status"], "failed")

    def test_action_queue_executor_devin_repairs_legacy_card(self):
        card = self._card(status="queued", executor="opencode")
        msg = self.api.do_action(card, "queue", "devin", executor="devin")
        self.assertEqual(msg, "already queued")
        self.assertEqual(card["action"]["executor"], "devin")

    def test_action_queue_accepts_author_envelope(self):
        env = {"executor": "opencode", "id": "oc-gate"}
        card = self._card(status="idle", executor="opencode",
                          lane_envelope=dict(env))
        msg = self.api.do_action(card, "queue", "devin")
        self.assertTrue(msg.startswith("queued"), msg)
        self.assertEqual(card["action"]["lane_envelope"], env)

    def test_create_refuses_missing_envelope(self):
        with tempfile.TemporaryDirectory() as td:
            self.api.CARD_DIR = Path(td)
            with self.assertRaises(ValueError) as ctx:
                self.api.do_create(
                    {"id": "oc-create-bad", "title": "bad oc create",
                     "queue": False,
                     "action": {"type": "dispatch",
                                "executor": "opencode"}}, "devin")
            self.assertIn("requires action.lane_envelope",
                          str(ctx.exception))
            self.assertFalse((Path(td) / "oc-create-bad.yml").exists())

    def test_create_accepts_author_envelope(self):
        with tempfile.TemporaryDirectory() as td:
            self.api.CARD_DIR = Path(td)
            out = self.api.do_create(
                {"id": "oc-create-good", "title": "good oc create",
                 "queue": False,
                 "action": {"type": "dispatch", "executor": "opencode",
                            "lane_envelope": {"executor": "opencode",
                                              "id": "oc-create-good"}}},
                "devin")
            self.assertEqual(out["id"], "oc-create-good")
            self.assertTrue((Path(td) / "oc-create-good.yml").exists())


if __name__ == "__main__":
    unittest.main()
