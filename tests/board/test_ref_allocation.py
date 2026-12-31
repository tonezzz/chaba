"""Regression: explicit card refs must reserve their number in .ref-seq
(OPS-1037 collision — an explicit OPS-1037 never advanced the counter,
so a later auto-allocated card was minted with the same ref).
"""

from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]


def _load():
    spec = importlib.util.spec_from_file_location(
        "board_api_ref_allocation",
        REPO / "scripts" / "board" / "board-api.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class RefAllocationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cards = Path(self.tmp.name) / "cards"
        self.cards.mkdir()
        self._old_card_dir = self.mod.CARD_DIR
        self.mod.CARD_DIR = self.cards
        # module-level allocator caches are per-process in production;
        # reset them per test so cases don't leak high-water state
        self.mod._ref_seed_hi["n"] = None
        self.mod._ref_hi_mem["n"] = 0
        self.mod._ref_seed_at["t"] = 0.0
        self.commit_patch = patch.dict("os.environ", {"BOARD_API_COMMIT": "0"})
        self.commit_patch.start()
        self.addCleanup(self.commit_patch.stop)
        self.addCleanup(setattr, self.mod, "CARD_DIR", self._old_card_dir)

    def seq(self) -> int:
        p = self.cards / ".ref-seq"
        return int(p.read_text().strip() or 0) if p.exists() else 0

    def test_explicit_ref_reserves_number_for_next_auto_ref(self):
        first = self.mod.do_create(
            {"id": "first", "title": "first",
             "ref": "OPS-1037"}, "tony")
        self.assertEqual(first["ref"], "OPS-1037")
        self.assertEqual(self.seq(), 1037)

        second = self.mod.do_create(
            {"id": "second", "title": "second"}, "tony")
        self.assertEqual(second["ref"], "OPS-1038")
        self.assertEqual(self.seq(), 1038)

    def test_explicit_ref_never_lowers_counter(self):
        self.mod.do_create({"id": "high", "title": "high",
                            "ref": "ADA-9000"}, "tony")
        self.assertEqual(self.seq(), 9000)
        self.mod.do_create({"id": "low", "title": "low",
                            "ref": "OPS-0042"}, "tony")
        self.assertEqual(self.seq(), 9000)
        third = self.mod.do_create({"id": "third", "title": "third"}, "tony")
        self.assertEqual(third["ref"], "OPS-9001")

    def test_explicit_ref_without_seq_scans_existing_cards(self):
        # no .ref-seq yet: seed from the board's cards, then take the
        # higher of the seed and the explicit ref
        (self.cards / "old.yml").write_text(
            "id: old\ntitle: old\nref: OPS-0500\n")
        self.mod.do_create({"id": "new", "title": "new",
                            "ref": "OPS-0600"}, "tony")
        self.assertEqual(self.seq(), 600)
        nxt = self.mod.do_create({"id": "next", "title": "next"}, "tony")
        self.assertEqual(nxt["ref"], "OPS-0601")

    def test_duplicate_explicit_ref_rejected(self):
        # board-api-ref-allocator-collision-guard: two creates carrying
        # the same explicit ref used to both land (OPS-3765 x2 broke
        # validate+ci-gate fleet-wide). /card-set already refused dup
        # refs on edits; the create door now matches it.
        self.mod.do_create({"id": "first", "title": "first",
                            "ref": "OPS-3765"}, "tony")
        with self.assertRaises(ValueError) as ctx:
            self.mod.do_create({"id": "second", "title": "second",
                                "ref": "OPS-3765"}, "tony")
        self.assertIn("OPS-3765", str(ctx.exception))
        self.assertIn("first", str(ctx.exception))
        # the rejected create burned no number and wrote no card
        self.assertFalse((self.cards / "second.yml").exists())
        auto = self.mod.do_create({"id": "third", "title": "third"},
                                  "tony")
        self.assertEqual(auto["ref"], "OPS-3766")

    def test_allocator_rescans_disk_for_merged_refs(self):
        # card files arriving via git merge never pass the write door —
        # the once-per-process seed used to stay blind to them forever.
        # After the TTL the floor re-scans and the allocator skips the
        # externally-minted number.
        self.mod.do_create({"id": "first", "title": "first"}, "tony")
        (self.cards / "merged.yml").write_text(
            "id: merged\ntitle: merged\nref: OPS-9999\n")
        # force the next alloc past the TTL without sleeping
        self.mod._ref_seed_at["t"] = 0.0
        nxt = self.mod.do_create({"id": "second", "title": "second"},
                                 "tony")
        self.assertEqual(nxt["ref"], "OPS-10000")

    def test_allocator_seed_is_monotonic_across_rescans(self):
        # a rescan must never move the floor backwards even if the disk
        # scan somehow returns lower (defense against card-tree churn).
        self.mod.do_create({"id": "first", "title": "first",
                            "ref": "OPS-5000"}, "tony")
        self.mod._ref_seed_at["t"] = 0.0
        (self.cards / "first.yml").unlink()  # card vanished from disk
        nxt = self.mod.do_create({"id": "second", "title": "second"},
                                 "tony")
        self.assertEqual(nxt["ref"], "OPS-5001")


if __name__ == "__main__":
    unittest.main()
