"""GET /fleet-vitals — board4 fleet dock host-vitals column.

The endpoint tails ~/.local/state/fleet-vitals.jsonl — the snapshot the
fleet-status producer appends once per render — so the board's 30s poll
stays a cheap file read (card board4-fleet-dock-add-per-host-vitals).

Covers fleet_vitals_view() parsing (compact producer keys d/m/l/f/u/o/
rb/s -> named fields), snapshot age + stale flagging, and the missing/
empty/corrupt degradation paths; plus the do_GET route over loopback.
"""

from __future__ import annotations

import importlib.util
import json
import tempfile
import threading
import unittest
import urllib.request
import urllib.error
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]


def _load():
    spec = importlib.util.spec_from_file_location(
        "board_api_fleet_vitals", REPO / "scripts" / "board" / "board-api.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _snap(at: datetime, hosts: dict) -> str:
    """One producer-shaped jsonl line: compact per-host keys."""
    return json.dumps({
        "at": at.isoformat(timespec="seconds"),
        "v": {h: {"d": 41, "m": 63, "l": 0.42, "f": 0, "u": "12d3h",
                  "o": 3, "rb": 0, "s": 1}
              for h in hosts},
    })


class FleetVitalsViewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load()
        cls.tmp = tempfile.TemporaryDirectory()
        cls.snap = Path(cls.tmp.name) / "fleet-vitals.jsonl"
        cls._saved = cls.mod.FLEET_VITALS_FILE
        cls.mod.FLEET_VITALS_FILE = cls.snap

    @classmethod
    def tearDownClass(cls):
        cls.mod.FLEET_VITALS_FILE = cls._saved
        cls.tmp.cleanup()

    def setUp(self):
        if self.snap.exists():
            self.snap.unlink()

    def view(self):
        return self.mod.fleet_vitals_view()

    def test_missing_file_is_data_not_error(self):
        r = self.view()
        self.assertTrue(r["ok"])
        self.assertEqual(r["hosts"], {})
        self.assertTrue(r["stale"])
        self.assertIn("note", r)

    def test_last_line_wins_and_keys_expand(self):
        old = _snap(datetime.now(timezone.utc) - timedelta(days=2),
                    ["old-host"])
        new = _snap(datetime.now(timezone.utc), ["tony-dell", "idc03"])
        self.snap.write_text(old + "\n" + new + "\n")
        r = self.view()
        self.assertTrue(r["ok"])
        self.assertFalse(r["stale"])
        self.assertIsInstance(r["age_s"], int)
        self.assertEqual(sorted(r["hosts"]), ["idc03", "tony-dell"])
        h = r["hosts"]["tony-dell"]
        self.assertEqual(h["load"], 0.42)
        self.assertEqual(h["mem_avail"], 63)
        self.assertEqual(h["disk"], 41)
        self.assertEqual(h["failed"], 0)
        self.assertEqual(h["uptime"], "12d3h")
        self.assertEqual(h["upgradable"], 3)
        self.assertFalse(h["reboot"])
        self.assertEqual(h["sw_behind"], 1)

    def test_stale_snapshot_flagged(self):
        at = datetime.now(timezone.utc) - timedelta(days=3)
        self.snap.write_text(_snap(at, ["tony-dell"]) + "\n")
        r = self.view()
        self.assertTrue(r["ok"])
        self.assertTrue(r["stale"])
        self.assertGreater(r["age_s"], 3 * 86400 - 60)

    def test_naive_at_assumes_producer_tz(self):
        at = (datetime.now(timezone.utc) - timedelta(hours=1)) \
            .replace(tzinfo=None)
        self.snap.write_text(json.dumps({
            "at": at.isoformat(timespec="seconds"),
            "v": {"mn01": {"d": 10, "m": 50, "l": 0.1}}}) + "\n")
        r = self.view()
        self.assertTrue(r["ok"])
        # naive stamp read as ICT (+07) -> ~8h old, still fresh
        self.assertFalse(r["stale"])
        self.assertGreater(r["age_s"], 7 * 3600)

    def test_corrupt_last_line_errors_soft(self):
        self.snap.write_text('{"at":"2026-12-31T07:35:00+07:00","v":{}}\n'
                             "not-json\n")
        r = self.view()
        self.assertFalse(r["ok"])
        self.assertIn("unparseable", r["error"])

    def test_empty_file_notes_not_errors(self):
        self.snap.write_text("")
        r = self.view()
        self.assertTrue(r["ok"])
        self.assertEqual(r["hosts"], {})
        self.assertIn("note", r)

    def _cadence_file(self, interval_s: int, age_s: int,
                      n: int = 8) -> None:
        """n snapshot lines `interval_s` apart, newest `age_s` old."""
        now = datetime.now(timezone.utc)
        lines = []
        for i in range(n):
            at = now - timedelta(seconds=age_s + (n - 1 - i) * interval_s)
            lines.append(_snap(at, ["tony-dell"]))
        self.snap.write_text("\n".join(lines) + "\n")

    def test_high_cadence_tightens_stale_window(self):
        """30-min producer (chaba-fleet-vitals): stale_after_s drops to
        ~3x cadence and a 2h-old tail dims instead of coasting fresh
        under the 26h daily ceiling."""
        self._cadence_file(interval_s=1800, age_s=2 * 3600)
        r = self.view()
        self.assertTrue(r["ok"])
        self.assertEqual(r["stale_after_s"], 5400)
        self.assertTrue(r["stale"])
        self.assertGreater(r["age_s"], 5400)

    def test_daily_cadence_keeps_ceiling(self):
        """24h producer: 3x cadence exceeds the cap, so stale_after_s
        stays at FLEET_VITALS_STALE_S and a 3h-old tail is fresh."""
        self._cadence_file(interval_s=86400, age_s=3 * 3600)
        r = self.view()
        self.assertTrue(r["ok"])
        self.assertEqual(r["stale_after_s"], self.mod.FLEET_VITALS_STALE_S)
        self.assertFalse(r["stale"])

    def test_cadence_floor_bounds_tight_producers(self):
        """A sub-20min cadence floors stale_after_s at 1h — one missed
        run must not dim the column."""
        self._cadence_file(interval_s=300, age_s=2 * 3600)
        r = self.view()
        self.assertTrue(r["ok"])
        self.assertEqual(r["stale_after_s"], 3600)
        self.assertTrue(r["stale"])


class FleetVitalsRouteTest(unittest.TestCase):
    """do_GET /fleet-vitals over loopback — same fixture style as
    test_board_api_reads.GetRoutingTest but minimal (the route touches
    no card state)."""

    @classmethod
    def setUpClass(cls):
        cls.mod = _load()
        cls.tmp = tempfile.TemporaryDirectory()
        cls._saved = {
            "FLEET_VITALS_FILE": cls.mod.FLEET_VITALS_FILE,
            "CARDS_JSON": cls.mod.CARDS_JSON,
            "CARD_DIR": cls.mod.CARD_DIR,
            "LOCK": cls.mod.LOCK,
        }
        cls.mod.LOCK = Path(cls.tmp.name) / "board-api.lock"
        cls.mod.CARDS_JSON = Path(cls.tmp.name) / "cards.json"
        cls.mod.CARDS_JSON.write_text(json.dumps(
            {"generated": "t", "page_version": 1,
             "columns": [], "cards": []}))
        cls.mod.CARD_DIR = Path(cls.tmp.name) / "cards"
        cls.mod.CARD_DIR.mkdir()
        cls.vitals = Path(cls.tmp.name) / "fleet-vitals.jsonl"
        cls.vitals.write_text(_snap(
            datetime.now(timezone.utc), ["con01"]) + "\n")
        cls.mod.FLEET_VITALS_FILE = cls.vitals
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), cls.mod.H)
        cls.port = cls.srv.server_address[1]
        cls.th = threading.Thread(target=cls.srv.serve_forever,
                                  daemon=True)
        cls.th.start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        for k, v in cls._saved.items():
            setattr(cls.mod, k, v)
        cls.tmp.cleanup()

    def get(self, path):
        url = f"http://127.0.0.1:{self.port}{path}"
        try:
            with urllib.request.urlopen(url, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_route_returns_snapshot(self):
        st, body = self.get("/fleet-vitals")
        self.assertEqual(st, 200)
        self.assertTrue(body["ok"])
        self.assertIn("con01", body["hosts"])
        self.assertEqual(body["hosts"]["con01"]["disk"], 41)


if __name__ == "__main__":
    unittest.main()
