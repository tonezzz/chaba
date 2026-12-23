"""Unit tests for report-delivery-digest's standing event-coverage
section (ops-loop-closure-batch FIX 2): the digest renders the counts
scripts/event-coverage.py's build() produces — stage/verdict splits +
cataloged-not-studied backlog — and a coverage count move re-surfaces
the post even with no new deliveries.
"""

from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def _load():
    spec = importlib.util.spec_from_file_location(
        "report_delivery_digest",
        REPO / "scripts" / "report-delivery-digest.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _cov(**over):
    doc = {
        "generated_at": "2026-12-20T02:00:00",
        "stages": ["untested", "harvested", "cataloged",
                   "studied", "verdict"],
        "stage_counts": {"untested": 1, "harvested": 2, "cataloged": 3,
                         "studied": 4, "verdict": 5},
        "verdict_counts": {"NULL": 6, "MONITOR": 2, "KILL": 0,
                           "PROMOTE": 1, "n/a": 9},
        "classes": [{"class": f"c{i}"} for i in range(15)],
        "backlog_cataloged_not_studied": [
            {"class": "news_pool", "n_events": 40},
            {"class": "set_filing_catchall", "n_events": 12},
            {"class": "third", "n_events": 3},
            {"class": "fourth", "n_events": 2},
        ],
        "store_orphans_no_taxonomy_row": [{"store_class": "x"}],
    }
    doc.update(over)
    return doc


class RenderCoverageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = _load()

    def test_table_shape(self):
        lines = self.m.render_coverage(_cov())
        text = "\n".join(lines)
        self.assertIn("event coverage — 15 classes (2026-12-20)", text)
        self.assertIn("untested 1", text)
        self.assertIn("harvested 2", text)
        self.assertIn("verdict 5", text)
        # verdict split drops zero counts and the n/a bucket
        self.assertIn("NULL 6", text)
        self.assertIn("MONITOR 2", text)
        self.assertIn("PROMOTE 1", text)
        self.assertNotIn("KILL", text)
        self.assertNotIn("n/a", text)
        # backlog count + top-3 names + overflow marker
        self.assertIn("cataloged-not-studied: 4", text)
        self.assertIn("news_pool", text)
        self.assertIn("+1 more", text)

    def test_empty_backlog_and_missing_doc(self):
        self.assertIn("cataloged-not-studied: 0",
                      "\n".join(self.m.render_coverage(
                          _cov(backlog_cataloged_not_studied=[]))))
        self.assertEqual(self.m.render_coverage(None), [])
        self.assertEqual(self.m.render_coverage({}), [])

    def test_sig_stable_and_moves_on_counts(self):
        m = self.m
        s1 = m.coverage_sig(_cov())
        self.assertEqual(s1, m.coverage_sig(_cov()))
        moved = _cov()
        moved["stage_counts"] = dict(moved["stage_counts"],
                                     verdict=6)
        self.assertNotEqual(s1, m.coverage_sig(moved))
        moved2 = _cov()
        moved2["backlog_cataloged_not_studied"] = []
        self.assertNotEqual(s1, m.coverage_sig(moved2))
        self.assertIsNone(m.coverage_sig(None))


class DigestCoverageSectionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = _load()

    def _render(self, cov):
        d = {"new": [], "awaiting": [], "baseline": False}
        ledger = {"summary": {"by_status": {"delivered": 1,
                                            "produced": 0, "open": 0}}}
        now = datetime.now(timezone(timedelta(hours=7)))
        return self.m.render_digest(d, ledger, now, coverage=cov)

    def test_section_rides_digest_and_ledger_url_stays_last(self):
        text = self._render(_cov())
        self.assertIn("event coverage", text)
        self.assertTrue(text.rstrip().endswith("report-ledger"))

    def test_no_coverage_keeps_legacy_shape(self):
        text = self._render(None)
        self.assertNotIn("event coverage", text)

    def test_state_roundtrip_carries_sig(self):
        m = self.m
        with tempfile.TemporaryDirectory() as td:
            st = m._new_state({"requests": []}, "sig123")
            self.assertEqual(st["coverage_sig"], "sig123")
            p = Path(td) / "s.json"
            p.write_text(json.dumps(st))
            self.assertEqual(m._load_state(p)["coverage_sig"], "sig123")
            # legacy state without the key still loads
            p.write_text(json.dumps({"requests": {}}))
            self.assertIsNone(m._load_state(p).get("coverage_sig"))


if __name__ == "__main__":
    unittest.main()
