"""/card-set artifact_contract admission (KNB-3778):
action.artifact_contract joins the routing-field door so a card can
declare extra required artifact fields for per_card_contract profiles
(ops-bounded-report) — validated, audited in comms, refused while
running/claimed, and an edit invalidates a stale classifier
lane_envelope exactly like lane/executor/task_class edits.

Same contract as test_card_set_task_class: no git, no flock —
do_card_set is pure card-dict mutation.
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


class CardSetArtifactContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.api = _load("board-api")

    def _card(self, **kw):
        c = {"id": "ac-test", "title": "t", "column": "backlog",
             "comms": [],
             "action": {"type": "dispatch", "status": "queued",
                        "lane": "free_lane",
                        "agent_profile": "ops-bounded-report"}}
        c.update(kw)
        return c

    def _set(self, card, contract):
        return self.api.do_card_set(
            card, {"set": {"artifact_contract": contract},
                   "reason": "declare report fields"}, "devin")

    def test_set_contract(self):
        card = self._card()
        msg = self._set(card, {"required_fields": ["root_cause"],
                               "format": "json"})
        self.assertIn("artifact_contract set", msg)
        self.assertEqual(
            card["action"]["artifact_contract"],
            {"format": "json", "required_fields": ["root_cause"]})

    def test_clear_contract(self):
        card = self._card(action={
            "type": "dispatch", "status": "queued",
            "lane": "free_lane",
            "artifact_contract": {"format": "json",
                                  "required_fields": ["root_cause"]}})
        for empty in (None, "", {}):
            msg = self._set(card, empty)
            self.assertIn("artifact_contract cleared", msg)
            self.assertNotIn("artifact_contract", card["action"])
            card["action"]["artifact_contract"] = {
                "format": "json", "required_fields": ["root_cause"]}

    def test_bad_shapes_refused(self):
        card = self._card()
        for bad in ("not-a-dict",
                    {"required_fields": []},
                    {"required_fields": ["BAD-NAME!"]},
                    {"required_fields": ["ok"], "format": "md"},
                    {"required_fields": ["x"] * 21}):
            with self.assertRaises(ValueError, msg=repr(bad)):
                self._set(card, bad)
            self.assertNotIn("artifact_contract", card["action"])

    def test_contract_edit_invalidating_envelope_refused(self):
        # the contract rides inside lane_envelope.artifact — editing
        # it would invalidate the staged envelope. KNB-3541 refuses the
        # resulting unstaged-opencode state; clear/re-pin the executor
        # in the same request when that is intended.
        card = self._card(action={
            "type": "dispatch", "status": "queued",
            "lane": "free_lane",
            "agent_profile": "ops-bounded-report",
            "executor": "opencode",
            "lane_envelope": {"executor": "opencode",
                              "profile": "ops-bounded-report"}})
        with self.assertRaises(ValueError):
            self._set(card, {"required_fields": ["root_cause"]})
        self.assertIn("lane_envelope", card["action"])

    def test_contract_edit_allowed_when_executor_cleared(self):
        card = self._card(action={
            "type": "dispatch", "status": "queued",
            "lane": "free_lane",
            "agent_profile": "ops-bounded-report",
            "executor": "opencode",
            "lane_envelope": {"executor": "opencode",
                              "profile": "ops-bounded-report"}})
        self.api.do_card_set(
            card, {"set": {"artifact_contract":
                               {"required_fields": ["root_cause"]},
                           "executor": ""},
                   "reason": "declare fields and unpin for restaging"},
            "devin")
        self.assertNotIn("lane_envelope", card["action"])
        self.assertIn("artifact_contract", card["action"])

    def test_frozen_while_running(self):
        card = self._card(action={
            "type": "dispatch", "status": "running",
            "lane": "free_lane"})
        with self.assertRaises(ValueError):
            self._set(card, {"required_fields": ["root_cause"]})

    def test_requires_dispatch_action(self):
        card = {"id": "ac-manual", "title": "t", "column": "backlog",
                "comms": []}
        with self.assertRaises(ValueError):
            self.api.do_card_set(
                card, {"set": {"artifact_contract":
                               {"required_fields": ["root_cause"]}},
                       "reason": "x"}, "devin")


class CardSetAgentProfileTest(unittest.TestCase):
    """agent_profile joins the same door (KNB-3778 author-pin
    completion): the profile pin was the one routing field with no
    /card-set path — settable only at /card create or claim time."""

    @classmethod
    def setUpClass(cls):
        cls.api = _load("board-api")

    def _card(self, **kw):
        c = {"id": "ap-test", "title": "t", "column": "backlog",
             "comms": [],
             "action": {"type": "dispatch", "status": "queued",
                        "lane": "free_lane", "executor": "devin"}}
        c.update(kw)
        return c

    def test_set_and_clear_profile(self):
        card = self._card()
        msg = self.api.do_card_set(
            card, {"set": {"agent_profile": "ops-bounded-report"},
                   "reason": "author-pin profile"}, "devin")
        self.assertIn("agent_profile=ops-bounded-report", msg)
        self.assertEqual(card["action"]["agent_profile"],
                         "ops-bounded-report")
        msg = self.api.do_card_set(
            card, {"set": {"agent_profile": ""},
                   "reason": "unpin"}, "devin")
        self.assertIn("agent_profile cleared", msg)
        self.assertNotIn("agent_profile", card["action"])

    def test_bad_profile_id_refused(self):
        card = self._card()
        with self.assertRaises(ValueError):
            self.api.do_card_set(
                card, {"set": {"agent_profile": "Bad_Profile!"},
                       "reason": "x"}, "devin")
        self.assertNotIn("agent_profile", card["action"])

    def test_profile_edit_invalidating_envelope_refused(self):
        card = self._card(action={
            "type": "dispatch", "status": "queued",
            "lane": "free_lane", "executor": "opencode",
            "agent_profile": "ops-readonly",
            "lane_envelope": {"executor": "opencode",
                              "profile": "ops-readonly"}})
        with self.assertRaises(ValueError):
            self.api.do_card_set(
                card, {"set": {"agent_profile": "ops-bounded-report"},
                       "reason": "repin"}, "devin")
        self.assertIn("lane_envelope", card["action"])

    def test_profile_edit_allowed_when_executor_cleared(self):
        card = self._card(action={
            "type": "dispatch", "status": "queued",
            "lane": "free_lane", "executor": "opencode",
            "agent_profile": "ops-readonly",
            "lane_envelope": {"executor": "opencode",
                              "profile": "ops-readonly"}})
        self.api.do_card_set(
            card, {"set": {"agent_profile": "ops-bounded-report",
                           "executor": ""},
                   "reason": "repin profile and unpin for restaging"},
            "devin")
        self.assertNotIn("lane_envelope", card["action"])
        self.assertEqual(card["action"]["agent_profile"],
                         "ops-bounded-report")


if __name__ == "__main__":
    unittest.main()
