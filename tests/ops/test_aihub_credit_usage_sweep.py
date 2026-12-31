"""Tests for scripts/ops/aihub-credit-usage-sweep.py Devin usage parsing
and quota-aware /brake wiring. No network or real browser dumps touched.
"""
from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts/ops/aihub-credit-usage-sweep.py"

spec = importlib.util.spec_from_file_location("aihub_sweep", SCRIPT)
mod = importlib.util.module_from_spec(spec)
sys.modules["aihub_sweep"] = mod
spec.loader.exec_module(mod)


class _FakeTarget:
    def __init__(self):
        self.posts = []

    def board_post(self, path, payload, timeout=30):
        self.posts.append((path, payload))
        return True


class DevinUsageBrakeTest(unittest.TestCase):
    def test_eval_negative_balance_does_not_alert_by_default(self):
        dump = {
            "text": (
                "Daily quota 0% used Resets in 16 minutes "
                "Weekly quota 0% used Resets in 3 days "
                "On-demand usage Your on-demand usage $3.83 "
                "Remaining balance -$0.28 No on-demand balance remaining."
            )
        }
        orig = mod.DEVIN_ALERT_ON_DEMAND_BALANCE
        try:
            mod.DEVIN_ALERT_ON_DEMAND_BALANCE = False
            ev = mod.eval_devin_usage(dump)
            self.assertEqual(ev["status"], "ok")
            self.assertEqual(ev["findings"]["remaining_balance_usd"], -0.28)
            mod.DEVIN_ALERT_ON_DEMAND_BALANCE = True
            ev_on = mod.eval_devin_usage(dump)
            self.assertEqual(ev_on["status"], "crit")
        finally:
            mod.DEVIN_ALERT_ON_DEMAND_BALANCE = orig

    def test_eval_parses_negative_balance_and_reset_windows(self):
        dump = {
            "text": (
                "Daily quota 0% used Resets in 1 hour "
                "Weekly quota 100% used Resets in 2 days "
                "On-demand usage Your on-demand usage $3.83 "
                "Remaining balance -$0.28 No on-demand balance remaining."
            )
        }
        ev = mod.eval_devin_usage(dump)
        self.assertEqual(ev["status"], "crit")
        f = ev["findings"]
        self.assertEqual(f["daily_quota_pct"], 0)
        self.assertEqual(f["daily_reset_s"], 3600)
        self.assertEqual(f["weekly_quota_pct"], 100)
        self.assertEqual(f["weekly_reset_s"], 2 * 86400)
        self.assertEqual(f["remaining_balance_usd"], -0.28)
        self.assertEqual(f["on_demand_usage_usd"], 3.83)

    def test_sync_devin_brake_arms_quota_hold_when_weekly_100_no_balance(self):
        tgt = _FakeTarget()
        report = {"checks": [{
            "slug": "devin_usage",
            "findings": {
                "daily_quota_pct": 0,
                "weekly_quota_pct": 100,
                "weekly_reset_s": 2 * 86400,
                "remaining_balance_usd": -0.28,
            },
        }]}
        mod._sync_devin_brake(tgt, report)
        self.assertEqual(len(tgt.posts), 1)
        path, body = tgt.posts[0]
        self.assertEqual(path, "/brake")
        self.assertEqual(body["family"], "devin")
        self.assertEqual(body["source"], "quota")
        self.assertEqual(body["ttl_s"], 2 * 86400)
        self.assertTrue(report["devin_brake"]["armed"])

    def test_sync_devin_brake_skips_when_quota_available_or_balance_positive(self):
        tgt = _FakeTarget()
        mod._sync_devin_brake(tgt, {"checks": [{
            "slug": "devin_usage",
            "findings": {
                "daily_quota_pct": 20,
                "weekly_quota_pct": 50,
                "remaining_balance_usd": 0.0,
            },
        }]})
        mod._sync_devin_brake(tgt, {"checks": [{
            "slug": "devin_usage",
            "findings": {
                "daily_quota_pct": 100,
                "weekly_quota_pct": 100,
                "remaining_balance_usd": 5.0,
            },
        }]})
        self.assertEqual(tgt.posts, [])

    def test_sync_devin_brake_daily_pace_and_weekly_reserve(self):
        orig_d = mod.DEVIN_PACE_DAILY_CAP_PCT
        orig_w = mod.DEVIN_PACE_WEEKLY_RESERVE_PCT
        try:
            mod.DEVIN_PACE_DAILY_CAP_PCT = 25
            mod.DEVIN_PACE_WEEKLY_RESERVE_PCT = 80
            # daily pace fires when dq >= 25 and wq < 80, no balance
            tgt = _FakeTarget()
            report = {"checks": [{
                "slug": "devin_usage",
                "findings": {
                    "daily_quota_pct": 25,
                    "daily_reset_s": 7200,
                    "weekly_quota_pct": 40,
                    "weekly_reset_s": 3 * 86400,
                    "remaining_balance_usd": -0.28,
                },
            }]}
            mod._sync_devin_brake(tgt, report)
            self.assertEqual(len(tgt.posts), 1)
            self.assertEqual(tgt.posts[0][1]["source"], "quota")
            self.assertEqual(tgt.posts[0][1]["ttl_s"], 7200)
            self.assertEqual(report["devin_brake"]["reason"], "daily_pace")

            # weekly reserve takes priority over daily_quota_100 and daily_pace
            tgt = _FakeTarget()
            report = {"checks": [{
                "slug": "devin_usage",
                "findings": {
                    "daily_quota_pct": 100,
                    "daily_reset_s": 3600,
                    "weekly_quota_pct": 82,
                    "weekly_reset_s": 4 * 86400,
                    "remaining_balance_usd": 0.0,
                },
            }]}
            mod._sync_devin_brake(tgt, report)
            self.assertEqual(len(tgt.posts), 1)
            self.assertEqual(tgt.posts[0][1]["source"], "quota")
            self.assertEqual(tgt.posts[0][1]["ttl_s"], 4 * 86400)
            self.assertEqual(report["devin_brake"]["reason"],
                             "weekly_reserve_pace")

            # positive balance skips soft pacing
            tgt = _FakeTarget()
            mod._sync_devin_brake(tgt, {"checks": [{
                "slug": "devin_usage",
                "findings": {
                    "daily_quota_pct": 50,
                    "weekly_quota_pct": 90,
                    "remaining_balance_usd": 2.5,
                },
            }]})
            self.assertEqual(tgt.posts, [])

            # threshold=0 disables soft pacing
            mod.DEVIN_PACE_DAILY_CAP_PCT = 0
            mod.DEVIN_PACE_WEEKLY_RESERVE_PCT = 0
            tgt = _FakeTarget()
            mod._sync_devin_brake(tgt, {"checks": [{
                "slug": "devin_usage",
                "findings": {
                    "daily_quota_pct": 80,
                    "weekly_quota_pct": 90,
                    "remaining_balance_usd": -0.28,
                },
            }]})
            self.assertEqual(tgt.posts, [])
        finally:
            mod.DEVIN_PACE_DAILY_CAP_PCT = orig_d
            mod.DEVIN_PACE_WEEKLY_RESERVE_PCT = orig_w


if __name__ == "__main__":
    unittest.main()
