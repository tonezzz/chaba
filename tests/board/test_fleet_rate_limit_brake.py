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


class FleetBrakeBoardApiTest(unittest.TestCase):
    """Board-api /brake state helpers (no HTTP server, direct calls)."""

    @classmethod
    def setUpClass(cls):
        cls.api = _load("board_api_fleet_brake", "board-api.py")

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self._saved = {k: getattr(self.api, k) for k in (
            "BRAKE_FILE", "READY_STATE_DIR",
            "FLEET_BRAKE_DEFAULT_TTL_S", "FLEET_BRAKE_MAX_TTL_S")}
        self.api.READY_STATE_DIR = Path(self._tmpdir.name)
        self.api.BRAKE_FILE = self.api.READY_STATE_DIR / "fleet-brake.json"
        self.api.FLEET_BRAKE_DEFAULT_TTL_S = 1800
        self.api.FLEET_BRAKE_MAX_TTL_S = 7200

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


if __name__ == "__main__":
    unittest.main()
