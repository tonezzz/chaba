"""Regression: archive-digest chunking — the weekly lesson upsert must
stay under board-api's 200k body cap for any realistic 7d archive
volume, split into -pN topics, and clean up stale parts
(fix-chaba-archive-digest-lesson-body-exc-89b8a4).
"""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def _load():
    spec = importlib.util.spec_from_file_location(
        "archive_digest",
        REPO / "scripts" / "board" / "archive-digest.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _card(i: int, prefix: str = "OPS", title_len: int = 40) -> dict:
    return {"id": f"c{i}", "ref": f"{prefix}-{i:04d}",
            "title": f"card {i} " + "x" * title_len,
            "updated": "2026-12-30 10:00",
            "brief": "b" * 100}


class ArchiveDigestChunkTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load()

    def test_small_week_single_chunk(self):
        blocks = self.mod.group_blocks([_card(i) for i in range(10)])
        chunks = self.mod.pack_chunks(blocks, limit=50000)
        self.assertEqual(len(chunks), 1)
        body = self.mod.render_chunk(chunks[0], 7, 10, 1, 1)
        self.assertLess(len(body), 50000)
        self.assertIn("OPS (10)", body)

    def test_large_week_splits_and_stays_under_limit(self):
        # ~1200 cards x ~250 chars ≈ 300k rendered -> must chunk
        cards = [_card(i, prefix=f"P{i % 12:02d}")
                 for i in range(1200)]
        blocks = self.mod.group_blocks(cards)
        chunks = self.mod.pack_chunks(blocks, limit=190000)
        self.assertGreater(len(chunks), 1)
        for i, seg in enumerate(chunks):
            body = self.mod.render_chunk(seg, 7, len(cards), i + 1,
                                         len(chunks))
            self.assertLessEqual(len(body), 190000,
                                 f"chunk {i} is {len(body)} chars")
        topics = self.mod.chunk_topics(len(chunks))
        self.assertEqual(topics[0], "kanban-shipped-digest")
        self.assertEqual(topics[1], "kanban-shipped-digest-p2")

    def test_oversized_single_group_splits_at_items(self):
        # one prefix group bigger than the whole limit
        cards = [_card(i, prefix="OPS", title_len=3000)
                 for i in range(200)]
        blocks = self.mod.group_blocks(cards)
        self.assertEqual(len(blocks), 1)
        chunks = self.mod.pack_chunks(blocks, limit=190000)
        self.assertGreater(len(chunks), 1)
        total_items = sum(len(seg[1]) for seg in
                          [s for c in chunks for s in c])
        self.assertEqual(total_items, 200)
        for i, seg in enumerate(chunks):
            body = self.mod.render_chunk(seg, 7, 200, i + 1, len(chunks))
            self.assertLessEqual(len(body), 190000)

    def test_chunk_topics_and_stale_sweep(self):
        self.assertEqual(self.mod.chunk_topics(3),
                         ["kanban-shipped-digest",
                          "kanban-shipped-digest-p2",
                          "kanban-shipped-digest-p3"])
        existing = ["kanban-shipped-digest",
                    "kanban-shipped-digest-p2",
                    "kanban-shipped-digest-p3",
                    "kanban-shipped-digest-p9",
                    "other-lesson"]
        # this run wrote only the base + p2 -> p3 and p9 are stale
        self.assertEqual(
            self.mod.stale_topics(existing,
                                  {"kanban-shipped-digest",
                                   "kanban-shipped-digest-p2"}),
            ["kanban-shipped-digest-p3", "kanban-shipped-digest-p9"])
        # empty week keeps the base topic, sweeps all parts
        self.assertEqual(
            self.mod.stale_topics(existing, {"kanban-shipped-digest"}),
            ["kanban-shipped-digest-p2",
             "kanban-shipped-digest-p3",
             "kanban-shipped-digest-p9"])


if __name__ == "__main__":
    unittest.main()
