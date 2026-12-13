"""Tests for board-api /backup-heartbeat (card
backup-freshness-heartbeat): producer push heartbeats land in
off-repo latest-per-repo state under their own flock; GET returns the
map the backup-freshness-watch job reads.

Covers do_backup_heartbeat validation (repo slug, ok flag, age_h),
latest-wins overwrite, and an HTTP POST->GET roundtrip on loopback.
"""

from __future__ import annotations

import importlib.util
import json
import tempfile
import threading
import unittest
import urllib.request
import urllib.error
from http.server import ThreadingHTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def _load():
    spec = importlib.util.spec_from_file_location(
        "board_api_backup_hb", REPO / "scripts" / "board" / "board-api.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class DoBackupHeartbeatTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load()
        cls.tmp = tempfile.TemporaryDirectory()
        t = Path(cls.tmp.name)
        cls._saved = {
            "BACKUP_HB_STATE_DIR": cls.mod.BACKUP_HB_STATE_DIR,
            "BACKUP_HB_FILE": cls.mod.BACKUP_HB_FILE,
            "BACKUP_HB_LOCK": cls.mod.BACKUP_HB_LOCK,
        }
        cls.mod.BACKUP_HB_STATE_DIR = t / "hb"
        cls.mod.BACKUP_HB_FILE = cls.mod.BACKUP_HB_STATE_DIR / "heartbeats.json"
        cls.mod.BACKUP_HB_LOCK = t / "hb.lock"

    @classmethod
    def tearDownClass(cls):
        for k, v in cls._saved.items():
            setattr(cls.mod, k, v)
        cls.tmp.cleanup()

    def test_records_and_overwrites_latest(self):
        self.mod.BACKUP_HB_FILE.unlink(missing_ok=True)
        msg = self.mod.do_backup_heartbeat(
            {"repo": "restic-idc03-sdb", "ok": True, "age_h": 5.2,
             "host": "idc03", "unit": "fleet-restic-backup.service"})
        self.assertIn("restic-idc03-sdb", msg)
        view = self.mod.backup_heartbeat_view()
        rec = view["repos"]["restic-idc03-sdb"]
        self.assertTrue(rec["ok"])
        self.assertEqual(rec["age_h"], 5.2)
        self.assertEqual(rec["host"], "idc03")
        self.assertAlmostEqual(rec["at"], __import__("time").time(),
                               delta=60)
        # latest wins wholesale
        self.mod.do_backup_heartbeat(
            {"repo": "restic-idc03-sdb", "ok": False})
        rec = self.mod.backup_heartbeat_view()["repos"]["restic-idc03-sdb"]
        self.assertFalse(rec["ok"])
        self.assertNotIn("age_h", rec)

    def test_repo_slug_required(self):
        for bad in ("", "  ", "Bad Repo!", "x" * 100, "-lead"):
            with self.assertRaises(ValueError, msg=bad):
                self.mod.do_backup_heartbeat({"repo": bad})

    def test_age_h_validation(self):
        for bad in ("abc", -1, float("nan"), float("inf")):
            with self.assertRaises(ValueError, msg=repr(bad)):
                self.mod.do_backup_heartbeat(
                    {"repo": "r1", "age_h": bad})

    def test_truncates_long_fields(self):
        self.mod.do_backup_heartbeat(
            {"repo": "r2", "host": "h" * 500, "unit": "u" * 500})
        rec = self.mod.backup_heartbeat_view()["repos"]["r2"]
        self.assertEqual(len(rec["host"]), 120)


class BackupHeartbeatHttpTest(unittest.TestCase):
    """POST->GET roundtrip through the real handler on loopback."""

    @classmethod
    def setUpClass(cls):
        cls.mod = _load()
        cls.tmp = tempfile.TemporaryDirectory()
        t = Path(cls.tmp.name)
        cls._saved = {
            "BACKUP_HB_STATE_DIR": cls.mod.BACKUP_HB_STATE_DIR,
            "BACKUP_HB_FILE": cls.mod.BACKUP_HB_FILE,
            "BACKUP_HB_LOCK": cls.mod.BACKUP_HB_LOCK,
            "CARDS_JSON": cls.mod.CARDS_JSON,
            "LIVENESS_DISABLED": cls.mod.LIVENESS_DISABLED,
        }
        cls.mod.BACKUP_HB_STATE_DIR = t / "hb"
        cls.mod.BACKUP_HB_FILE = cls.mod.BACKUP_HB_STATE_DIR / "heartbeats.json"
        cls.mod.BACKUP_HB_LOCK = t / "hb.lock"
        cls.mod.CARDS_JSON = t / "cards.json"
        cls.mod.CARDS_JSON.write_text(json.dumps(
            {"generated": "t", "page_version": 1, "columns": [],
             "cards": []}))
        cls.mod.LIVENESS_DISABLED = True
        srv = cls.mod.BoardAPIHTTPServer(("127.0.0.1", 0), cls.mod.H)
        cls.port = srv.server_address[1]
        cls.th = threading.Thread(target=srv.serve_forever, daemon=True)
        cls.th.start()
        cls.srv = srv

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        for k, v in cls._saved.items():
            setattr(cls.mod, k, v)
        cls.tmp.cleanup()

    def _req(self, path, body=None):
        url = f"http://127.0.0.1:{self.port}{path}"
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(
            url, data=data,
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_post_then_get_roundtrip(self):
        st, payload = self._req("/backup-heartbeat", {
            "repo": "secrets-backup-idc03", "ok": True, "age_h": 2.5,
            "host": "idc03", "unit": "secrets-backup.service"})
        self.assertEqual(st, 200)
        self.assertTrue(payload.get("ok"))
        st, payload = self._req("/backup-heartbeat")
        self.assertEqual(st, 200)
        rec = payload["repos"]["secrets-backup-idc03"]
        self.assertTrue(rec["ok"])
        self.assertEqual(rec["unit"], "secrets-backup.service")

    def test_bad_repo_rejected(self):
        st, payload = self._req("/backup-heartbeat", {"repo": "BAD!"})
        self.assertEqual(st, 400)
        self.assertIn("error", payload)


if __name__ == "__main__":
    unittest.main()
