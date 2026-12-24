#!/usr/bin/env python3
"""card_json loader contract (KNB-3146): (path, card) pairs sorted by
filename, YAML fallback when cards-dump is unavailable, non-dict and
unparseable files skipped."""
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))
from lib import card_json  # noqa: E402


class CardJsonTest(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.dir = Path(tempfile.mkdtemp())
        (self.dir / "b-card.yml").write_text(
            "id: b-card\ncolumn: doing\nupdated: 2026-12-20\n")
        (self.dir / "a-card.yml").write_text(
            "id: a-card\ncolumn: backlog\ntags: [report-request]\n")
        (self.dir / "broken.yml").write_text("{{{ not yaml")
        (self.dir / "scalar.yml").write_text("- just\n- a\n- list\n")

    def test_yaml_fallback_shape_and_order(self):
        rows = card_json._yaml(self.dir)
        self.assertEqual([p.name for p, _ in rows],
                         ["a-card.yml", "b-card.yml"])
        self.assertEqual(rows[0][1]["column"], "backlog")
        self.assertEqual(rows[1][1]["id"], "b-card")

    def test_load_cards_falls_back_without_binary(self):
        # CARDS_DUMP_BIN pointing nowhere + CARDS_DUMP=0 forces YAML.
        import os
        old = os.environ.get("CARDS_DUMP")
        os.environ["CARDS_DUMP"] = "0"
        try:
            rows = card_json.load_cards(self.dir)
        finally:
            if old is None:
                os.environ.pop("CARDS_DUMP", None)
            else:
                os.environ["CARDS_DUMP"] = old
        self.assertEqual(len(rows), 2)

    def test_non_dict_and_broken_skipped(self):
        names = {p.name for p, _ in card_json._yaml(self.dir)}
        self.assertNotIn("scalar.yml", names)
        self.assertNotIn("broken.yml", names)


if __name__ == "__main__":
    unittest.main()
