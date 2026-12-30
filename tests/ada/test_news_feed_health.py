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


class LabPoolCountsTest(unittest.TestCase):
    def _write(self, d):
        today = datetime.now().astimezone().strftime("%Y-%m-%d")
        old = (datetime.now().astimezone().date()
               - timedelta(days=30)).isoformat()
        rows = [
            {"date": today, "asset": "xau", "lang": "en",
             "title": "a", "source": "s"},
            {"date": today, "asset": "xau", "lang": "en",
             "title": "b", "source": "s"},
            {"date": today, "asset": "xau", "lang": "th",
             "title": "c", "source": "s"},
            {"date": today, "asset": "thb", "title": "d",
             "source": "s"},                      # lang defaults en
            {"date": old, "asset": "set", "lang": "en",
             "title": "ancient", "source": "s"},   # outside window
            {"date": today, "asset": "set", "lang": "th",
             "title": "e", "source": "s"},
        ]
        p = Path(d) / "news_headlines_2026-12.jsonl"
        p.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
        return p

    def test_pool_counts_and_expected_union(self):
        with tempfile.TemporaryDirectory() as d:
            self._write(d)
            res = nfh.lab_pool_counts(
                d, 7, {"xau:en", "xau:th", "thb:en", "thb:th",
                      "set:en", "set:th", "xau:zz"})
        self.assertEqual(res["pools"]["xau:en"], 2)
        self.assertEqual(res["pools"]["xau:th"], 1)
        self.assertEqual(res["pools"]["thb:en"], 1)
        self.assertEqual(res["pools"]["set:th"], 1)
        self.assertEqual(res["pools"]["set:en"], 0)   # expected, zero
        self.assertEqual(res["pools"]["thb:th"], 0)
        self.assertEqual(res["pools"]["xau:zz"], 0)
        self.assertNotIn("set:en-old", res["pools"])

    def test_missing_dir_skips(self):
        res = nfh.lab_pool_counts("/nonexistent-dir", 7, {"xau:en"})
        self.assertIn("skipped", res)


class ExpectedPoolsTest(unittest.TestCase):
    def test_pools_from_assets(self):
        class NS:
            ASSETS = {
                "xau": {"feeds": [{"lang": "en"}, {"lang": "th"}]},
                "thb": {"feeds": [{"lang": "en"}, {"lang": "th"}]},
                "set": {"feeds": [{"lang": "en"}]},
            }
        pools = nfh.lab_expected_pools(NS)
        self.assertEqual(pools, {"xau:en", "xau:th", "thb:en",
                                 "thb:th", "set:en"})


class WpProducedCountsTest(unittest.TestCase):
    def test_pagination_counts_and_digest_exclusion(self):
        posts_p1 = [
            {"slug": "n-aaa", "meta": {"source_feed": "feed-a"}},
            {"slug": "d-bbb", "meta": {"source_feed": "a+b"}},
            {"slug": "n-ccc", "meta": {}},
        ]
        posts_p2 = [
            {"slug": "n-ddd", "meta": {"source_feed": "feed-a"}},
            {"slug": "n-eee", "meta": {"source_feed": "feed-b"}},
        ]
        pages = {1: (posts_p1, "2"), 2: (posts_p2, "2")}

        class Resp:
            def __init__(self, posts, total_pages):
                self._body = json.dumps(posts).encode()
                self.headers = {"X-WP-TotalPages": total_pages}

            def read(self):
                return self._body

        calls = []

        def fake_urlopen(req, timeout=None):
            calls.append(req.full_url)
            page = int([p for p in req.full_url.split("page=")][-1])
            return Resp(*pages[page])

        with tempfile.TemporaryDirectory() as d:
            env = Path(d) / "wp.env"
            env.write_text("WP_SITE_URL=https://wp.example/wp\n"
                           "WP_APP_USER=u\nWP_APP_PASSWORD=p w\n")
            orig = nfh.urllib.request.urlopen
            nfh.urllib.request.urlopen = fake_urlopen
            try:
                res = nfh.wp_produced_counts(
                    "2026-12-23T00:00:00+00:00", env_path=str(env))
            finally:
                nfh.urllib.request.urlopen = orig
        self.assertEqual(len(calls), 2)          # paginated to end
        self.assertEqual(res["total"], 4)        # d- parent excluded
        self.assertEqual(res["digests"], 1)
        self.assertEqual(res["counts"]["feed-a"], 2)
        self.assertEqual(res["counts"]["feed-b"], 1)
        self.assertEqual(res["counts"]["?"], 1)  # missing meta bucket
        self.assertFalse(res["truncated"])

    def test_missing_env_skips(self):
        res = nfh.wp_produced_counts("2026-12-23T00:00:00+00:00",
                                     env_path="/nonexistent/x.env")
        self.assertIn("skipped", res)


class ProducedRowsTest(unittest.TestCase):
    def test_rows_and_streak_flags(self):
        feeds = [{"name": "feed-a", "url": "u"},
                 {"name": "gn-flood-x", "url": "u",
                  "event_driven": True}]
        wp_res = {"counts": {"feed-a": 5}, "total": 5, "digests": 0,
                  "pages": 1, "truncated": False}
        lab_res = {"pools": {"xau:en": 0, "thb:en": 9},
                   "files": 1, "cutoff": "2026-12-23"}
        rows = nfh.build_produced_rows(wp_res, lab_res, feeds)
        by = {r["name"]: r for r in rows}
        self.assertEqual(by["feed-a"]["count"], 5)
        self.assertEqual(by["gn-flood-x"]["count"], 0)  # unseen -> 0
        self.assertTrue(by["gn-flood-x"]["event"])
        self.assertEqual(by["xau:en"]["scope"], "lab")
        state = {}
        # window 1: xau:en zero -> streak 1, no flag (threshold 2)
        nfh.evaluate_produced(rows, state, "t1")
        self.assertFalse(by["xau:en"]["flags"])
        self.assertEqual(by["xau:en"]["zero_streak"], 1)
        # event feed zero streaks but never flags without zero_flag
        self.assertFalse(by["gn-flood-x"]["flags"])
        self.assertEqual(by["gn-flood-x"]["zero_streak"], 1)
        # window 2: still zero -> flag
        nfh.evaluate_produced(rows, state, "t2")
        self.assertTrue(any("zero-produced 2" in f
                            for f in by["xau:en"]["flags"]))
        self.assertFalse(by["gn-flood-x"]["flags"])
        # recovery resets
        lab_res["pools"]["xau:en"] = 3
        rows = nfh.build_produced_rows(wp_res, lab_res, feeds)
        nfh.evaluate_produced(rows, state, "t3")
        by = {r["name"]: r for r in rows}
        self.assertEqual(by["xau:en"]["zero_streak"], 0)
        self.assertFalse(by["xau:en"]["flags"])

    def test_skipped_scope_adds_no_rows(self):
        rows = nfh.build_produced_rows(
            {"skipped": "no wp env"}, {"skipped": "no dir"}, [])
        self.assertEqual(rows, [])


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
