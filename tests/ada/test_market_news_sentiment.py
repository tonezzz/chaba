"""Unit tests for the market-report sentiment line (card
market-report-sentiment-line): the lab's MDDB publish payload and the
market:news block's sentiment rendering/staleness/digest inputs.
"""

from __future__ import annotations

import importlib.util
import json
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]


def load(name, rel):
    spec = importlib.util.spec_from_file_location(name, REPO / rel)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


ns = load("news_sentiment", "experiments/gold-thb-usd-causality/news_sentiment.py")
mnu = load("market_news_update", "scripts/ada/market-news-update.py")

SENT_DOC = {
    "key": "market-sentiment",
    "contentMd": json.dumps({
        "date": "2026-12-13",
        "published_at": "2026-12-13T23:00:00+00:00",
        "xau": {"score": 0.31, "n": 16, "scorer": "lexicon"},
        "thb": {"score": 0.0, "n": 6, "scorer": "lexicon"},
        "set": {"score": 0.0, "n": 2, "scorer": "lexicon"},
    }),
}


class SentimentPayloadTest(unittest.TestCase):
    def test_payload_extracts_assets(self):
        sent = mnu.sentiment_payload(SENT_DOC)
        self.assertEqual(sent["date"], "2026-12-13")
        self.assertEqual(sent["assets"]["xau"]["score"], 0.31)
        self.assertEqual(sent["assets"]["thb"]["n"], 6)
        self.assertEqual(sent["assets"]["set"]["scorer"], "lexicon")

    def test_payload_rejects_missing_or_bad_docs(self):
        self.assertIsNone(mnu.sentiment_payload(None))
        self.assertIsNone(mnu.sentiment_payload({"contentMd": "not json"}))
        self.assertIsNone(mnu.sentiment_payload({"contentMd": "{}"}))


class SentimentRenderTest(unittest.TestCase):
    def setUp(self):
        self.sent = mnu.sentiment_payload(SENT_DOC)

    def test_en_line_has_date_scores_and_lexicon_label(self):
        line = mnu.render_sentiment_line(self.sent, False, "en")
        self.assertIn("News sentiment 2026-12-13 (lexicon)", line)
        self.assertIn("gold +0.31 (16)", line)
        self.assertIn("baht +0.00 (6)", line)
        self.assertIn("SET +0.00 (2)", line)
        self.assertNotIn("market sentiment", line.lower())

    def test_th_line_uses_thai_labels(self):
        line = mnu.render_sentiment_line(self.sent, False, "th")
        self.assertIn("เซนติเมนต์ข่าว 2026-12-13", line)
        self.assertIn("ทอง +0.31 (16)", line)
        self.assertIn("บาท +0.00 (6)", line)

    def test_stale_marker(self):
        line = mnu.render_sentiment_line(self.sent, True, "en")
        self.assertTrue(line.endswith("(stale)"))

    def test_render_block_places_line_inside_managed_block(self):
        item = {"title": "Gold rallies", "link": "https://example.test/a",
                "pub": datetime(2026, 12, 13, 12, tzinfo=timezone.utc),
                "source": "Example", "desc": ""}
        block = mnu.render_block([item], datetime(2026, 12, 14, 1,
                                                  tzinfo=mnu.ICT),
                                 48, {"feeds": [("feed", "url")]}, "en",
                                 "abc123", sent=self.sent, sent_stale=False)
        self.assertTrue(block.startswith(mnu.BLOCK_BEGIN))
        self.assertTrue(block.endswith(mnu.BLOCK_END))
        self.assertLess(block.index("News sentiment"),
                        block.index("Gold rallies"))
        self.assertIn("market:news-md5:abc123", block)


class SentimentFreshnessTest(unittest.TestCase):
    def setUp(self):
        self.sent = mnu.sentiment_payload(SENT_DOC)

    def test_two_day_boundary(self):
        now = datetime(2026, 12, 15, 12, tzinfo=mnu.ICT)
        self.assertFalse(mnu.sentiment_is_stale(self.sent, now))
        now = datetime(2026, 12, 16, 12, tzinfo=mnu.ICT)
        self.assertTrue(mnu.sentiment_is_stale(self.sent, now))

    def test_missing_or_future_date_is_stale(self):
        now = datetime(2026, 12, 14, 12, tzinfo=mnu.ICT)
        self.assertTrue(mnu.sentiment_is_stale({"assets": {}}, now))
        self.assertTrue(mnu.sentiment_is_stale(
            {"date": "not-a-date", "assets": {}}, now))
        self.assertTrue(mnu.sentiment_is_stale(
            {"date": "2026-12-20", "assets": {}}, now))

    def test_signature_changes_with_score_and_staleness(self):
        fresh = mnu.sentiment_sig(self.sent, False)
        stale = mnu.sentiment_sig(self.sent, True)
        changed = {"date": "2026-12-13", "assets": dict(self.sent["assets"])}
        changed["assets"]["xau"] = dict(changed["assets"]["xau"], score=0.32)
        self.assertNotEqual(fresh, stale)
        self.assertNotEqual(fresh, mnu.sentiment_sig(changed, False))
        self.assertEqual(fresh, mnu.sentiment_sig(self.sent, False))


class PublishSentimentTest(unittest.TestCase):
    def test_full_run_posts_doc_and_history_without_search(self):
        results = {a: {"score": 0.1, "n": 3, "scorer": "lexicon"}
                   for a in ns.ASSETS}
        calls = []
        with patch.object(ns, "_mddb_get_sentiment") as get_prev, \
                patch.object(ns, "_mddb_post",
                             side_effect=lambda path, payload, **kw:
                             calls.append((path, payload)) or {}):
            ns.publish_sentiment(results, "2026-12-14")
        get_prev.assert_not_called()
        self.assertEqual(len(calls), 2)
        path, payload = calls[0]
        self.assertEqual(path, "add")
        self.assertEqual(payload["collection"], "ada-cms-automation")
        self.assertEqual(payload["key"], "market-sentiment")
        body = json.loads(payload["contentMd"])
        self.assertEqual(body["date"], "2026-12-14")
        for asset in ns.ASSETS:
            self.assertEqual(body[asset]["score"], 0.1)
            self.assertEqual(body[asset]["n"], 3)
            self.assertEqual(body[asset]["scorer"], "lexicon")
        # second add: append-only per-date history doc
        hpath, hpayload = calls[1]
        self.assertEqual(hpath, "add")
        self.assertEqual(hpayload["collection"], "ada-cms-automation")
        self.assertEqual(hpayload["key"], "market-sentiment-2026-12-14")
        hbody = json.loads(hpayload["contentMd"])
        self.assertEqual(hbody["date"], "2026-12-14")
        self.assertNotIn("partial", hbody)
        self.assertEqual(hbody["xau"], {"score": 0.1, "n": 3,
                                        "scorer": "lexicon"})
        self.assertEqual(hpayload["meta"]["history_date"], ["2026-12-14"])
        self.assertEqual(hpayload["meta"]["kind"], ["sentiment-history"])
        self.assertEqual(hpayload["meta"]["series"], ["market-sentiment"])

    def test_subset_run_merges_previous_assets(self):
        prev = {"xau": {"score": 0.2, "n": 9, "scorer": "lexicon"},
                "thb": {"score": -0.1, "n": 4, "scorer": "lexicon"}}
        posted = []
        with patch.object(ns, "_mddb_get_sentiment", return_value=prev), \
                patch.object(ns, "_mddb_post",
                             side_effect=lambda path, payload, **kw:
                             posted.append(payload) or {}):
            ns.publish_sentiment({"xau": {"score": 0.3, "n": 10,
                                          "scorer": "llm"}},
                                 "2026-12-14")
        self.assertEqual(len(posted), 2)
        body = json.loads(posted[0]["contentMd"])
        self.assertEqual(body["xau"], {"score": 0.3, "n": 10,
                                       "scorer": "llm"})
        self.assertEqual(body["thb"], prev["thb"])
        self.assertNotIn("set", body)
        # history doc records ONLY what was scored this run — carried-over
        # assets would fabricate that day's values
        hbody = json.loads(posted[1]["contentMd"])
        self.assertTrue(hbody["partial"])
        self.assertEqual(hbody["xau"], {"score": 0.3, "n": 10,
                                        "scorer": "llm"})
        self.assertNotIn("thb", hbody)
        self.assertNotIn("set", hbody)

    def test_history_doc_key_is_per_date(self):
        results = {"xau": {"score": 0.05, "n": 2, "scorer": "lexicon"}}
        keys = []
        with patch.object(ns, "_mddb_post",
                          side_effect=lambda path, payload, **kw:
                          keys.append(payload["key"]) or {}):
            ns.publish_sentiment_history(results, "2026-12-15")
        self.assertEqual(keys, ["market-sentiment-2026-12-15"])


if __name__ == "__main__":
    unittest.main()
