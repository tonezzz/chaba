"""KNB-2301 (proposed): fleet-shared devin rate-limit brake.

The local family-scoped brake (1f23d5fad26) stops only the host that
observed the 429. These tests pin the minimal fleet-shared layer:

- arm-from-shared-signal: a fleet brake signal blocks the throttled
  family on a host that never saw the 429, while other families keep
  flowing.
- expiry: an expired fleet brake does not block.
- store-unreachable fallback: board-api unreachable => behave exactly
  as today (local-only), never block claims on a dead advisory.

Also pins the board-api /brake state helpers (arm/clear/TTL cap).
"""

from __future__ import annotations

import importlib.util
import io
import json
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "board"))


def _load(name: str, script: str):
    spec = importlib.util.spec_from_file_location(
        name, REPO / "scripts" / "board" / script)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _proc(rc=0, out="", err=""):
    return types.SimpleNamespace(returncode=rc, stdout=out, stderr=err)


class FleetBrakeRunnerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = _load("runner_agent_fleet_brake", "runner-agent.py")

    def setUp(self):
        m = self.m
        self._saved = {}
        for k in ("STATE_DIR", "RATELIMIT_FILE", "RATELIMIT_COOLDOWN_S",
                  "RETRY_FILE", "RETRY_MAX", "HOST", "CAP", "MAX_LOAD_PC",
                  "WAITING_GATE", "FLEET_BRAKE_CACHE",
                  "FLEET_BRAKE_ENABLED", "FLEET_BRAKE_CACHE_S",
                  "FLEET_BRAKE_TIMEOUT_S", "API"):
            if hasattr(m, k):
                self._saved[k] = getattr(m, k)
        self._tmpdir = tempfile.TemporaryDirectory()
        m.STATE_DIR = Path(self._tmpdir.name)
        m.RATELIMIT_FILE = m.STATE_DIR / "ratelimit.json"
        m.RETRY_FILE = m.STATE_DIR / "retry-ledger.json"
        m.FLEET_BRAKE_CACHE = m.STATE_DIR / "fleet-brake-cache.json"
        m.DEFER_FILE = m.STATE_DIR / "defer-notes.json"
        m.RATELIMIT_COOLDOWN_S = 1800
        m.RETRY_MAX = 3
        m.HOST = "testhost"
        m.CAP = 2
        m.MAX_LOAD_PC = 0
        m.WAITING_GATE = "off"
        m.FLEET_BRAKE_ENABLED = True
        m.FLEET_BRAKE_CACHE_S = 60
        m.FLEET_BRAKE_TIMEOUT_S = 1
        m.API = "http://127.0.0.1:1"
        self.posts = []
        self._saved_api = m.api
        m.api = lambda path, body=None: (
            self.posts.append((path, body))
            or ({"cards": []} if path == "/cards" else {}))
        self._saved_collect = m.collect
        self._saved_active = m.unit_active
        self._saved_sh = m.sh
        self._saved_rt = m.task_runtime
        m.task_runtime = lambda: "systemd"
        m.sh = lambda *a, **k: _proc(rc=0, out="")
        m.collect = lambda unit: (False, "exit=0")
        m.unit_active = lambda unit: False

    def tearDown(self):
        m = self.m
        for k, v in self._saved.items():
            setattr(m, k, v)
        m.api = self._saved_api
        m.collect = self._saved_collect
        m.unit_active = self._saved_active
        m.sh = self._saved_sh
        m.task_runtime = self._saved_rt
        self._tmpdir.cleanup()

    def _queued_card(self, cid="c1", ex="devin", lane="devin"):
        return {
            "id": cid, "title": cid, "column": "backlog",
            "action": {"status": "queued", "type": "dispatch",
                       "executor": ex, "lane": lane},
        }

    def test_arm_from_shared_signal_blocks_devin_only(self):
        """A fleet brake from another host blocks devin-family claims on
        this host (which never saw a 429) but keeps opencode flowing."""
        m = self.m
        # No local brake file — this host never hit a 429.
        self.assertEqual(m.ratelimit_blocked(), set())
        # Fleet signal says devin is braked.
        m.FLEET_BRAKE_CACHE.write_text(json.dumps({
            "fetched_at": time.time(),
            "families": {"devin": {"until": time.time() + 900,
                                   "sig": "429", "by": "idc02"}},
        }))
        merged, local, fleet = m.ratelimit_blocked_merged()
        self.assertEqual(local, set())
        self.assertEqual(fleet, {"devin"})
        self.assertEqual(merged, {"devin"})

        cards = [
            self._queued_card("c-devin", ex="devin", lane="devin"),
            self._queued_card("c-open", ex="opencode", lane="opencode"),
        ]
        self.posts = []
        m.api = lambda path, body=None: (
            self.posts.append((path, body))
            or ({"cards": cards} if path == "/cards" else {"ok": True}))
        # make both cards claimable regardless of executor admission
        # (the family filter is the behavior under test)
        m._claimable = lambda card: ("dispatch", "")
        m.claim_dispatch = lambda card: ("devin-task-test", "wt", "log")

        buf = io.StringIO()
        with mock.patch("sys.stdout", buf):
            m.claim_pass({})
        out = buf.getvalue()
        self.assertIn("source=fleet", out)
        # devin card deferred by fleet brake; opencode card attempted
        # (may fail later admission in this mock, but must NOT be brake-blocked)
        comments = [b for p, b in self.posts
                    if p == "/comment" and isinstance(b, dict)]
        devin_notes = [b for b in comments if b.get("id") == "c-devin"]
        self.assertTrue(any("fleet" in (b.get("text") or "").lower()
                            for b in devin_notes))
        actions = [b for p, b in self.posts
                   if p == "/action" and isinstance(b, dict)]
        self.assertTrue(any(b.get("id") == "c-open"
                            and b.get("do") == "claim" for b in actions),
                        f"opencode should be claimed: {actions}")
        self.assertFalse(any(b.get("id") == "c-devin"
                             and b.get("do") == "claim" for b in actions),
                         f"devin should be brake-blocked: {actions}")

    def test_expiry_does_not_block(self):
        """An expired fleet brake signal is ignored."""
        m = self.m
        m.FLEET_BRAKE_CACHE.write_text(json.dumps({
            "fetched_at": time.time(),
            "families": {"devin": {"until": time.time() - 5,
                                   "sig": "429", "by": "idc02"}},
        }))
        self.assertEqual(m.fleet_brake_blocked(), set())
        merged, local, fleet = m.ratelimit_blocked_merged()
        self.assertEqual(merged, set())

    def test_store_unreachable_fallback_local_only(self):
        """board-api unreachable => no fleet block, behave as today."""
        m = self.m
        # no cache, API unreachable (127.0.0.1:1) => read fails open
        self.assertEqual(m.fleet_brake_read(), {})
        self.assertEqual(m.fleet_brake_blocked(), set())
        # local-only still works
        m.ratelimit_record("devin-task-x", "429")
        merged, local, fleet = m.ratelimit_blocked_merged()
        self.assertIn("devin", local)
        self.assertEqual(fleet, set())
        self.assertIn("devin", merged)

    def test_post_failure_does_not_break_record(self):
        """Fleet POST failure must not break local brake recording."""
        m = self.m
        m.API = "http://127.0.0.1:1"  # unreachable
        m.ratelimit_record("devin-task-x", "429", "devin")
        log = json.loads(m.RATELIMIT_FILE.read_text())
        self.assertIn("devin", log["families"])
        self.assertIn("devin", m.ratelimit_blocked())

    def test_fleet_cache_used_without_network(self):
        """Fresh cache is used without a network read."""
        m = self.m
        m.FLEET_BRAKE_CACHE.write_text(json.dumps({
            "fetched_at": time.time(),
            "families": {"devin": {"until": time.time() + 900,
                                   "sig": "429", "by": "mn01"}},
        }))
        # make network fail if called
        def boom(*a, **k):
            raise AssertionError("network should not be called")
        with mock.patch("urllib.request.urlopen", boom):
            fams = m.fleet_brake_read()
        self.assertIn("devin", fams)

    def test_claim_reject_backoff_skips_until_updated_or_expired(self):
        """'not claimable' response backs off repeat devin-lane/claim calls."""
        m = self.m
        m.CLAIM_REJECT_FILE = m.STATE_DIR / "claim-rejects.json"
        m.CLAIM_REJECT_TTL_S = 900
        card = self._queued_card("c-bad", ex="devin", lane="devin")
        card["updated"] = "2026-12-28 10:00"
        m._claimable = lambda c: ("dispatch", "")
        m.DEVIN_LANE_ON = True
        acquires = []
        m.devin_lane_acquire = lambda cid: (acquires.append(cid) or (True, ""))
        m.devin_lane_release = lambda cid, ok=None: None
        claims = []

        def fake_api(path, body=None):
            if path == "/cards":
                return {"cards": [card]}
            if path == "/action" and isinstance(body, dict) and body.get("do") == "claim":
                claims.append(body.get("id"))
                return {"error": "not claimable — ansible: missing"}
            return {"ok": True}

        m.api = fake_api
        m.claim_pass({})
        self.assertEqual(acquires, ["c-bad"])
        self.assertEqual(claims, ["c-bad"])
        # Second pass with unchanged `updated`: skipped before devin_lane_acquire.
        m.claim_pass({})
        self.assertEqual(len(acquires), 1)
        self.assertEqual(len(claims), 1)
        # Card updated -> backoff clears and claim is retried.
        card["updated"] = "2026-12-28 10:05"
        m.claim_pass({})
        self.assertEqual(len(acquires), 2)
        self.assertEqual(len(claims), 2)

    def test_claim_post_error_backs_off_non_claimable_too(self):
        """Transient claim-POST errors (timeout/500) must also record the
        reject backoff — otherwise every pass re-acquires the devin-lane
        lease and releases it: the 39k-claims/day churn signature."""
        m = self.m
        m.CLAIM_REJECT_FILE = m.STATE_DIR / "claim-rejects.json"
        m.CLAIM_REJECT_TTL_S = 900
        card = self._queued_card("c-err", ex="devin", lane="devin")
        card["updated"] = "2026-12-28 10:00"
        m._claimable = lambda c: ("dispatch", "")
        m.DEVIN_LANE_ON = True
        acquires = []
        m.devin_lane_acquire = lambda cid: (acquires.append(cid) or (True, ""))
        m.devin_lane_release = lambda cid, ok=None: None
        claims = []

        def fake_api(path, body=None):
            if path == "/cards":
                return {"cards": [card]}
            if path == "/action" and isinstance(body, dict) and body.get("do") == "claim":
                claims.append(body.get("id"))
                return {"error": "TimeoutError: timed out"}
            return {"ok": True}

        m.api = fake_api
        m.claim_pass({})
        self.assertEqual(acquires, ["c-err"])
        self.assertEqual(claims, ["c-err"])
        # Second pass, unchanged `updated`: skipped BEFORE lane acquire —
        # no claims++/ended++ churn on the semaphore.
        m.claim_pass({})
        self.assertEqual(len(acquires), 1)
        self.assertEqual(len(claims), 1)
        # Card updated -> backoff clears and claim is retried.
        card["updated"] = "2026-12-28 10:05"
        m.claim_pass({})
        self.assertEqual(len(acquires), 2)
        self.assertEqual(len(claims), 2)


class FleetBrakeBoardApiTest(unittest.TestCase):
    """Board-api /brake state helpers (no HTTP server, direct calls)."""

    @classmethod
    def setUpClass(cls):
        cls.api = _load("board_api_fleet_brake", "board-api.py")

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self._saved = {k: getattr(self.api, k) for k in (
            "BRAKE_FILE", "READY_STATE_DIR",
            "FLEET_BRAKE_DEFAULT_TTL_S", "FLEET_BRAKE_MAX_TTL_S",
            "FLEET_BRAKE_QUOTA_MAX_TTL_S", "FLEET_BRAKE_ESCALATE_WINDOW_S")}
        self.api.READY_STATE_DIR = Path(self._tmpdir.name)
        self.api.BRAKE_FILE = self.api.READY_STATE_DIR / "fleet-brake.json"
        self.api.FLEET_BRAKE_DEFAULT_TTL_S = 1800
        self.api.FLEET_BRAKE_MAX_TTL_S = 7200
        self.api.FLEET_BRAKE_QUOTA_MAX_TTL_S = 7 * 86400
        self.api.FLEET_BRAKE_ESCALATE_WINDOW_S = 14400

    def tearDown(self):
        for k, v in self._saved.items():
            setattr(self.api, k, v)
        self._tmpdir.cleanup()

    def test_arm_and_read_active(self):
        res = self.api.do_brake({"host": "idc02", "family": "devin",
                                 "sig": "429", "ttl_s": 300})
        self.assertIn("devin", res["families"])
        self.assertEqual(res["families"]["devin"]["by"], "idc02")
        state = self.api._brake_load()
        active = self.api._brake_active(state, time.time())
        self.assertIn("devin", active)

    def test_expiry(self):
        self.api.do_brake({"host": "idc02", "family": "devin",
                           "sig": "429", "ttl_s": 300})
        state = self.api._brake_load()
        active = self.api._brake_active(state, time.time() + 9999)
        self.assertEqual(active, {})

    def test_clear(self):
        self.api.do_brake({"host": "idc02", "family": "devin",
                           "sig": "429", "ttl_s": 300})
        res = self.api.do_brake({"host": "idc02", "family": "devin",
                                 "clear": True})
        self.assertNotIn("devin", res["families"])

    def test_ttl_capped(self):
        res = self.api.do_brake({"host": "idc02", "family": "devin",
                                 "sig": "429", "ttl_s": 999999})
        ent = res["families"]["devin"]
        self.assertLessEqual(ent["until"] - ent["at"], 7200 + 1)

    def test_invalid_host_rejected(self):
        with self.assertRaises(ValueError):
            self.api.do_brake({"host": "../bad", "family": "devin"})

    def test_quota_brake_ttl_and_preserved_against_shorter_ratelimit(self):
        res = self.api.do_brake({
            "host": "tony-dell", "family": "devin",
            "source": "quota", "ttl_s": 2 * 86400, "sig": "weekly 100%"})
        ent = res["families"]["devin"]
        self.assertEqual(ent["source"], "quota")
        self.assertGreater(ent["ttl_s"], 7200)
        self.assertAlmostEqual(ent["until"] - ent["at"], 2 * 86400, delta=2)
        # Shorter normal ratelimit POST must not shrink active quota hold.
        res2 = self.api.do_brake({
            "host": "idc02", "family": "devin",
            "ttl_s": 1800, "sig": "429"})
        self.assertEqual(res2["families"]["devin"]["source"], "quota")
        self.assertEqual(res2["families"]["devin"]["until"], ent["until"])

    def test_escalate_scales_and_resets_on_clear(self):
        t0 = 1_800_000_000.0
        with mock.patch.object(self.api.time, "time", return_value=t0):
            r1 = self.api.do_brake({
                "host": "idc02", "family": "devin",
                "ttl_s": 1800, "escalate": True, "sig": "429"})
        self.assertEqual(r1["families"]["devin"]["ttl_s"], 1800)
        self.assertEqual(r1["families"]["devin"]["consec"], 1)
        # Rapid duplicate within 60s doesn't double-escalate.
        with mock.patch.object(self.api.time, "time", return_value=t0 + 10):
            rd = self.api.do_brake({
                "host": "mn01", "family": "devin",
                "ttl_s": 1800, "escalate": True, "sig": "429"})
        self.assertEqual(rd["families"]["devin"]["ttl_s"], 1800)
        with mock.patch.object(self.api.time, "time", return_value=t0 + 1900):
            r2 = self.api.do_brake({
                "host": "idc02", "family": "devin",
                "ttl_s": 1800, "escalate": True, "sig": "429"})
        self.assertEqual(r2["families"]["devin"]["ttl_s"], 3600)
        self.assertEqual(r2["families"]["devin"]["consec"], 2)
        with mock.patch.object(self.api.time, "time", return_value=t0 + 5600):
            r3 = self.api.do_brake({
                "host": "idc02", "family": "devin",
                "ttl_s": 1800, "escalate": True, "sig": "429"})
        self.assertEqual(r3["families"]["devin"]["ttl_s"], 7200)
        self.assertEqual(r3["families"]["devin"]["consec"], 3)
        # Clear resets escalation history.
        self.api.do_brake({"host": "idc02", "family": "devin", "clear": True})
        with mock.patch.object(self.api.time, "time", return_value=t0 + 5700):
            r4 = self.api.do_brake({
                "host": "idc02", "family": "devin",
                "ttl_s": 1800, "escalate": True, "sig": "429"})
        self.assertEqual(r4["families"]["devin"]["ttl_s"], 1800)
        self.assertEqual(r4["families"]["devin"]["consec"], 1)


if __name__ == "__main__":
    unittest.main()
