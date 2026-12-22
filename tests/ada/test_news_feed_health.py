"""Unit tests for news-feed-health.py (card news-feed-health-monitor):
feed floor/flag logic, event-driven handling, streak state, and the
source-diversity stats over news_headlines_*.jsonl."""

from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def load(name, rel):
    spec = importlib.util.spec_from_file_location(name, REPO / rel)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


nfh = load("news_feed_health", "scripts/ada/news-feed-health.py")

NOW = datetime(2026, 12, 14, 6, 0, tzinfo=timezone.utc)
CUTOFF = NOW - timedelta(days=7)


def feed_stats(**kw):
    name = kw.get("name", "t")
    base = {"key": f"wp:{name}", "group": "registry", "name": name,
            "url": "u", "total": 10, "n_window": 5, "usable": 5,
            "err": None, "event": False, "floor": 3, "zero_flag": 0,
            "no_empty_check": False}
    base.update(kw)
    return base


class FetchItemsTest(unittest.TestCase):
    def test_rss_items_and_pub(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "f.xml"
            p.write_text(
                '<?xml version="1.0"?><rss version="2.0"><channel>'
                "<title>t</title>"
                "<item><title>One</title><link>http://a/1</link>"
                "<pubDate>Sun, 13 Dec 2026 10:00:00 GMT</pubDate>"
                "<description>hello &lt;b&gt;world&lt;/b&gt;</description>"
                "<source>Pub</source></item>"
                "</channel></rss>")
            items, err = nfh.fetch_items(f"file://{p}")
        self.assertIsNone(err)
        self.assertEqual(len(items), 1)
        it = items[0]
        self.assertEqual(it["title"], "One")
        self.assertEqual(it["source"], "Pub")
        self.assertIn("hello", it["desc"])
        self.assertNotIn("<b>", it["desc"])
        self.assertIsNotNone(it["pub"])

    def test_fetch_error_returns_err(self):
        orig = nfh.RETRY_BACKOFF
        nfh.RETRY_BACKOFF = ()
        try:
            items, err = nfh.fetch_items("http://127.0.0.1:9/nope.xml")
        finally:
            nfh.RETRY_BACKOFF = orig
        self.assertEqual(items, [])
        self.assertTrue(err)


class RegistryFeedTest(unittest.TestCase):
    def test_window_and_require_counts(self):
        fresh = (NOW - timedelta(days=1)).strftime(
            "%a, %d %b %Y %H:%M:%S GMT")
        old = (NOW - timedelta(days=30)).strftime(
            "%a, %d %b %Y %H:%M:%S GMT")
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "f.xml"
            p.write_text(
                '<?xml version="1.0"?><rss version="2.0"><channel>'
                "<title>t</title>"
                f"<item><title>gold up</title><link>http://a/1</link>"
                f"<pubDate>{fresh}</pubDate><description>gold news</description>"
                "</item>"
                f"<item><title>cats</title><link>http://a/2</link>"
                f"<pubDate>{fresh}</pubDate><description>cats</description>"
                "</item>"
                f"<item><title>gold old</title><link>http://a/3</link>"
                f"<pubDate>{old}</pubDate><description>gold</description>"
                "</item>"
                "</channel></rss>")
            orig = nfh.fetch_items
            nfh.fetch_items = lambda url: orig(f"file://{p}")
            try:
                st = nfh.check_registry_feed(
                    {"name": "t", "url": "u", "require": "gold"},
                    CUTOFF, 3)
            finally:
                nfh.fetch_items = orig
        self.assertEqual(st["total"], 3)
        self.assertEqual(st["n_window"], 2)   # old item excluded
        self.assertEqual(st["usable"], 1)     # require=gold

    def test_event_feed_has_no_floor(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "f.xml"
            p.write_text('<?xml version="1.0"?><rss version="2.0">'
                         "<channel><title>t</title></channel></rss>")
            orig = nfh.fetch_items
            nfh.fetch_items = lambda url: orig(f"file://{p}")
            try:
                ev = nfh.check_registry_feed(
                    {"name": "e", "url": "u", "event_driven": True},
                    CUTOFF, 3)
                act = nfh.check_registry_feed(
                    {"name": "a", "url": "u"}, CUTOFF, 3)
            finally:
                nfh.fetch_items = orig
        self.assertIsNone(ev["floor"])
        self.assertEqual(act["floor"], 3)


class EvaluateTest(unittest.TestCase):
    def test_flags(self):
        state = {}
        rows = [
            feed_stats(name="ok", usable=10),
            feed_stats(name="low", usable=1),
            feed_stats(name="err", err="HTTP 500", usable=0),
            feed_stats(name="empty", usable=0, total=0),
            feed_stats(name="event", usable=0, total=100, event=True,
                       floor=None),
        ]
        nfh.evaluate(rows, state, "2026-12-14T06:00:00+07:00")
        by = {r["name"]: r for r in rows}
        self.assertEqual(by["ok"]["flags"], [])
        self.assertTrue(any("low-yield" in f for f in by["low"]["flags"]))
        self.assertTrue(any("fetch-error" in f for f in by["err"]["flags"]))
        self.assertTrue(any("empty-feed" in f for f in by["empty"]["flags"]))
        self.assertEqual(by["event"]["flags"], [])
        self.assertEqual(by["event"]["zero_streak"], 1)
        self.assertEqual(by["ok"]["zero_streak"], 0)

    def test_zero_flag_checks_threshold(self):
        state = {}
        row = feed_stats(name="z", usable=0, zero_flag=3)
        for _ in range(2):
            nfh.evaluate([row], state, "t")
        self.assertFalse(any("zero" in f for f in row["flags"]))
        nfh.evaluate([row], state, "t")
        self.assertTrue(any("zero 3" in f for f in row["flags"]))

    def test_min_weekly_zero_disables_floor(self):
        state = {}
        row = feed_stats(name="off", usable=0, floor=0)
        nfh.evaluate([row], state, "t")
        self.assertFalse(any("low-yield" in f for f in row["flags"]))


class DiversityTest(unittest.TestCase):
    def _write_jsonl(self, d):
        p = Path(d) / "news_headlines_2026-12.jsonl"
        today = datetime.now().astimezone().strftime("%Y-%m-%d")
        rows = []
        for i in range(12):
            rows.append({"date": today, "asset": "xau",
                         "title": f"gold story {i}",
                         "source": "Facebook" if i < 8 else f"Pub{i}",
                         "score": 0})
        for i in range(5):
            rows.append({"date": today, "asset": "thb",
                         "title": f"baht story {i}",
                         "source": f"ThaiPub{i}", "score": 0})
        old = (datetime.now().astimezone().date()
               - timedelta(days=30)).isoformat()
        rows.append({"date": old, "asset": "set", "title": "ancient",
                     "source": "OldPub", "score": 0})
        p.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
        return p

    def test_diversity_counts_and_flags(self):
        with tempfile.TemporaryDirectory() as d:
            self._write_jsonl(d)
            div = nfh.diversity_stats(d, 7)
        xau = div["assets"]["xau"]
        self.assertEqual(xau["n"], 12)
        self.assertEqual(xau["distinct"], 5)  # Facebook + Pub8..11
        self.assertAlmostEqual(xau["top1_share"], 8 / 12)
        thb = div["assets"]["thb"]
        self.assertEqual(thb["n"], 5)
        self.assertEqual(thb["distinct"], 5)
        self.assertNotIn("set", div["assets"])  # outside window

    def test_diversity_missing_dir(self):
        div = nfh.diversity_stats("/nonexistent-dir", 7)
        self.assertEqual(div["assets"], {})


class RenderTest(unittest.TestCase):
    def test_comment_is_compact_and_lists_flags(self):
        rows = [feed_stats(name="bad", usable=0, err="boom", floor=3)]
        nfh.evaluate(rows, {}, "t")
        div = {"cutoff": "2026-12-07", "assets": {
            "xau": {"n": 20, "distinct": 15, "top1": ("Livemint", 4),
                    "top1_share": 0.2, "top3_share": 0.5,
                    "social_share": 0.0}}}
        text = nfh.card_comment(rows, [], div, 7)
        self.assertIn("1 flagged", text)
        self.assertIn("FLAG bad", text)
        self.assertIn("xau n=20", text)
        self.assertLess(len(text), 1800)


if __name__ == "__main__":
    unittest.main()
