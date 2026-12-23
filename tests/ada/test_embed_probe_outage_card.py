"""Regression test for MEM-2986: embed-probe must file ONE board card
after N consecutive vector-search failures (the 2026-12-22 idc03 reboot
left the embed path dead ~30min with only a transition ops-event).

Covers scripts/ada/embed-probe.py _track_outage/_file_outage_card:
- streak below ALERT_AFTER_FAILS files nothing
- reaching the threshold files exactly one /card POST
- further failures while still down do not re-file (alerted latch)
- a recovery (ok=True) resets the latch so a NEW outage re-alerts
"""
from __future__ import annotations

import importlib.util
import io
import json
import tempfile
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "ada" / "embed-probe.py"

spec = importlib.util.spec_from_file_location("embed_probe", SCRIPT)
ep = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ep)


class _Resp:
    def __init__(self, payload):
        self._b = json.dumps(payload).encode()

    def read(self):
        return self._b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class TrackOutageCardingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self._saved = (ep.DOWN_STATE, ep.BOARD_API, ep.ALERT_AFTER_FAILS)
        ep.DOWN_STATE = str(Path(self.tmp.name) / "down.json")
        ep.BOARD_API = "http://board-api.test:8787"
        ep.ALERT_AFTER_FAILS = 2
        self.posts = []

        def fake_urlopen(req, timeout=30, **kw):
            self.posts.append((req.full_url, req.data))
            return _Resp({"ok": True, "ref": "card-test-1"})

        patcher = mock.patch.object(urllib.request, "urlopen", fake_urlopen)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self._restore)

    def _restore(self):
        ep.DOWN_STATE, ep.BOARD_API, ep.ALERT_AFTER_FAILS = self._saved

    def test_card_filed_once_after_threshold_and_resets_on_recovery(self):
        ep._track_outage(False, "fail 1")
        self.assertEqual(self.posts, [])

        ep._track_outage(False, "fail 2")
        card_posts = [p for p in self.posts if p[0].endswith("/card")]
        self.assertEqual(len(card_posts), 1)
        body = json.loads(card_posts[0][1])
        self.assertIn("embed-path outage", body["title"])
        self.assertIn("fail 2", body["spec"])

        # Still down — alerted latch must suppress re-filing.
        ep._track_outage(False, "fail 3")
        self.assertEqual(
            len([p for p in self.posts if p[0].endswith("/card")]), 1)

        # Recovery resets; a fresh outage re-alerts after N fails.
        ep._track_outage(True, "recovered")
        ep._track_outage(False, "new fail 1")
        self.assertEqual(
            len([p for p in self.posts if p[0].endswith("/card")]), 1)
        ep._track_outage(False, "new fail 2")
        self.assertEqual(
            len([p for p in self.posts if p[0].endswith("/card")]), 2)

    def test_card_write_failure_does_not_set_alerted_latch(self):
        def boom(req, timeout=30, **kw):
            raise OSError("board-api down")

        with mock.patch.object(urllib.request, "urlopen", boom):
            ep._track_outage(False, "fail 1")
            ep._track_outage(False, "fail 2")
        st = json.loads(Path(ep.DOWN_STATE).read_text())
        self.assertEqual(st["streak"], 2)
        self.assertFalse(st.get("alerted"))


if __name__ == "__main__":
    unittest.main()
