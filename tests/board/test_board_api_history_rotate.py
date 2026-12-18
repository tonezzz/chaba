"""Tests for comms/requests history rotation in board-api
(card card-comms-rotation-standing-cards / KNB-0083).

comms_add caps the live comms list at COMMS_CAP and relocates the
overflow — never drops it — to docs/ssot/kanban/card-archive/<id>.yml
(same {id, comms, requests} shape so the card-union merge driver
handles it). Requests rotate the same way but only resolved
(answered/closed) entries — open asks stay live on the card.
"""

from __future__ import annotations

import importlib.util
import os
import tempfile
import unittest
from pathlib import Path

import yaml

os.environ["BOARD_API_COMMIT"] = "0"  # tmp dirs aren't repo files

REPO = Path(__file__).resolve().parents[2]


def _load():
    spec = importlib.util.spec_from_file_location(
        "board_api_history_rotate",
        REPO / "scripts" / "board" / "board-api.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class HistoryRotateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self._old_card_dir = self.mod.CARD_DIR
        self.mod.CARD_DIR = t / "cards"
        self.mod.CARD_DIR.mkdir()
        self.card = {"id": "rotate-me", "title": "t", "column": "doing",
                     "comms": [], "requests": []}

    def tearDown(self):
        self.mod.CARD_DIR = self._old_card_dir
        self.tmp.cleanup()

    def _archive(self) -> dict:
        p = self.mod.CARD_DIR.parent / "card-archive" / "rotate-me.yml"
        return yaml.safe_load(p.read_text()) if p.exists() else {}

    def test_comms_cap_and_archive(self):
        m = self.mod
        for i in range(250):
            m.comms_add(self.card, "devin", f"note {i}")
        self.assertEqual(len(self.card["comms"]), m.COMMS_CAP)
        arch = self._archive()
        self.assertEqual(len(arch["comms"]), 50)
        # oldest entries moved, newest CAP stay live
        self.assertEqual(arch["comms"][0]["text"], "note 0")
        self.assertEqual(arch["comms"][-1]["text"], "note 49")
        self.assertEqual(self.card["comms"][0]["text"], "note 50")
        self.assertEqual(self.card["comms"][-1]["text"], "note 249")

    def test_archive_appends_across_calls(self):
        m = self.mod
        for i in range(m.COMMS_CAP + 10):
            m.comms_add(self.card, "devin", f"a{i}")
        for i in range(10):
            m.comms_add(self.card, "devin", f"b{i}")
        arch = self._archive()
        self.assertEqual(len(arch["comms"]), 20)
        self.assertEqual(len(self.card["comms"]), m.COMMS_CAP)

    def test_requests_rotate_resolved_only(self):
        m = self.mod
        for i in range(m.REQUESTS_CAP + 30):
            self.card["requests"].append(
                {"id": f"r{i}", "ask": f"q{i}", "status": "answered",
                 "answer": "x"})
        # open requests of any age must survive rotation
        self.card["requests"].insert(
            0, {"id": "open-1", "ask": "still waiting",
                "status": "open"})
        m.comms_add(self.card, "devin", "trigger rotate")
        reqs = self.card["requests"]
        self.assertEqual(len(reqs), m.REQUESTS_CAP + 1)
        self.assertIn("open-1", [r["id"] for r in reqs])
        arch = self._archive()
        self.assertEqual(len(arch["requests"]), 30)
        self.assertEqual(arch["requests"][0]["id"], "r0")

    def test_under_cap_no_archive(self):
        m = self.mod
        m.comms_add(self.card, "devin", "only one")
        self.assertEqual(len(self.card["comms"]), 1)
        p = self.mod.CARD_DIR.parent / "card-archive" / "rotate-me.yml"
        self.assertFalse(p.exists())


if __name__ == "__main__":
    unittest.main()
