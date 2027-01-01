"""Unit tests for the 2026-12-31 Kanban processing lanes restructure:
- report_triage auto-stages ops-bounded-report (no task-class-rejected)
- lane_envelope_fallback supports antigravity + devin scope fallback + clear_lane
- do_move(col='review') clears zombie action.status='queued'
- _apply_classify_at_queue diverts claude_route -> antigravity when claude is down
- queue_unclaimable_warn flags bare executor=opencode without lane_envelope
- lane-reclass-sweep includes antigravity in POOL_EXECUTORS and respects ready pools
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ["BOARD_API_COMMIT"] = "0"

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "board"))


def _load(name: str):
    if not name.endswith(".py"):
        name += ".py"
    spec = importlib.util.spec_from_file_location(
        "lr_" + name[:-3].replace("-", "_"),
        REPO / "scripts" / "board" / name)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class LanesRestructureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dr = _load("dispatch_repos")
        cls.api = _load("board-api")
        cls.api.dr = cls.dr
        cls.sweep = _load("lane-reclass-sweep")

    def setUp(self):
        self.api.CARD_DIR = Path("/tmp/nonexistent")
        self.api.now = lambda: "2026-12-31T11:00:00Z"
        self.api.comms_add = lambda card, frm, text: card.setdefault(
            "comms", []).append({"from": frm, "text": text})
        self.api.save = lambda p, c: None
        self.api.queue_starve_warn = lambda c: ""
        self.api.queue_unclaimable_warn = lambda c: ""
        self.api.HOST = "localhost"

    def test_report_triage_stages_ops_bounded_report(self):
        card = {
            "id": "ops-triage-1",
            "title": "weekly host health report",
            "spec": "collect host facts and write the report",
            "column": "backlog",
            "action": {
                "type": "dispatch",
                "lane": "free_lane",
                "task_class": "report_triage",
            },
        }
        plan, reason = self.dr._lane_envelope_plan(card, "free_lane", REPO)
        self.assertEqual(reason, "")
        self.assertIsNotNone(plan)
        self.assertEqual(plan["envelope"]["profile"], "ops-bounded-report")
        self.assertEqual(plan["envelope"]["task_class"], "report")
        self.assertEqual(plan["action"]["task_class"], "report_triage")
        self.assertEqual(plan["action"]["executor"], "opencode")

    def test_fallback_selects_antigravity_and_respects_scope_guard(self):
        bounded = {
            "id": "c-mut",
            "title": "install the weekly report collector",
            "spec": "install the collector in chaba and run unittest",
            "column": "backlog",
            "action": {"type": "dispatch", "lane": "free_lane"},
        }
        fb = self.dr.lane_envelope_fallback(
            bounded, "free_lane", REPO, default_executor="antigravity")
        self.assertIsNotNone(fb)
        self.assertEqual(fb["executor"], "antigravity")

        deploy = {
            "id": "c-dep",
            "title": "deploy the service to prod",
            "spec": "deploy and restart the daemon in production",
            "column": "backlog",
            "action": {"type": "dispatch", "lane": "free_lane"},
        }
        fb2 = self.dr.lane_envelope_fallback(
            deploy, "free_lane", REPO, default_executor="antigravity")
        self.assertIsNotNone(fb2)
        self.assertEqual(fb2["executor"], "devin")

    def test_do_move_review_clears_queued_zombie(self):
        card = {
            "id": "z1",
            "column": "backlog",
            "action": {
                "type": "dispatch",
                "status": "queued",
                "queued_at": 1798621513,
                "runner": "idc02",
                "task_id": "t-1",
                "attempts": 1,
            },
        }
        res = self.api.do_move(card, {"column": "review"}, frm="devin")
        self.assertEqual(res, "moved to review")
        self.assertEqual(card["column"], "review")
        self.assertEqual(card["action"]["status"], "idle")
        self.assertNotIn("queued_at", card["action"])
        self.assertNotIn("runner", card["action"])
        self.assertNotIn("task_id", card["action"])
        self.assertEqual(card["action"]["attempts"], 1)

    def test_queue_diverts_claude_route_to_antigravity_when_claude_down(self):
        card = {
            "id": "ag1",
            "title": "Fix flaky parser bug",
            "spec": "fix the bug in scripts/x.py and run pytest tests/test_x.py",
            "column": "backlog",
            "action": {"type": "dispatch"},
        }
        with patch.object(self.api, "BOARD_AGY_AUTO_ROUTE", True), patch.object(
            self.api, "_executor_pool_live",
            side_effect=lambda ex: ex == "antigravity",
        ):
            res = self.api.do_action(card, "queue", "devin")
        self.assertTrue(res.startswith("queued"), res)
        self.assertEqual(card["action"]["executor"], "antigravity")
        self.assertEqual(card["action"]["executor_source"], "queue")
        self.assertEqual(card["action"]["task_class"], "repo_fix")
        self.assertTrue(any("claude pool unavailable" in c["text"]
                            for c in card["comms"]))

    def test_queue_fallback_clears_free_lane_and_sets_executor_source(self):
        card = {
            "id": "fb1",
            "title": "install the weekly report collector",
            "spec": "install the collector and write the report",
            "column": "backlog",
            "action": {"type": "dispatch", "lane": "free_lane"},
        }
        with patch.object(self.api, "BOARD_AGY_AUTO_ROUTE", True), patch.object(
            self.api, "_executor_pool_live",
            side_effect=lambda ex: ex == "antigravity",
        ):
            res = self.api.do_action(card, "queue", "devin")
        self.assertTrue(res.startswith("queued"), res)
        self.assertEqual(card["action"]["executor"], "antigravity")
        self.assertEqual(card["action"]["executor_source"], "queue")
        self.assertNotIn("lane", card["action"])

    def test_executor_tier_up_includes_antigravity(self):
        self.assertEqual(self.dr.EXECUTOR_TIER_UP.get("antigravity"), "devin")

    def test_sweep_includes_antigravity_and_respects_ready_pools(self):
        self.assertIn("antigravity", self.sweep.POOL_EXECUTORS)
        card = {
            "id": "sw1",
            "title": "Fix flaky parser bug",
            "spec": "fix the bug in scripts/x.py and run pytest tests/test_x.py",
            "column": "backlog",
            "action": {"type": "dispatch"},
        }
        with patch.object(self.sweep, "AGY_AUTO", True):
            ex, why = self.sweep.resolved_executor(
                card, ready_pools={"antigravity": 1, "claude": 0}, brakes=set())
        self.assertEqual(ex, "antigravity")
        self.assertIn("claude-divert", why)

    def test_agy_auto_route_disabled_by_default(self):
        card = {
            "id": "ag-off",
            "title": "Fix flaky parser bug",
            "spec": "fix the bug in scripts/x.py and run pytest tests/test_x.py",
            "column": "backlog",
            "action": {"type": "dispatch"},
        }
        with patch.object(self.api, "BOARD_AGY_AUTO_ROUTE", False), patch.object(
            self.api, "_executor_pool_live",
            side_effect=lambda ex: ex == "antigravity",
        ):
            res = self.api.do_action(card, "queue", "devin")
        self.assertTrue(res.startswith("queued"), res)
        self.assertNotEqual(card["action"].get("executor"), "antigravity")

    def test_agy_explicit_pin_still_queues(self):
        card = {
            "id": "ag-pin",
            "title": "Quick fix",
            "spec": "fix one bug",
            "column": "backlog",
            "action": {"type": "dispatch", "executor": "antigravity"},
        }
        with patch.object(self.api, "BOARD_AGY_AUTO_ROUTE", False):
            res = self.api.do_action(card, "queue", "devin")
        self.assertTrue(res.startswith("queued"), res)
        self.assertEqual(card["action"]["executor"], "antigravity")

    def test_agy_lane_gate_concurrency_and_daily_cap(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            qf = Path(td) / "agy-lane-quota.json"
            with patch.object(self.api, "READY_STATE_DIR", Path(td)), \
                 patch.object(self.api, "AGY_QUOTA_FILE", qf), \
                 patch.object(self.api, "BRAKE_FILE",
                              Path(td) / "fleet-brake.json"), \
                 patch.object(self.api, "AGY_LANE_CONCURRENCY_CAP", 2), \
                 patch.object(self.api, "AGY_LANE_DAILY_CAP", 2), \
                 patch.object(self.api, "_ready_load", return_value={"hosts": {}}):
                why, _ = self.api._agy_lane_gate_check([], now_ts=1798700000)
                self.assertEqual(why, "")
                cards = [
                    {"id": "a1", "action": {"executor": "antigravity", "status": "running"}},
                    {"id": "a2", "action": {"executor": "antigravity", "status": "running"}},
                ]
                why, _ = self.api._agy_lane_gate_check(cards, now_ts=1798700000)
                self.assertIn("concurrency_cap", why)
                self.api._agy_lane_record_claim(now_ts=1798700000)
                self.api._agy_lane_record_claim(now_ts=1798700000)
                why, _ = self.api._agy_lane_gate_check([], now_ts=1798700000)
                self.assertIn("daily_cap", why)
                # Next ICT day resets daily counter
                why, _ = self.api._agy_lane_gate_check([], now_ts=1798700000 + 86400)
                self.assertEqual(why, "")

    def test_agy_lane_gate_fleet_brake_and_token_meter(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            qf = tdp / "agy-lane-quota.json"
            bf = tdp / "fleet-brake.json"
            bf.write_text(json.dumps({"families": {
                "antigravity": {"until": 1798700000 + 3600,
                                "sig": "quota exceeded", "source": "quota"}}}))
            with patch.object(self.api, "READY_STATE_DIR", tdp), \
                 patch.object(self.api, "AGY_QUOTA_FILE", qf), \
                 patch.object(self.api, "BRAKE_FILE", bf), \
                 patch.object(self.api, "AGY_LANE_CONCURRENCY_CAP", 0), \
                 patch.object(self.api, "AGY_LANE_DAILY_CAP", 0), \
                 patch.object(self.api, "AGY_LANE_DAILY_TOKEN_CAP", 0), \
                 patch.object(self.api, "_ready_load", return_value={"hosts": {}}):
                why, meta = self.api._agy_lane_gate_check([], now_ts=1798700000)
                self.assertIn("fleet brake", why)
                self.assertEqual(meta["brake_until"], 1798700000 + 3600)
                # brake expiry reopens the lane
                bf.write_text(json.dumps({"families": {
                    "antigravity": {"until": 1798700000 - 1}}}))
                why, _ = self.api._agy_lane_gate_check([], now_ts=1798700000)
                self.assertEqual(why, "")

    def test_agy_lane_gate_token_high_water_and_usage_door(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            qf = tdp / "agy-lane-quota.json"
            bf = tdp / "fleet-brake.json"
            bf.write_text("{}")
            with patch.object(self.api, "READY_STATE_DIR", tdp), \
                 patch.object(self.api, "AGY_QUOTA_FILE", qf), \
                 patch.object(self.api, "BRAKE_FILE", bf), \
                 patch.object(self.api, "AGY_LANE_CONCURRENCY_CAP", 0), \
                 patch.object(self.api, "AGY_LANE_DAILY_CAP", 0), \
                 patch.object(self.api, "AGY_LANE_DAILY_TOKEN_CAP", 1000), \
                 patch.object(self.api, "AGY_LANE_QUOTA_HIGH_WATER", 0.5), \
                 patch.object(self.api, "_ready_load", return_value={"hosts": {}}), \
                 patch("time.time", return_value=1798700000.0):
                # meter accumulates via do_agy_usage; below high-water passes
                # (time.time pinned so do_agy_usage's implicit clock lands
                # on the same ICT day as the gate's now_ts — real-clock
                # writes day-rollover-reset under fixed now_ts checks)
                self.api.do_agy_usage({"tokens": 400})
                why, _ = self.api._agy_lane_gate_check([], now_ts=1798700000)
                self.assertEqual(why, "")
                self.api.do_agy_usage({"tokens": 200})
                why, meta = self.api._agy_lane_gate_check([], now_ts=1798700000)
                self.assertIn("token_high_water", why)
                self.assertEqual(meta["tokens"], 600)
                # claims still counted alongside tokens
                self.api._agy_lane_record_claim(now_ts=1798700000)
                q = json.loads(qf.read_text())
                self.assertEqual(q["claims"], 1)
                self.assertEqual(q["tokens"], 600)


if __name__ == "__main__":
    unittest.main()
