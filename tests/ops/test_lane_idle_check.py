"""Tests for scripts/ops/lane-idle-check.py (AUD-3565)."""
import importlib.util
import json
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "lane_idle_check", REPO / "scripts" / "ops" / "lane-idle-check.py")
mod = importlib.util.module_from_spec(spec)
sys.modules["lane_idle_check"] = mod
spec.loader.exec_module(mod)


def _card(cid, column="queued", **action):
    return {"id": cid, "column": column, "action": action}


class EligibleWaitingTest(unittest.TestCase):
    def test_counts_lane_routed_queued_cards_only(self):
        cards = [
            _card("a", lane_envelope={"id": "a"}),
            _card("b", executor="opencode"),
            _card("c", lane="free_lane"),
            _card("d", executor="devin"),                      # not lane
            _card("e", executor="opencode", column="doing"),   # not queued
            _card("f", column="backlog"),
        ]
        self.assertEqual(sorted(mod.eligible_waiting(cards)),
                         ["a", "b", "c"])

    def test_empty_when_no_lane_work(self):
        self.assertEqual(mod.eligible_waiting([_card("x")]), [])


class EvaluateTest(unittest.TestCase):
    def _hosts(self, **kw):
        base = {"reachable": True, "killed": False, "stage": "S3",
                "metric_age_s": 100.0, "hb_age_s": None}
        base.update(kw)
        return base

    def test_no_alert_when_queue_empty(self):
        mod.api_get = lambda p: {"cards": []}
        mod.probe_host = lambda h: self._hosts(host=h)
        v = mod.evaluate(idle_s=14400)
        self.assertFalse(v["idle_alert"])
        self.assertEqual(v["eligible_waiting"], [])

    def test_alert_when_waiting_and_all_hosts_stale(self):
        mod.api_get = lambda p: {"cards": [
            _card("waiter", executor="opencode")]}
        mod.probe_host = lambda h: self._hosts(
            host=h, metric_age_s=20000.0)
        v = mod.evaluate(idle_s=14400)
        self.assertTrue(v["idle_alert"])

    def test_no_alert_when_any_host_active(self):
        mod.api_get = lambda p: {"cards": [
            _card("waiter", executor="opencode")]}
        mod.probe_host = lambda h: self._hosts(
            host=h, metric_age_s=50.0 if h == "idc02" else 20000.0)
        v = mod.evaluate(idle_s=14400)
        self.assertFalse(v["idle_alert"])
        self.assertEqual(v["newest_lane_activity_age_s"], 50.0)

    def test_s0_only_pool_cannot_alert(self):
        mod.api_get = lambda p: {"cards": [
            _card("waiter", executor="opencode")]}
        mod.probe_host = lambda h: self._hosts(
            host=h, stage="S0", metric_age_s=None, hb_age_s=None)
        v = mod.evaluate(idle_s=14400)
        self.assertFalse(v["idle_alert"])
        self.assertEqual(v["capable_hosts"], [])

    def test_unreachable_hosts_ignored(self):
        mod.api_get = lambda p: {"cards": [
            _card("waiter", executor="opencode")]}
        def probe(h):
            if h == "idc02":
                return {"host": h, "reachable": False}
            return self._hosts(host=h, metric_age_s=20000.0)
        mod.probe_host = probe
        v = mod.evaluate(idle_s=14400)
        self.assertTrue(v["idle_alert"])
        self.assertNotIn("idc02", v["capable_hosts"])


if __name__ == "__main__":
    unittest.main()
