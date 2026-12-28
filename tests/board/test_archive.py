"""Unit tests for board-api /action do=archive (KNB-1178): eligibility
gate (done + action.verified + age) and the cards/archive/ file move.
"""

from __future__ import annotations

import datetime as dt
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

os.environ["BOARD_API_COMMIT"] = "0"

REPO = Path(__file__).resolve().parents[2]


def _load():
    spec = importlib.util.spec_from_file_location(
        "board_api", REPO / "scripts" / "board" / "board-api.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _card(column="done", verified=True, updated=None):
    return {
        "id": "test-card",
        "title": "t",
        "column": column,
        "updated": updated or (dt.datetime.now()
                               - dt.timedelta(days=10)).strftime(
                                   "%Y-%m-%d %H:%M"),
        "action": {"status": "done", "verified": verified},
        "comms": [],
    }


class DoArchiveTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load()

    def test_archives_verified_old_done(self):
        msg = self.mod.do_archive(_card(), "devin")
        self.assertIn("archived", msg)

    def test_rejects_unverified(self):
        with self.assertRaises(ValueError):
            self.mod.do_archive(_card(verified=False), "devin")

    def test_rejects_non_done_column(self):
        with self.assertRaises(ValueError):
            self.mod.do_archive(_card(column="review"), "devin")

    def test_rejects_fresh_card(self):
        fresh = (dt.datetime.now() - dt.timedelta(days=1)).strftime(
            "%Y-%m-%d %H:%M")
        with self.assertRaises(ValueError):
            self.mod.do_archive(_card(updated=fresh), "devin")

    def test_rejects_bad_timestamp(self):
        with self.assertRaises(ValueError):
            self.mod.do_archive(_card(updated="not-a-date"), "devin")

    def test_cap_archives_unverified_old_done(self):
        card = _card(verified=False)
        msg = self.mod.do_archive(card, "devin", cap=True)
        self.assertIn("archived", msg)
        self.assertIn("card cap", card["comms"][-1]["text"])

    def test_cap_still_rejects_non_done_and_fresh(self):
        with self.assertRaises(ValueError):
            self.mod.do_archive(_card(column="backlog", verified=False),
                                "devin", cap=True)
        fresh = (dt.datetime.now() - dt.timedelta(days=1)).strftime(
            "%Y-%m-%d %H:%M")
        with self.assertRaises(ValueError):
            self.mod.do_archive(_card(verified=False, updated=fresh),
                                "devin", cap=True)

    def test_cap_skips_unanswered_request(self):
        card = _card(verified=False)
        card["requests"] = [{"id": "r1", "ask": "?"}]
        with self.assertRaises(ValueError):
            self.mod.do_archive(card, "devin", cap=True)

    def test_cap_skips_archive_exempt_field(self):
        card = _card(verified=False)
        card["archive_exempt"] = True
        with self.assertRaises(ValueError):
            self.mod.do_archive(card, "devin", cap=True)

    def test_cap_skips_eval_fixture_tag(self):
        card = _card(verified=False)
        card["tags"] = ["eval", "fixture", "eval-fixture"]
        with self.assertRaises(ValueError):
            self.mod.do_archive(card, "devin", cap=True)

    def test_exempt_blocks_verified_pass_too(self):
        # never-archive is durable: the verified sweep must not take an
        # exempt card either (fixture-archive-guard-durable-flag)
        card = _card(verified=True)
        card["archive_exempt"] = True
        with self.assertRaises(ValueError):
            self.mod.do_archive(card, "devin")
        card2 = _card(verified=True)
        card2["tags"] = ["eval-fixture"]
        with self.assertRaises(ValueError):
            self.mod.do_archive(card2, "devin")

    def test_min_days_override_lets_recovery_pass_age_fresh_stamps(self):
        fresh = (dt.datetime.now() - dt.timedelta(days=1)).strftime(
            "%Y-%m-%d %H:%M")
        with self.assertRaises(ValueError):
            self.mod.do_archive(_card(updated=fresh), "devin")
        self.assertIn("archived", self.mod.do_archive(
            _card(updated=fresh), "devin", min_days=0))

    def test_min_days_override_keeps_verified_and_column_gates(self):
        with self.assertRaises(ValueError):
            self.mod.do_archive(_card(verified=False), "devin", min_days=0)
        with self.assertRaises(ValueError):
            self.mod.do_archive(_card(column="review"), "devin", min_days=0)

    def test_accepts_date_only_and_iso8601_timestamps(self):
        date_only = (dt.datetime.now() - dt.timedelta(days=10)).strftime(
            "%Y-%m-%d")
        self.assertIn("archived", self.mod.do_archive(
            _card(updated=date_only), "devin"))
        iso_ts = (dt.datetime.now(dt.timezone.utc)
                  - dt.timedelta(days=10)).isoformat().replace("+00:00", "Z")
        self.assertIn("archived", self.mod.do_archive(
            _card(updated=iso_ts), "devin"))
        card_created = _card(updated="")
        card_created["created"] = date_only
        self.assertIn("archived", self.mod.do_archive(card_created, "devin"))


class RetireTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load()

    def test_retire_preserves_history_and_sets_safe_backlog_state(self):
        card = _card(column="doing", verified=False)
        card["action"]["status"] = "failed"
        card["requests"] = [{"id": "decision-1", "ask": "keep?"}]
        original_requests = list(card["requests"])

        msg = self.mod.do_retire(card, "devin", " YOLO paused for now ")

        self.assertIn("without marking done", msg)
        self.assertEqual(card["column"], "backlog")
        self.assertEqual(card["action"]["status"], "idle")
        self.assertEqual(card["retired"]["from_column"], "doing")
        self.assertEqual(card["retired"]["action_status"], "failed")
        self.assertEqual(card["retired"]["reason"], "YOLO paused for now")
        self.assertEqual(card["requests"], original_requests)
        self.assertIn("retired from doing", card["comms"][-1]["text"])

    def test_retire_rejects_blank_or_running_work(self):
        with self.assertRaisesRegex(ValueError, "needs a reason"):
            self.mod.do_retire(_card(column="backlog"), "devin", " ")
        card = _card(column="doing")
        card["action"]["status"] = "running"
        with self.assertRaisesRegex(ValueError, "running work"):
            self.mod.do_retire(card, "devin", "pause")

    def test_retired_card_unarchives_to_backlog_idle(self):
        card = _card(column="doing", verified=False)
        card["action"]["status"] = "failed"
        self.mod.do_retire(card, "devin", "paused")

        msg = self.mod.do_unarchive(card, "tony")

        self.assertEqual(msg, "unarchived to backlog")
        self.assertEqual(card["column"], "backlog")
        self.assertEqual(card["action"]["status"], "idle")
        self.assertNotIn("retired", card)

    def test_completed_retirement_unarchives_to_done(self):
        card = _card(column="done", verified=True)
        msg = self.mod.do_retire(card, "devin", "project paused")
        self.assertEqual(card["column"], "done")
        self.assertEqual(card["action"]["status"], "done")
        self.assertEqual(card["retired"]["action_status"], "done")

        self.assertEqual(self.mod.do_unarchive(card, "tony"),
                         "unarchived to done")
        self.assertEqual(card["column"], "done")
        self.assertTrue(card["action"]["verified"])
        self.assertNotIn("retired", card)


class SweepPlanTest(unittest.TestCase):
    """archive-done.py plan(): verified first, then oldest done to cap."""

    def _sweep(self, td):
        os.environ["KANBAN_CARD_DIR"] = td
        spec = importlib.util.spec_from_file_location(
            "archive_done", REPO / "scripts" / "board" / "archive-done.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_cap_takes_oldest_verified_done_only(self):
        # Verified-only cap pass (Tony 2026-12-25, 80dc7dba14d): unverified
        # done cards are never cap-archived — over-cap boards stay over
        # cap. A verified card too fresh for the verified pass but older
        # than cap_days is the only cap-eligible shape.
        with tempfile.TemporaryDirectory() as td:
            def put(cid, **kw):
                c = _card(**kw)
                c["id"] = cid
                Path(td, f"{cid}.yml").write_text(yaml.safe_dump(c))
            old = lambda d: (dt.datetime.now() - dt.timedelta(days=d)
                             ).strftime("%Y-%m-%d %H:%M")
            put("v-cap", verified=True, updated=old(40))
            put("v-mid", verified=True, updated=old(2))
            put("u-old", verified=False, updated=old(40))
            put("u-mid", verified=False, updated=old(20))
            put("live", column="backlog", verified=False)
            mod = self._sweep(td)
            try:
                total, verified, capped = mod.plan(
                    7.0, 2, cap_days=1.0, auto_days=7.0)
            finally:
                os.environ.pop("KANBAN_CARD_DIR", None)
            self.assertEqual(total, 5)
            self.assertEqual([c["id"] for c in verified], ["v-cap"])
            self.assertEqual([c["id"] for c in capped], ["v-mid"])

    def test_exempt_cards_never_plan_on_either_pass(self):
        with tempfile.TemporaryDirectory() as td:
            def put(cid, **kw):
                extra = {k: kw.pop(k) for k in
                         ("tags", "archive_exempt", "requests") if k in kw}
                c = _card(**kw)
                c.update(extra)
                c["id"] = cid
                Path(td, f"{cid}.yml").write_text(yaml.safe_dump(c))
            old = lambda d: (dt.datetime.now() - dt.timedelta(days=d)
                             ).strftime("%Y-%m-%d %H:%M")
            put("fx-tag", verified=False, updated=old(40),
                tags=["eval-fixture"])
            put("fx-field", verified=True, updated=old(40),
                archive_exempt=True)
            put("v-old", verified=True, updated=old(40))
            put("u-old", verified=False, updated=old(20))
            mod = self._sweep(td)
            try:
                total, verified, capped = mod.plan(7.0, 0)
            finally:
                os.environ.pop("KANBAN_CARD_DIR", None)
            self.assertEqual(total, 4)
            self.assertEqual([c["id"] for c in verified], ["v-old"])
            # verified-only cap pass: u-old is unverified (never
            # cap-archived) and the exempt verified card stays out too
            self.assertEqual(capped, [])

    def test_request_carries_days_to_the_write_door(self):
        with tempfile.TemporaryDirectory() as td:
            os.environ["KANBAN_CARD_DIR"] = td
            mod = self._sweep(td)
            try:
                with mock.patch.object(mod.urllib.request, "urlopen") as op:
                    reply = mock.MagicMock()
                    reply.__enter__.return_value.read.return_value = b"{}"
                    op.return_value = reply
                    mod.archive("v1", False, days=2.0)
                    req = op.call_args[0][0]
                    body = json.loads(req.data)
            finally:
                os.environ.pop("KANBAN_CARD_DIR", None)
            self.assertEqual(body["min_days"], 2.0)
            self.assertEqual(body["do"], "archive")
            self.assertNotIn("cap", body)

    def test_scan_parses_date_only_iso_and_skips_invalid(self):
        with tempfile.TemporaryDirectory() as td:
            def put(cid, **kw):
                c = _card(**kw)
                c["id"] = cid
                Path(td, f"{cid}.yml").write_text(yaml.safe_dump(c))
            date_only = (dt.datetime.now() - dt.timedelta(days=10)).strftime(
                "%Y-%m-%d")
            iso_ts = (dt.datetime.now(dt.timezone.utc)
                      - dt.timedelta(days=9)).isoformat().replace("+00:00", "Z")
            put("d-only", updated=date_only)
            put("iso", updated=iso_ts)
            put("bad", updated="not-a-date")
            mod = self._sweep(td)
            try:
                total, aged, bad = mod._scan_all(7.0)
            finally:
                os.environ.pop("KANBAN_CARD_DIR", None)
            self.assertEqual(total, 3)
            self.assertEqual(bad, 1)
            self.assertEqual([c["id"] for c in aged], ["d-only", "iso"])

    def test_cap_days_and_auto_days_floors(self):
        with tempfile.TemporaryDirectory() as td:
            def put(cid, **kw):
                extra = {k: kw.pop(k) for k in
                         ("tags", "archive_exempt", "requests") if k in kw}
                c = _card(**kw)
                c.update(extra)
                c["id"] = cid
                Path(td, f"{cid}.yml").write_text(yaml.safe_dump(c))
            ago = lambda d: (dt.datetime.now() - dt.timedelta(days=d)
                             ).strftime("%Y-%m-%d %H:%M")
            put("timer-alert-old", verified=True, updated=ago(3))
            put("job-auto-old", verified=True, updated=ago(2.5))
            put("cms-auto-fresh", verified=True, updated=ago(1))
            put("norm-v-2d", verified=True, updated=ago(2.2))
            put("norm-u-2d", verified=False, updated=ago(2.1))
            put("norm-u-fresh", verified=False, updated=ago(0.5))
            put("open-req", verified=False, updated=ago(3),
                requests=[{"id": "r1", "ask": "?"}])
            put("exempt", verified=False, updated=ago(4), archive_exempt=True)
            mod = self._sweep(td)
            try:
                total, verified, capped = mod.plan(
                    7.0, 4, cap_days=1.0, auto_days=2.0)
            finally:
                os.environ.pop("KANBAN_CARD_DIR", None)
            self.assertEqual(total, 8)
            self.assertEqual([c["id"] for c in verified],
                             ["timer-alert-old", "job-auto-old"])
            self.assertTrue(all(c["min_days"] == 2.0 and not c["cap"]
                                for c in verified))
            # over = 8 - 2 - 4 = 2 -> verified-only cap picks oldest
            # remaining verified >= 1.0d (norm-v-2d, cms-auto-fresh);
            # norm-u-2d is unverified and can never be cap-archived
            self.assertEqual([c["id"] for c in capped],
                             ["norm-v-2d", "cms-auto-fresh"])
            self.assertTrue(all(c["min_days"] == 1.0 and c["cap"]
                                for c in capped))


class ArchiveMoveTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load()

    def test_move_writes_archive_copy_and_removes_source(self):
        with tempfile.TemporaryDirectory() as td:
            cards = Path(td) / "cards"
            cards.mkdir()
            src = cards / "test-card.yml"
            src.write_text(yaml.safe_dump(_card()))
            card = yaml.safe_load(src.read_text())
            self.mod.do_archive(card, "devin")  # handler order: gate, then move
            self.mod._archive_move(src, card)
            dest = cards / "archive" / "test-card.yml"
            self.assertFalse(src.exists())
            self.assertTrue(dest.exists())
            moved = yaml.safe_load(dest.read_text())
            self.assertEqual(moved["id"], "test-card")
            self.assertTrue(moved["comms"])  # archive comms line landed


class UnarchiveTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load()

    def test_unarchive_restores_to_cards_dir(self):
        with tempfile.TemporaryDirectory() as td:
            cards = Path(td) / "cards"
            adir = cards / "archive"
            adir.mkdir(parents=True)
            src = adir / "test-card.yml"
            src.write_text(yaml.safe_dump(_card()))
            card = yaml.safe_load(src.read_text())
            self.mod.do_unarchive(card, "devin")
            self.mod._unarchive_move(src, card)
            dest = cards / "test-card.yml"
            self.assertFalse(src.exists())
            self.assertTrue(dest.exists())
            moved = yaml.safe_load(dest.read_text())
            self.assertTrue(moved["comms"])

    def test_do_unarchive_rejects_wrong_column(self):
        with self.assertRaises(ValueError):
            self.mod.do_unarchive(_card(column="review"), "devin")


if __name__ == "__main__":
    unittest.main()
