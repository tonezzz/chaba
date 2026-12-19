"""/card-set ref admission (card kanban-ref-duplicate-burndown,
2026-12-20): `set:{ref: 'CAT-NNNN'|'next'}` renumbers a card's display
ref — the write door that keeps GET /card/<ref> unambiguous. Refused
on collision with any other card file (live or cards/archive/), on
malformed values, and on clearing. Ref is card-level metadata: admitted
on cards with no dispatch action and while a dispatch runs.

No git, no flock — do_card_set is pure card-dict mutation; the
uniqueness scan (_ref_users) and the ref allocator are patched so the
test never touches the real card store or .ref-seq.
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


class CardSetRefTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.api = _load("board-api")

    def setUp(self):
        m = self.api
        self._saved = {k: getattr(m, k) for k in
                       ("_ref_users", "alloc_ref", "note_ref")}
        m._ref_users = lambda ref: []
        m.alloc_ref = lambda cat: f"{cat}-9001"
        m.note_ref = lambda ref: None

    def tearDown(self):
        for k, v in self._saved.items():
            setattr(self.api, k, v)

    def _card(self, **kw):
        c = {"id": "ref-test", "title": "t", "column": "backlog",
             "ref": "OPS-0001", "comms": []}
        c.update(kw)
        return c

    def _set(self, card, ref):
        return self.api.do_card_set(
            card, {"set": {"ref": ref}, "reason": "dedupe ref"}, "devin")

    def test_explicit_ref_applies_and_audits(self):
        card = self._card()
        msg = self._set(card, "knb-2754")
        self.assertEqual(card["ref"], "KNB-2754")  # normalized upper
        self.assertIn("OPS-0001 -> KNB-2754", msg)
        self.assertTrue(any("ref OPS-0001 -> KNB-2754" in c["text"]
                            for c in card["comms"]))

    def test_next_allocates_and_keeps_prefix(self):
        card = self._card(ref="MEM-0007")
        self.api.alloc_ref = lambda cat: f"{cat}-9001"
        self._set(card, "next")
        self.assertEqual(card["ref"], "MEM-9001")

    def test_ref_admitted_without_dispatch_action(self):
        # meta class like spec_verified — no action block required
        card = self._card()
        self.assertNotIn("action", card)
        self._set(card, "OPS-9999")
        self.assertEqual(card["ref"], "OPS-9999")

    def test_collision_refused(self):
        self.api._ref_users = lambda ref: [
            (Path("/x/other.yml"), "other-card")]
        card = self._card()
        with self.assertRaises(ValueError) as cm:
            self._set(card, "OPS-2754")
        self.assertIn("already used", str(cm.exception))
        self.assertEqual(card["ref"], "OPS-0001")  # untouched

    def test_self_is_not_a_collision(self):
        # renaming to the ref the card already holds is a no-op, not a clash
        self.api._ref_users = lambda ref: [
            (Path("/x/ref-test.yml"), "ref-test")]
        card = self._card()
        self._set(card, "OPS-0001")
        self.assertEqual(card["ref"], "OPS-0001")

    def test_malformed_ref_refused(self):
        card = self._card()
        for bad in ("", "ops-1", "TOOLONG-12345", "OPS-12345"):
            with self.assertRaises(ValueError):
                self._set(card, bad)

    def test_ref_cannot_be_cleared(self):
        card = self._card()
        with self.assertRaises(ValueError):
            self._set(card, "")
        self.assertEqual(card["ref"], "OPS-0001")


if __name__ == "__main__":
    unittest.main()
