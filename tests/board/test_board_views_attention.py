"""Regression: board_views.attention must survive mixed-type `updated`.

2026-12-15 ada-ocb-eval attention-sweep FAIL (card
timer-alert-idc02-ada-ocb-eval): card YAMLs with bare-date scalars
(``updated: 2026-12-14``) load via PyYAML as datetime.date while the
majority carry "YYYY-MM-DD HH:MM" strings. attention() sorted backlog
cards on the raw value -> TypeError '<' not supported between
'datetime.date' and 'str' -> board-api /board/attention HTTP 500 ->
ada_attention tool ok=false. Same latent crash fixed in
auto_dispatch_batch candidate sort.
"""

from __future__ import annotations

import datetime as dt
import importlib.util
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def _load():
    spec = importlib.util.spec_from_file_location(
        "board_views", REPO / "scripts" / "board" / "board_views.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


bv = _load()


class AttentionMixedUpdatedTest(unittest.TestCase):
    def test_attention_mixed_date_and_str_updated(self):
        cards = [
            {"id": "a", "column": "backlog", "title": "A",
             "updated": "2026-12-15 13:48"},
            {"id": "b", "column": "backlog", "title": "B",
             "updated": dt.date(2026, 12, 14)},
            {"id": "c", "column": "backlog", "title": "C",
             "updated": dt.datetime(2026, 12, 13, 9, 0)},
            {"id": "d", "column": "doing", "title": "D",
             "updated": "2026-12-15 01:00"},
        ]
        out = bv.attention(cards, oldest=5)
        self.assertTrue(out["ok"])
        self.assertEqual(out["operation"], "attention")
        self.assertIn("pending_requests", out)
        self.assertIn("oldest_backlog", out)
        self.assertEqual(len(out["oldest_backlog"]), 3)

    def test_attention_open_requests_still_listed(self):
        cards = [{
            "id": "x", "column": "backlog", "title": "X",
            "updated": dt.date(2026, 12, 14),
            "requests": [{"id": "r1", "ask": "pick one",
                          "options": ["a", "b"], "status": "open"}],
        }]
        out = bv.attention(cards, oldest=5)
        self.assertEqual(len(out["pending_requests"]), 1)
        self.assertEqual(out["pending_requests"][0]["id"], "x")


if __name__ == "__main__":
    unittest.main()
