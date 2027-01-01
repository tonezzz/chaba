"""/card-set task_class admission (OPS-3770): action.task_class joins
the routing-field door so a mis-stamped queue class can be corrected
on a live card — the gap that left the 2026-12-30 opencode pilot
reroute unable to clear report_triage (no API door existed).

Same contract as lane/executor/model: slug-validated, audited in
comms, refused while running/claimed, and a class edit invalidates a
stale classifier lane_envelope exactly like a lane/executor edit.

No git, no flock — do_card_set is pure card-dict mutation.
"""

from __future__ import annotations

import importlib.util
import os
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


class CardSetTaskClassTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.api = _load("board-api")

    def _card(self, **kw):
        c = {"id": "tc-test", "title": "t", "column": "backlog",
             "comms": [],
             "action": {"type": "dispatch", "status": "queued",
                        "lane": "free_lane", "task_class": "report_triage"}}
        c.update(kw)
        return c

    def _set(self, card, tc):
        return self.api.do_card_set(
            card, {"set": {"task_class": tc},
                   "reason": "fix mis-stamped class"}, "devin")

    def test_set_task_class(self):
        card = self._card()
        msg = self._set(card, "report")
        self.assertIn("task_class=report", msg)
        self.assertEqual(card["action"]["task_class"], "report")

    def test_clear_task_class(self):
        card = self._card()
        msg = self._set(card, "")
        self.assertIn("task_class cleared", msg)
        self.assertNotIn("task_class", card["action"])

    def test_bad_slug_refused(self):
        card = self._card()
        with self.assertRaises(ValueError):
            self._set(card, "Report Triage!")
        self.assertEqual(card["action"]["task_class"], "report_triage")

    def test_task_class_edit_invalidating_envelope_refused(self):
        # a staged envelope carries the OLD class — editing task_class
        # would invalidate it. KNB-3541 refuses the half-repaired state
        # instead of leaving executor=opencode with no envelope.
        card = self._card(action={
            "type": "dispatch", "status": "queued",
            "lane": "free_lane", "task_class": "report",
            "executor": "opencode",
            "lane_envelope": {"executor": "opencode",
                              "task_class": "report",
                              "profile": "ops-readonly"}})
        with self.assertRaises(ValueError) as ctx:
            self._set(card, "read_only")
        self.assertIn("requires action.lane_envelope", str(ctx.exception))
        self.assertIn("lane_envelope", card["action"])

    def test_task_class_edit_allowed_when_executor_cleared(self):
        # the explicit repair path: drop the opencode pin in the same
        # audited edit, then a later hold->queue can re-stage cleanly.
        card = self._card(action={
            "type": "dispatch", "status": "queued",
            "lane": "free_lane", "task_class": "report",
            "executor": "opencode",
            "lane_envelope": {"executor": "opencode",
                              "task_class": "report",
                              "profile": "ops-readonly"}})
        self.api.do_card_set(
            card, {"set": {"task_class": "read_only", "executor": ""},
                   "reason": "fix class and unpin for restaging"}, "devin")
        self.assertNotIn("lane_envelope", card["action"])
        self.assertNotIn("executor", card["action"])
        self.assertEqual(card["action"]["task_class"], "read_only")

    def test_frozen_while_running(self):
        card = self._card(action={
            "type": "dispatch", "status": "running",
            "task_class": "report_triage"})
        with self.assertRaises(ValueError):
            self._set(card, "report")

    def test_requires_dispatch_action(self):
        card = {"id": "tc-manual", "title": "t", "column": "backlog",
                "comms": []}
        with self.assertRaises(ValueError):
            self.api.do_card_set(
                card, {"set": {"task_class": "report"},
                       "reason": "x"}, "devin")

    def test_task_class_edit_clears_inconsistent_kk_mac_executor(self):
        # OPS-3914: /card create auto-routed executor=kk_mac_local +
        # task_class=summary, then /card-set landed task_class=report_triage
        # + lane=free_lane without executor in set -> stale executor
        # must be cleared so the card does not hard-stick.
        card = self._card(action={
            "type": "dispatch", "status": "queued",
            "executor": "kk_mac_local", "task_class": "summary"})
        self.api.do_card_set(
            card, {"set": {"task_class": "report_triage",
                           "lane": "free_lane"},
                   "reason": "re-route to free_lane"}, "devin")
        self.assertNotIn("executor", card["action"])
        self.assertEqual(card["action"]["task_class"], "report_triage")
        self.assertEqual(card["action"]["lane"], "free_lane")


if __name__ == "__main__":
    unittest.main()
