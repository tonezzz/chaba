"""Unit tests for embed-upstream-watch — window math + finding legs.

The watch's value is in NOT false-alerting: deferred legs are excluded,
quiet windows can't fire wins==0, and counter resets skip the delta leg.
"""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "ops" / "embed-upstream-watch.py"

spec = importlib.util.spec_from_file_location("embed_upstream_watch", SCRIPT)
mod = importlib.util.module_from_spec(spec)
sys.modules["embed_upstream_watch"] = mod
spec.loader.exec_module(mod)

OMEN = "http://100.75.102.88:11434"
IDC02 = "http://100.123.163.11:11434"
CON01 = "http://100.72.146.39:11434"


def health(omen_w=100, idc02_w=100, omen_ms=500, idc02_ms=2000,
           omen_dead=False, idc02_dead=False):
    return {
        "ok": True,
        "upstreams": [OMEN, IDC02],
        "defer_upstreams": [CON01],
        "stats": {
            OMEN: {"wins": omen_w, "fails": 3, "last_ms": omen_ms,
                   "consec": 0, "dead": omen_dead},
            IDC02: {"wins": idc02_w, "fails": 1, "last_ms": idc02_ms,
                    "consec": 0, "dead": idc02_dead},
            CON01: {"wins": 50, "fails": 1, "last_ms": 11000,
                    "consec": 0, "dead": False},
        },
    }


def conds(findings):
    return {c for c, _, _ in findings}


class WindowDeltas(unittest.TestCase):
    def setUp(self):
        self._tcp = mod.tcp_reachable
        self._probe = mod.probe_embed
        mod.tcp_reachable = lambda u: True
        mod.probe_embed = lambda u: (True, "1ms")

    def tearDown(self):
        mod.tcp_reachable = self._tcp
        mod.probe_embed = self._probe

    def test_single_sample_no_deltas(self):
        st = {}
        mod.check(health(), st)
        deltas, total, reset = mod.window_deltas(st["samples"])
        self.assertEqual(deltas, {})
        self.assertEqual(total, 0)
        self.assertFalse(reset)

    def test_counter_reset_flagged(self):
        st = {}
        mod.check(health(omen_w=500), st)
        mod.check(health(omen_w=10), st)   # shim restarted, counters reset
        _, _, reset = mod.window_deltas(st["samples"])
        self.assertTrue(reset)

    def test_ring_capped(self):
        st = {}
        for _ in range(mod.WINDOW_TICKS + 3):
            mod.check(health(), st)
        self.assertEqual(len(st["samples"]), mod.WINDOW_TICKS)


class FindingLegs(unittest.TestCase):
    def setUp(self):
        self._tcp = mod.tcp_reachable
        self._ver = mod.ollama_version
        self._probe = mod.probe_embed
        mod.tcp_reachable = lambda u: True
        mod.ollama_version = lambda u: "ollama 0.12.0"
        mod.probe_embed = lambda u: (True, "1ms")

    def tearDown(self):
        mod.tcp_reachable = self._tcp
        mod.ollama_version = self._ver
        mod.probe_embed = self._probe

    def test_quiet_window_no_wins_zero(self):
        st = {}
        for _ in range(3):
            finds = mod.check(health(), st)   # zero traffic delta
        self.assertNotIn("wins-zero:" + OMEN.split("//")[1].split(":")[0],
                         conds(finds))

    def test_wins_zero_fires_with_traffic(self):
        st = {}
        for i in range(3):
            mod.check(health(idc02_w=100 + 15 * i), st)
        finds = mod.check(health(idc02_w=145), st)
        # omen won nothing while idc02+con01 served >= MIN_WINS requests
        self.assertIn("wins-zero:100.75.102.88", conds(finds))

    def test_wins_zero_skipped_on_counter_reset(self):
        st = {}
        for i in range(3):
            mod.check(health(omen_w=100 + i, idc02_w=100 + 15 * i), st)
        mod.check(health(omen_w=5, idc02_w=200), st)  # omen counter reset
        finds = mod.check(health(omen_w=5, idc02_w=215), st)
        self.assertNotIn("wins-zero:100.75.102.88", conds(finds))

    def test_slow_leg_needs_three_primaries(self):
        # With exactly 2 primaries the leg is mathematically dead: the
        # slower last_ms can never exceed 3x the mean of the pair.
        st = {}
        finds = mod.check(health(omen_ms=500, idc02_ms=20000), st)
        self.assertNotIn("slow:100.123.163.11", conds(finds))
        # Three primaries: median of [400, 900, 20000] = 900, 3x = 2700.
        third = "http://100.99.99.99:11434"
        h = health(omen_ms=400, idc02_ms=900)
        h["upstreams"].append(third)
        h["stats"][third] = {"wins": 10, "fails": 0, "last_ms": 20000,
                             "consec": 0, "dead": False}
        st = {}
        finds = mod.check(h, st)
        self.assertIn("slow:100.99.99.99", conds(finds))
        # deferred con01 last_ms=11000 must NOT enter the fleet median —
        # if it did the median would be ~9000 and nothing would flag.
        self.assertFalse(any("100.72.146.39" in t for _, _, t in finds))

    def test_dead_while_reachable_fires(self):
        st = {}
        finds = mod.check(health(omen_dead=True), st)
        self.assertIn("dead-reachable:100.75.102.88", conds(finds))

    def test_dead_and_unreachable_not_flagged(self):
        mod.tcp_reachable = lambda u: False
        st = {}
        finds = mod.check(health(omen_dead=True), st)
        self.assertNotIn("dead-reachable:100.75.102.88", conds(finds))

    def test_deferred_not_primary_evaluated(self):
        # Defer legs skip wins-zero/slow/dead-reachable (opportunistic by
        # design) but DO feed the overflow-tier availability leg.
        st = {}
        h = health(omen_dead=True, idc02_dead=True)
        h["stats"][CON01]["dead"] = True
        mod.probe_embed = lambda u: (False, "URLError: refused")
        finds = mod.check(h, st)
        self.assertFalse(any("100.72.146.39" in c for c in conds(finds)))
        # sole defer leg down -> tier-down finding (cond key, not host)
        self.assertIn("overflow-tier-down", conds(finds))


class DeferTierLeg(unittest.TestCase):
    def setUp(self):
        self._probe = mod.probe_embed
        mod.probe_embed = lambda u: (True, "120ms")

    def tearDown(self):
        mod.probe_embed = self._probe

    def _health(self, defers):
        h = health()
        h["defer_upstreams"] = defers
        return h

    def _probe_map(self, down=()):
        mod.probe_embed = lambda u: (
            (False, "URLError: refused") if u in down else (True, "120ms"))

    def test_healthy_defer_no_finding(self):
        st = {}
        finds = mod.check(self._health([CON01]), st)
        self.assertFalse(any(c.startswith("overflow-tier")
                             for c in conds(finds)))

    def test_tier_down_when_sole_leg_fails(self):
        self._probe_map(down=[CON01])
        st = {}
        finds = mod.check(self._health([CON01]), st)
        self.assertIn("overflow-tier-down", conds(finds))

    def test_tier_down_when_all_legs_fail(self):
        D2 = "http://100.55.55.55:11434"
        self._probe_map(down=[CON01, D2])
        st = {}
        finds = mod.check(self._health([CON01, D2]), st)
        self.assertIn("overflow-tier-down", conds(finds))

    def test_thin_tier_one_able_of_three(self):
        D2 = "http://100.55.55.55:11434"
        D3 = "http://127.0.0.1:11446"
        self._probe_map(down=[D2, D3])
        st = {}
        finds = mod.check(self._health([CON01, D2, D3]), st)
        self.assertIn("overflow-tier-thin", conds(finds))
        self.assertNotIn("overflow-tier-down", conds(finds))

    def test_single_declared_leg_up_is_not_thin(self):
        # 1 defer leg total, able -> healthy, not 'thin'
        st = {}
        finds = mod.check(self._health([CON01]), st)
        self.assertFalse(any(c.startswith("overflow-tier")
                             for c in conds(finds)))


class OpportunisticDeferLeg(unittest.TestCase):
    """pool.watch.opportunistic_defer_upstreams legs are probed but
    excluded from the able-count (embed-nest-bridge idle-503 class)."""

    OPP = "http://100.102.134.91:11440"

    def setUp(self):
        self._probe = mod.probe_embed
        self._opp = mod.opportunistic_defer_urls
        mod.opportunistic_defer_urls = lambda: {self.OPP}

    def tearDown(self):
        mod.probe_embed = self._probe
        mod.opportunistic_defer_urls = self._opp

    def _health(self, defers):
        h = health()
        h["defer_upstreams"] = defers
        return h

    def _probe_map(self, down=()):
        mod.probe_embed = lambda u: (
            (False, "HTTPError: 503") if u in down else (True, "120ms"))

    def test_opportunistic_down_not_counted(self):
        # counted leg up + opportunistic leg down -> healthy, no finding
        self._probe_map(down=[self.OPP])
        st = {}
        finds = mod.check(self._health([CON01, self.OPP]), st)
        self.assertFalse(any(c.startswith("overflow-tier")
                             for c in conds(finds)))

    def test_opportunistic_does_not_mask_real_loss(self):
        # counted leg down + opportunistic leg UP -> still tier-down;
        # bonus capacity must not count as redundancy
        self._probe_map(down=[CON01])
        st = {}
        finds = mod.check(self._health([CON01, self.OPP]), st)
        self.assertIn("overflow-tier-down", conds(finds))

    def test_all_opportunistic_no_finding(self):
        self._probe_map(down=[self.OPP])
        st = {}
        finds = mod.check(self._health([self.OPP]), st)
        self.assertFalse(any(c.startswith("overflow-tier")
                             for c in conds(finds)))

    def test_opportunistic_parses_ssot(self):
        mod.opportunistic_defer_urls = self._opp
        urls = mod.opportunistic_defer_urls()
        self.assertIn("http://100.102.134.91:11440", urls)


if __name__ == "__main__":
    unittest.main()
