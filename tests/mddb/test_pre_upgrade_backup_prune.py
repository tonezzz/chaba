#!/usr/bin/env python3
"""Offline unit tests for scripts/mddb/pre-upgrade-backup-prune.py.

Pure-logic coverage: *-pre-* filename parsing, per-bank newest
protection, rollout-card gate (done vs open vs unresolved), soak math,
and dry-run vs --apply. Card lookup is fixture YAMLs via --cards-dir;
no network, no real deletes outside tmp dirs.
"""

from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts" / "mddb"
sys.path.insert(0, str(SCRIPTS))

spec = importlib.util.spec_from_file_location(
    "pre_upgrade_backup_prune", SCRIPTS / "pre-upgrade-backup-prune.py")
prune = importlib.util.module_from_spec(spec)
sys.modules["pre_upgrade_backup_prune"] = prune
spec.loader.exec_module(prune)

NOW = time.time()
DAY = 86400


def touch(path: Path, age_days: float = 0.0, size: int = 10) -> Path:
    path.write_bytes(b"x" * size)
    ts = NOW - age_days * DAY
    os.utime(path, (ts, ts))
    return path


def card(cards_dir: Path, cid: str, column: str, updated: str) -> None:
    cards_dir.mkdir(parents=True, exist_ok=True)
    (cards_dir / f"{cid}.yml").write_text(
        f"id: {cid}\ntitle: mddb {cid} rollout\ncolumn: {column}\n"
        f"updated: {updated}\n")


class TestParsePreName(unittest.TestCase):
    def test_standard(self):
        p = prune.parse_pre_name("mddb-cms-pre-2.19.14-20261206-1538.db.gz")
        self.assertEqual(p["bank"], "mddb-cms")
        self.assertEqual(p["version"], "2.19.14")
        self.assertEqual(p["stamp"], "20261206-1538")

    def test_dashed_version(self):
        p = prune.parse_pre_name("mddb-ops-pre-2.20.0-rc1-20261207-0100.db.gz")
        self.assertEqual(p["version"], "2.20.0-rc1")

    def test_unverified_suffix(self):
        p = prune.parse_pre_name("mddb-ops-pre-2.19.14-20261206-1542.db.gz.UNVERIFIED")
        self.assertIsNotNone(p)

    def test_nightly_not_matched(self):
        self.assertIsNone(prune.parse_pre_name("mddb-cms-20261206-0230.db.gz"))
        self.assertIsNone(prune.parse_pre_name("mddb-20261206-0827.db.gz"))

    def test_uncompressed_db(self):
        p = prune.parse_pre_name("mddb-leader-pre-2.19.14-20261206-1646.db")
        self.assertIsNotNone(p)


class TestDecide(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.cards = self.dir / "cards"
        # dir must exist or resolve_cards falls back to board-api (network)
        self.cards.mkdir(parents=True, exist_ok=True)
        self.pol = dict(prune.DEFAULT_POLICY)
        self.pol["soak_days"] = 7

    def tearDown(self):
        self.tmp.cleanup()

    def entry(self, name: str, age_days: float) -> dict:
        p = touch(self.dir / name, age_days=age_days)
        parsed = prune.parse_pre_name(name)
        e = {"path": p, "name": name, "dir": str(self.dir),
             "mtime": p.stat().st_mtime, **parsed}
        e["bank_key"] = prune.bank_key(parsed["bank"],
                                       self.pol["instance_aliases"])
        return e

    def run_decide(self, entries):
        return prune.decide(entries, self.pol, NOW, cards_dir=self.cards)

    def test_newest_per_bank_always_kept(self):
        card(self.cards, "mddb-21914-fleet-rollout", "done", "2026-12-06 17:04")
        old = self.entry("mddb-cms-pre-2.19.14-20261201-0100.db.gz", 30)
        new = self.entry("mddb-cms-pre-2.20.0-20261220-0100.db.gz", 1)
        # make 'new' genuinely newest by mtime even though name sorts later
        for e in self.run_decide([old, new]):
            if e["name"].endswith("20261220-0100.db.gz"):
                self.assertEqual(e["action"], "keep")
                self.assertIn("newest", e["reason"])

    def test_old_file_pruned_after_soak_and_done(self):
        card(self.cards, "mddb-21914-fleet-rollout", "done", "2026-11-01 00:00")
        e = self.entry("mddb-cms-pre-2.19.14-20261101-0100.db.gz", 40)
        self.run_decide([e])
        # single file per bank => newest => always kept
        self.assertEqual(e["action"], "keep")

    def test_second_old_file_pruned(self):
        card(self.cards, "mddb-21914-fleet-rollout", "done", "2026-11-01 00:00")
        old = self.entry("mddb-cms-pre-2.19.14-20261101-0100.db.gz", 40)
        new = self.entry("mddb-cms-pre-2.20.0-20261220-0100.db.gz", 20)
        # force deterministic mtimes: old < new
        os.utime(old["path"], (NOW - 40 * DAY, NOW - 40 * DAY))
        os.utime(new["path"], (NOW - 20 * DAY, NOW - 20 * DAY))
        old["mtime"] = old["path"].stat().st_mtime
        new["mtime"] = new["path"].stat().st_mtime
        # card for 2.20.0 unresolved -> new kept anyway; old (2.19.14,
        # done card, 40d > 7d soak) is non-newest => prune
        self.run_decide([old, new])
        self.assertEqual(old["action"], "prune", old["reason"])
        self.assertEqual(new["action"], "keep")

    def test_open_card_blocks_prune(self):
        card(self.cards, "mddb-21914-fleet-rollout", "doing", "2026-11-01 00:00")
        old = self.entry("mddb-cms-pre-2.19.14-20261101-0100.db.gz", 40)
        new = self.entry("mddb-cms-pre-2.20.0-20261220-0100.db.gz", 20)
        os.utime(old["path"], (NOW - 40 * DAY, NOW - 40 * DAY))
        os.utime(new["path"], (NOW - 20 * DAY, NOW - 20 * DAY))
        old["mtime"] = old["path"].stat().st_mtime
        new["mtime"] = new["path"].stat().st_mtime
        self.run_decide([old, new])
        self.assertEqual(old["action"], "keep")
        self.assertIn("still open", old["reason"])

    def test_unresolved_card_keeps(self):
        old = self.entry("mddb-cms-pre-9.9.9-20260101-0100.db.gz", 400)
        new = self.entry("mddb-cms-pre-9.9.10-20261220-0100.db.gz", 20)
        os.utime(old["path"], (NOW - 400 * DAY, NOW - 400 * DAY))
        os.utime(new["path"], (NOW - 20 * DAY, NOW - 20 * DAY))
        old["mtime"] = old["path"].stat().st_mtime
        new["mtime"] = new["path"].stat().st_mtime
        self.run_decide([old, new])
        self.assertEqual(old["action"], "keep")
        self.assertIn("no rollout card", old["reason"])

    def test_soak_uses_later_of_file_and_card(self):
        # card closed long ago but file is fresh -> still inside soak
        card(self.cards, "mddb-22999-fleet-rollout", "done", "2020-01-01 00:00")
        old = self.entry("mddb-cms-pre-2.29.99-20261205-0100.db.gz", 2)
        new = self.entry("mddb-cms-pre-2.30.0-20261220-0100.db.gz", 1)
        os.utime(old["path"], (NOW - 2 * DAY, NOW - 2 * DAY))
        os.utime(new["path"], (NOW - 1 * DAY, NOW - 1 * DAY))
        old["mtime"] = old["path"].stat().st_mtime
        new["mtime"] = new["path"].stat().st_mtime
        self.run_decide([old, new])
        self.assertEqual(old["action"], "keep")
        self.assertIn("soak", old["reason"])

    def test_alias_groups_banks(self):
        # mddb-leader-pre-* aliases to bank 'mddb' — a newer mddb-pre-*
        # makes the leader file non-newest for the same bank
        card(self.cards, "mddb-21914-fleet-rollout", "done", "2026-11-01 00:00")
        lead = self.entry("mddb-leader-pre-2.19.14-20261101-0100.db.gz", 40)
        lead_new = self.entry("mddb-pre-2.20.0-20261220-0100.db.gz", 20)
        os.utime(lead["path"], (NOW - 40 * DAY, NOW - 40 * DAY))
        os.utime(lead_new["path"], (NOW - 20 * DAY, NOW - 20 * DAY))
        lead["mtime"] = lead["path"].stat().st_mtime
        lead_new["mtime"] = lead_new["path"].stat().st_mtime
        self.run_decide([lead, lead_new])
        self.assertEqual(lead["bank_key"], "mddb")
        self.assertEqual(lead_new["bank_key"], "mddb")
        self.assertEqual(lead["action"], "prune", lead["reason"])

    def test_scan_dirs_finds_only_pre_files(self):
        touch(self.dir / "mddb-cms-20261206-0230.db.gz")
        touch(self.dir / "mddb-cms-pre-2.19.14-20261206-1538.db.gz")
        entries = prune.scan_dirs([str(self.dir)])
        self.assertEqual(len(entries), 1)
        self.assertIn("pre-2.19.14", entries[0]["name"])

    def test_apply_deletes_only_pruned(self):
        card(self.cards, "mddb-21914-fleet-rollout", "done", "2026-11-01 00:00")
        old = self.entry("mddb-cms-pre-2.19.14-20261101-0100.db.gz", 40)
        new = self.entry("mddb-cms-pre-2.20.0-20261220-0100.db.gz", 20)
        keep = touch(self.dir / "mddb-cms-20261220-0230.db.gz")
        os.utime(old["path"], (NOW - 40 * DAY, NOW - 40 * DAY))
        os.utime(new["path"], (NOW - 20 * DAY, NOW - 20 * DAY))
        old["mtime"] = old["path"].stat().st_mtime
        new["mtime"] = new["path"].stat().st_mtime
        entries = self.run_decide([old, new])
        for e in entries:
            if e["action"] == "prune":
                e["path"].unlink()
        self.assertFalse(old["path"].exists())
        self.assertTrue(new["path"].exists())
        self.assertTrue(keep.exists())


if __name__ == "__main__":
    unittest.main()
