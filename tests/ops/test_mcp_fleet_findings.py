"""mcp-fleet-findings.py consumer contract (card
nesttools-fleet-findings-triage-loop).

Pins the detect->act boundary: only triage.state==open findings with no
triage.card are actionable; severity >= floor auto-cards via board-api
/card (deduped by finding id), below-floor folds into a signature-deduped
/inbox digest. Suppressed/carded findings are never touched.
"""

from __future__ import annotations

import importlib.util
import json
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts/mcp-fleet-findings.py"

spec = importlib.util.spec_from_file_location("mcp_fleet_findings", SCRIPT)
mod = importlib.util.module_from_spec(spec)
sys.modules["mcp_fleet_findings"] = mod
spec.loader.exec_module(mod)


def _finding(fid="mcp-tony-omen-live-probe-fail", severity="warn",
             state="open", card="", servers=("colab-mcp",)):
    return {"id": fid, "host": "tony_omen", "kind": "live-probe-fail",
            "severity": severity,
            "detail": "in-scope declared servers failed the live probe",
            "servers": list(servers),
            "triage": {"state": state, "reason": "", "card": card,
                       "by": "", "until": ""}}


class Actionable(unittest.TestCase):

    def test_open_warn_cards_open_info_digests(self):
        cardable, digest = mod.actionable(
            [_finding(severity="warn"), _finding(
                fid="mcp-idc02-x", severity="info")], "warn")
        self.assertEqual([f["id"] for f in cardable],
                         ["mcp-tony-omen-live-probe-fail"])
        self.assertEqual([f["id"] for f in digest], ["mcp-idc02-x"])

    def test_suppressed_and_carded_never_actionable(self):
        findings = [
            _finding(state="suppressed"),
            _finding(state="carded", card="OPS-1"),
            _finding(state="open", card="OPS-2"),  # card recorded anyway
        ]
        cardable, digest = mod.actionable(findings, "warn")
        self.assertEqual(cardable, [])
        self.assertEqual(digest, [])

    def test_missing_triage_defaults_open(self):
        f = _finding()
        del f["triage"]
        cardable, _ = mod.actionable([f], "warn")
        self.assertEqual(len(cardable), 1)

    def test_floor_critical_leaves_warn_in_digest(self):
        cardable, digest = mod.actionable([_finding(severity="warn")],
                                          "critical")
        self.assertEqual(cardable, [])
        self.assertEqual(len(digest), 1)


class Signature(unittest.TestCase):

    def test_deterministic_and_order_free(self):
        a = _finding()
        b = _finding(fid="mcp-idc02-x", severity="info")
        self.assertEqual(mod.signature([a, b]), mod.signature([b, a]))
        self.assertEqual(mod.signature([a]), mod.signature([dict(a)]))

    def test_server_set_change_breaks_sig(self):
        a = _finding(servers=("colab-mcp",))
        b = _finding(servers=("colab-mcp", "google-home-lan"))
        self.assertNotEqual(mod.signature([a]), mod.signature([b]))

    def test_detail_text_not_in_sig(self):
        a = _finding()
        b = _finding()
        b["detail"] = "completely different wording"
        self.assertEqual(mod.signature([a]), mod.signature([b]))


class MetaAge(unittest.TestCase):

    def test_fresh_and_stale(self):
        from datetime import datetime, timedelta, timezone
        now = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)
        fresh = {"generated_at": (now - timedelta(hours=2)).isoformat()}
        stale = {"generated_at": (now - timedelta(hours=48)).isoformat()}
        self.assertAlmostEqual(mod.meta_age_hours(fresh, now), 2.0)
        self.assertAlmostEqual(mod.meta_age_hours(stale, now), 48.0)
        self.assertIsNone(mod.meta_age_hours({"generated_at": "junk"}, now))


class ConsumerConfig(unittest.TestCase):

    def test_defaults_and_ssot_override(self):
        cfg = mod.consumer_config({})
        self.assertEqual(cfg["floor"], "warn")
        self.assertTrue(cfg["digest"])
        ssot = {"fleet_observation": {"finding_consumer": {
            "card_min_severity": "critical", "digest": False,
            "max_meta_age_hours": 12}}}
        cfg = mod.consumer_config(ssot)
        self.assertEqual(cfg["floor"], "critical")
        self.assertFalse(cfg["digest"])
        self.assertEqual(cfg["max_age_hours"], 12.0)


class FakeBoard:
    """In-memory board-api: cards dict + inbox list."""

    def __init__(self):
        self.cards = {}
        self.inbox = []
        self.posts = []

    def seed_card(self, cid, column="backlog"):
        self.cards[cid] = {"id": cid, "column": column, "comms": []}

    def __call__(self, method, url, body=None, timeout=30):
        # url is f"{BOARD_API}/card/<id>" — strip scheme+host+port
        path = url.split("ts.net:10000", 1)[-1] or "/"
        self.posts.append((method, path))
        if method == "GET" and path.startswith("/card/"):
            cid = path[len("/card/"):]
            if cid in self.cards:
                return {"http": 200, "ok": True,
                        "body": {"ok": True, "card": self.cards[cid]}}
            return {"http": 404, "ok": False, "body": {"error": "not found"}}
        if method == "POST" and path == "/card":
            cid = (body or {}).get("id")
            if cid in self.cards:
                return {"http": 400, "ok": False,
                        "body": {"error": f"card {cid} exists"}}
            self.cards[cid] = {"id": cid,
                               "column": (body or {}).get("column",
                                                          "backlog"),
                               "comms": []}
            return {"http": 200, "ok": True,
                    "body": {"ok": True, "message": f"card {cid} created"}}
        if method == "POST" and path == "/comment":
            cid = (body or {}).get("id")
            if cid in self.cards:
                self.cards[cid]["comms"].append(body.get("text"))
            return {"http": 200, "ok": True, "body": {"ok": True}}
        if method == "POST" and path == "/action":
            cid = (body or {}).get("id")
            if cid in self.cards and (body or {}).get("do") == "move":
                self.cards[cid]["column"] = (body or {}).get("column")
            return {"http": 200, "ok": True, "body": {"ok": True}}
        if method == "POST" and path == "/inbox":
            self.inbox.append(body or {})
            return {"http": 200, "ok": True, "body": {"ok": True}}
        return {"http": 404, "ok": False, "body": {"error": "no route"}}


class EnsureCard(unittest.TestCase):

    def setUp(self):
        self.board = FakeBoard()
        self._orig = mod.http_json
        mod.http_json = self.board
        self.addCleanup(setattr, mod, "http_json", self._orig)
        self.sigs = {}

    def test_create_then_dedup_across_runs(self):
        f = _finding()
        first = mod.ensure_card(f, "2026-12-08T00:00:00+00:00",
                                self.sigs, dry_run=False)
        self.assertEqual(first, "carded")
        self.assertIn("mcp-tony-omen-live-probe-fail", self.board.cards)
        # second run: card exists open, same signature -> untouched
        posts_before = len(self.board.posts)
        second = mod.ensure_card(f, "2026-12-08T00:00:00+00:00",
                                 self.sigs, dry_run=False)
        self.assertEqual(second, "exists-unchanged")
        self.assertEqual(len(self.board.posts), posts_before + 1)  # GET only
        self.assertEqual(len(self.board.cards), 1)

    def test_server_change_comments_once(self):
        f = _finding(servers=("colab-mcp",))
        mod.ensure_card(f, "g", self.sigs, dry_run=False)
        f2 = _finding(servers=("colab-mcp", "google-home-lan"))
        status = mod.ensure_card(f2, "g", self.sigs, dry_run=False)
        self.assertEqual(status, "commented")
        self.assertEqual(len(self.board.cards[
            "mcp-tony-omen-live-probe-fail"]["comms"]), 1)
        # same new set again -> unchanged, no second comment
        status = mod.ensure_card(f2, "g", self.sigs, dry_run=False)
        self.assertEqual(status, "exists-unchanged")
        self.assertEqual(len(self.board.cards[
            "mcp-tony-omen-live-probe-fail"]["comms"]), 1)

    def test_done_card_reopens_on_still_open_finding(self):
        fid = "mcp-tony-omen-live-probe-fail"
        self.board.seed_card(fid, column="done")
        status = mod.ensure_card(_finding(), "g", self.sigs,
                                 dry_run=False)
        self.assertEqual(status, "reopened")
        self.assertEqual(self.board.cards[fid]["column"], "backlog")
        self.assertTrue(self.board.cards[fid]["comms"])

    def test_dry_run_posts_nothing(self):
        status = mod.ensure_card(_finding(), "g", {}, dry_run=True)
        self.assertEqual(status, "would-card")
        self.assertEqual(self.board.cards, {})


class MainEndToEnd(unittest.TestCase):
    """Seeded meta -> two consumer runs -> one card, one digest, dedup."""

    def _write_meta(self, tmp: Path, findings):
        meta = tmp / "meta.yml"
        meta.write_text(json.dumps({
            "node": "mcp-fleet", "generated_at":
            "2999-01-01T00:00:00+00:00",
            "extra": {"findings": findings}}))
        # yaml.safe_load reads JSON fine (JSON is a YAML subset)
        return meta

    def _run(self, argv, board):
        orig_http = mod.http_json
        orig_argv = sys.argv
        mod.http_json = board
        sys.argv = ["mcp-fleet-findings.py"] + argv
        try:
            return mod.main()
        finally:
            mod.http_json = orig_http
            sys.argv = orig_argv

    def test_seeded_finding_cards_and_dedups(self):
        import tempfile
        board = FakeBoard()
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            meta = self._write_meta(tmp, [
                _finding(),                                  # warn -> card
                _finding(fid="mcp-idc02-undeclared-configured",
                         severity="info"),                   # info -> digest
                _finding(fid="mcp-suppressed-x", state="suppressed"),
            ])
            state = tmp / "state.json"
            ssot = tmp / "ssot.yml"
            ssot.write_text("fleet_observation:\n  finding_consumer:\n"
                            "    card_min_severity: warn\n    digest: true\n")
            base = ["--meta", str(meta), "--ssot", str(ssot),
                    "--state", str(state)]

            rc1 = self._run(base + ["--json"], board)
            self.assertEqual(rc1, 0)
            self.assertIn("mcp-tony-omen-live-probe-fail",
                          board.cards)
            self.assertEqual(board.cards[
                "mcp-tony-omen-live-probe-fail"]["column"], "backlog")
            self.assertEqual(len(board.inbox), 1)
            self.assertIn("mcp-idc02-undeclared-configured",
                          board.inbox[0]["text"])
            self.assertNotIn("mcp-suppressed-x",
                             json.dumps(board.inbox[0]))

            # second identical run: card untouched, digest deduped
            rc2 = self._run(base + ["--json"], board)
            self.assertEqual(rc2, 0)
            self.assertEqual(len(board.cards), 1)
            self.assertEqual(len(board.inbox), 1)
            st = json.loads(state.read_text())
            self.assertEqual(st["open"], 2)  # suppressed not counted
            self.assertEqual(st["cardable"], 1)
            self.assertEqual(st["digest"], 1)

    def test_stale_meta_refused(self):
        import tempfile
        board = FakeBoard()
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            meta = tmp / "meta.yml"
            meta.write_text(json.dumps({
                "node": "mcp-fleet",
                "generated_at": "2020-01-01T00:00:00+00:00",
                "extra": {"findings": [_finding()]}}))
            rc = self._run(["--meta", str(meta),
                            "--state", str(tmp / "s.json")], board)
            self.assertEqual(rc, 2)
            self.assertEqual(board.cards, {})
            self.assertEqual(board.inbox, [])

    def test_missing_findings_export_refused(self):
        import tempfile
        board = FakeBoard()
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            meta = tmp / "meta.yml"
            meta.write_text(json.dumps({
                "node": "mcp-fleet",
                "generated_at": "2999-01-01T00:00:00+00:00",
                "extra": {"finding_ids": ["mcp-x"]}}))
            rc = self._run(["--meta", str(meta),
                            "--state", str(tmp / "s.json")], board)
            self.assertEqual(rc, 3)
            self.assertEqual(board.cards, {})


if __name__ == "__main__":
    unittest.main()
