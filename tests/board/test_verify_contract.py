"""Tests for the verify: contract (OPS-1893 /
goal-driven-auto-closeout-pipeline).

Covers scripts/board/verify_contract.py (shape validation + close
gates), board-api do_verify_close (the /verify-close result door), and
the goals.py ssot-check kind. No network, no repo writes — cards are
plain dicts, comms land in-memory.
"""

from __future__ import annotations

import importlib.util
import os
import sys
import unittest
from pathlib import Path

os.environ["BOARD_API_COMMIT"] = "0"

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "board"))
sys.path.insert(0, str(REPO / "scripts" / "lib"))

import verify_contract as vc  # noqa: E402
import goals as goallib       # noqa: E402


def _load(name: str):
    spec = importlib.util.spec_from_file_location(
        name.replace("-", "_"), REPO / "scripts" / "board" / name)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _card(**kw):
    c = {"id": "t-card", "column": "review",
         "action": {"type": "dispatch", "status": "done",
                    "verified": True, "lane": "free_lane"},
         "verify": {"checks": [{"id": "a",
                                "check": "file-exists /tmp"}],
                    "deploy_hosts": []}}
    c.update(kw)
    return c


class TestNormalize(unittest.TestCase):
    def test_prose_passthrough(self):
        blk, errs = vc.validate_verify("run the thing")
        self.assertIsNone(blk)
        self.assertEqual(errs, [])

    def test_structured_ok(self):
        blk, errs = vc.validate_verify({
            "checks": [{"id": "a", "check": "file-exists /tmp"},
                       {"id": "b",
                        "check": "ssot-check x.yml has top.key"}],
            "deploy_hosts": ["idc03"]})
        self.assertEqual(errs, [])
        self.assertEqual(len(blk["checks"]), 2)
        self.assertEqual(blk["deploy_hosts"], ["idc03"])

    def test_bare_list_shorthand(self):
        blk, errs = vc.validate_verify(
            [{"id": "a", "check": "file-exists /tmp"}])
        self.assertEqual(errs, [])
        self.assertEqual(blk["deploy_hosts"], [])

    def test_bad_shapes_rejected(self):
        for raw in ({"checks": []}, {"checks": [{"id": "a"}]},
                    {"checks": [{"id": "a", "check": "ship it"}]},
                    42, {"checks": [{"id": "a",
                                     "check": "file-exists /tmp"}],
                         "deploy_hosts": "idc03"}):
            blk, errs = vc.validate_verify(raw)
            self.assertIsNone(blk, raw)
            self.assertTrue(errs, raw)


class TestCloseGate(unittest.TestCase):
    def test_green_path(self):
        ok, why = vc.close_gate(_card())
        self.assertTrue(ok, why)

    def test_prose_not_ours(self):
        ok, why = vc.close_gate(_card(verify="prose"))
        self.assertFalse(ok)

    def test_lane_gate(self):
        c = _card()
        c["action"]["lane"] = "paid_frontier"
        ok, why = vc.close_gate(c)
        self.assertFalse(ok)
        self.assertIn("auto_close_lanes", why)

    def test_recoverability_gate(self):
        for rec in ("R3", "R4"):
            ok, why = vc.close_gate(_card(recoverability=rec))
            self.assertFalse(ok)
            self.assertIn(rec, why)

    def test_merge_required(self):
        c = _card()
        c["action"]["verified"] = False
        self.assertFalse(vc.close_gate(c)[0])

    def test_open_request_blocks(self):
        c = _card(requests=[{"id": "q", "status": "open"}])
        ok, why = vc.close_gate(c)
        self.assertFalse(ok)
        self.assertIn("q", why)

    def test_review_kind_gate(self):
        self.assertFalse(vc.close_gate(_card(review_kind="decide"))[0])


class TestDoVerifyClose(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load("board-api.py")

    def _results(self, ok=True):
        return [{"id": "a", "ok": ok, "evidence": "evidence-x",
                 "at": "2026-12-06T00:00:00+00:00"}]

    def test_all_green_closes(self):
        card = _card()
        msg = self.mod.do_verify_close(
            card, {"id": "t-card", "from": "verify-closeout",
                   "results": self._results(True)}, "verify-closeout")
        self.assertIn("closed", msg)
        self.assertEqual(card["column"], "done")
        self.assertEqual(card["action"]["status"], "done")
        self.assertEqual(card["auto_close"]["by"], "verify-closeout")
        texts = [c.get("text", "") for c in card.get("comms") or []]
        self.assertTrue(any("[verify]" in t and "green" in t
                            for t in texts), texts)

    def test_fail_holds_review_never_done(self):
        card = _card(column="doing")
        msg = self.mod.do_verify_close(
            card, {"id": "t-card", "from": "verify-closeout",
                   "results": self._results(False)}, "verify-closeout")
        self.assertIn("held", msg)
        self.assertEqual(card["column"], "review")
        texts = [c.get("text", "") for c in card.get("comms") or []]
        self.assertTrue(any("FAILED" in t for t in texts), texts)
        # same failure signature -> no duplicate comms
        n = len(card.get("comms") or [])
        self.mod.do_verify_close(
            card, {"id": "t-card", "from": "verify-closeout",
                   "results": self._results(False)}, "verify-closeout")
        self.assertEqual(len(card.get("comms") or []), n)

    def test_lane_gate_holds_without_close(self):
        card = _card()
        card["action"]["lane"] = "paid_frontier"
        msg = self.mod.do_verify_close(
            card, {"id": "t-card", "from": "verify-closeout",
                   "results": self._results(True)}, "verify-closeout")
        self.assertIn("held", msg)
        self.assertEqual(card["column"], "review")
        self.assertNotIn("auto_close", card)

    def test_missing_declared_check_rejected(self):
        card = _card()
        card["verify"]["checks"].append(
            {"id": "b", "check": "file-exists /tmp"})
        with self.assertRaises(ValueError):
            self.mod.do_verify_close(
                card, {"id": "t-card", "from": "verify-closeout",
                       "results": self._results(True)},
                "verify-closeout")

    def test_prose_card_rejected(self):
        card = _card(verify="prose criterion")
        with self.assertRaises(ValueError):
            self.mod.do_verify_close(
                card, {"id": "t-card", "from": "verify-closeout",
                       "results": self._results(True)},
                "verify-closeout")


class TestSsotCheck(unittest.TestCase):
    def test_parse_and_run(self):
        spec = goallib.parse_check("ssot-check foo.yml has a.b")
        self.assertEqual(spec, ("ssot-check", "foo.yml", "a.b"))
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "x.yml"
            p.write_text("a:\n  b: 1\n")
            r = goallib.run_goal(
                {"id": "s", "check": f"ssot-check {p} has a.b"}, cwd=td)
            self.assertTrue(r["ok"], r)
            r = goallib.run_goal(
                {"id": "s", "check": f"ssot-check {p} has a.c"}, cwd=td)
            self.assertFalse(r["ok"])


if __name__ == "__main__":
    unittest.main()
