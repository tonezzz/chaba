"""OPS-2527 / card devins-lane-serialization-global-concurr-9b0ff1 —
fleet devin-lane semaphore ('devin lane one by one, hold out when hit
the limit').

Pins the board-api /devin-lane endpoint (acquire/check/release/
presence/status), the devin-family /brake mirror (fleet hold +
hours-in-hold accounting), the deterministic per-host staggered
release, the daily metrics counters, and the fail-open client
contracts in runner-agent + kanban-dispatch.

No network, no systemd — state files live in tmpdirs, HTTP is stubbed.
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


class BoardApiDevinLaneTest(unittest.TestCase):
    """Direct do_devin_lane / do_brake calls against tmp state."""

    @classmethod
    def setUpClass(cls):
        cls.api = _load("board_api_devin_lane", "board-api.py")

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        t = Path(self._tmpdir.name)
        self._saved = {k: getattr(self.api, k) for k in (
            "DEVIN_LANE_FILE", "BRAKE_FILE", "READY_STATE_DIR",
            "DEVIN_LANE_GATE", "DEVIN_LANE_CAP",
            "DEVIN_LANE_DAILY_COMPLETED_CAP",
            "DEVIN_LANE_DAY_CAP", "DEVIN_LANE_CAP_RETRY_S",
            "DEVIN_LANE_STAGGER_MIN_S", "DEVIN_LANE_STAGGER_MAX_S",
            "DEVIN_LANE_LEASE_TTL_S", "DEVIN_LANE_LEASE_TTL_MAX_S",
            "DEVIN_LANE_STATS_DAYS", "FLEET_BRAKE_DEFAULT_TTL_S",
            "FLEET_BRAKE_MAX_TTL_S", "DEVIN_LANE_CAP_DECAY_S",
            "DEVIN_LANE_CLEAN_S")}
        self.api.READY_STATE_DIR = t / "state"
        self.api.DEVIN_LANE_FILE = self.api.READY_STATE_DIR / "devin-lane.json"
        self.api.BRAKE_FILE = self.api.READY_STATE_DIR / "fleet-brake.json"
        self.api.DEVIN_LANE_GATE = True
        self.api.DEVIN_LANE_CAP = 1
        self.api.DEVIN_LANE_DAILY_COMPLETED_CAP = 0
        self.api.DEVIN_LANE_DAY_CAP = 0
        self.api.DEVIN_LANE_CAP_RETRY_S = 60
        self.api.DEVIN_LANE_STAGGER_MIN_S = 60
        self.api.DEVIN_LANE_STAGGER_MAX_S = 300
        self.api.DEVIN_LANE_LEASE_TTL_S = 900
        self.api.DEVIN_LANE_LEASE_TTL_MAX_S = 21600
        self.api.DEVIN_LANE_STATS_DAYS = 14
        self.api.FLEET_BRAKE_DEFAULT_TTL_S = 1800
        self.api.FLEET_BRAKE_MAX_TTL_S = 7200
        self.api.DEVIN_LANE_CAP_DECAY_S = 18000
        self.api.DEVIN_LANE_CLEAN_S = 3600

    def tearDown(self):
        for k, v in self._saved.items():
            setattr(self.api, k, v)
        self._tmpdir.cleanup()

    def _acquire(self, host="idc02", key="c1", owner="runner-agent", **kw):
        body = {"op": "acquire", "host": host, "owner": owner,
                "key": key}
        body.update(kw)
        return self.api.do_devin_lane(body)

    def _state(self):
        try:
            return json.loads(self.api.DEVIN_LANE_FILE.read_text())
        except Exception:
            return {}

    def _write_state(self, st):
        self.api.READY_STATE_DIR.mkdir(parents=True, exist_ok=True)
        self.api.DEVIN_LANE_FILE.write_text(json.dumps(st))

    def test_acquire_cap_serializes_fleet_wide(self):
        """cap=1: first claim grants, a second host's claim denies —
        the 'one by one' serialization."""
        r1 = self._acquire(host="idc02", key="card-a")
        self.assertTrue(r1["granted"], r1)
        r2 = self._acquire(host="idc03", key="card-b",
                           owner="kanban-dispatch")
        self.assertFalse(r2["granted"])
        self.assertEqual(r2["reason"], "cap")
        self.assertEqual(r2["inflight"], 1)
        # release frees the slot for the next claim
        rel = self.api.do_devin_lane(
            {"op": "release", "host": "idc02", "owner": "runner-agent",
             "key": "card-a", "ok": True})
        self.assertTrue(rel["released"])
        r3 = self._acquire(host="idc03", key="card-b",
                           owner="kanban-dispatch")
        self.assertTrue(r3["granted"], r3)

    def test_acquire_idempotent_refresh_never_denies(self):
        """Re-acquiring a held lease refreshes TTL — a claim that
        already owns its slot can't be denied by its own presence."""
        self.api.DEVIN_LANE_CAP = 1
        self._acquire(host="idc02", key="card-a")
        again = self._acquire(host="idc02", key="card-a")
        self.assertTrue(again["granted"])
        self.assertEqual(again["reason"], "refresh")
        st = self._state()
        self.assertEqual(len(st.get("leases") or {}), 1)

    def test_cross_owner_same_session_counts_once(self):
        """kanban-dispatch + runner-agent on one host observing the
        same card share ONE lease (host|key identity) — no double
        count against the cap."""
        self._acquire(host="idc03", key="card-x",
                      owner="runner-agent")
        pres = self.api.do_devin_lane(
            {"op": "presence", "host": "idc03",
             "owner": "kanban-dispatch",
             "active": [{"key": "card-x", "card": "card-x",
                         "unit": "devin-task-1"}]})
        self.assertEqual(pres["inflight"], 1)
        st = self._state()
        self.assertEqual(len(st.get("leases") or {}), 1)
        # and the cap still denies a genuinely new claim
        r = self._acquire(host="idc02", key="card-y")
        self.assertFalse(r["granted"])
        self.assertEqual(r["reason"], "cap")

    def test_brake_arm_denies_hold_then_stagger_then_grants(self):
        """A devin-family /brake arm mirrors into the lane: acquire
        denies rate_limit_hold while armed; after expiry the
        per-host stagger window denies 'stagger'; past it grants."""
        self.api.DEVIN_LANE_CAP = 10
        res = self.api.do_brake({"host": "idc02", "family": "devin",
                                 "sig": "429", "ttl_s": 300})
        self.assertIn("devin", res["families"])
        r = self._acquire(host="idc03", key="card-a")
        self.assertFalse(r["granted"])
        self.assertEqual(r["reason"], "rate_limit_hold")
        self.assertGreater(r["retry_after_s"], 200)
        # expire the fleet brake + lane mirror, keep stagger window:
        # eligible_at = brake_until + host_offset. Push until far
        # enough back that this host's offset hasn't elapsed ->
        # stagger deny; then past it -> grant.
        host = "idc03"
        off = self.api._devin_lane_stagger_offset(host)
        st = self._state()
        brake = st["brake"]
        now = time.time()
        # brake expired `off - 10`s ago -> eligible in ~10s
        brake["until"] = now - (off - 10)
        self._write_state(st)
        r = self._acquire(host=host, key="card-a")
        self.assertFalse(r["granted"])
        self.assertEqual(r["reason"], "stagger")
        self.assertLessEqual(r["retry_after_s"], 15)
        # stagger window fully past -> grant
        st = self._state()
        st["brake"]["until"] = now - self.api.DEVIN_LANE_STAGGER_MAX_S - 5
        self._write_state(st)
        r = self._acquire(host=host, key="card-a")
        self.assertTrue(r["granted"], r)

    def test_stagger_offsets_differ_per_host(self):
        """Different hosts get different release slots inside the
        stagger window — the thundering-herd spread."""
        offs = {h: self.api._devin_lane_stagger_offset(h)
                for h in ("idc02", "idc03", "mn01", "con01", "tony-dell")}
        self.assertTrue(all(60 <= o < 300 for o in offs.values()))
        self.assertGreater(len(set(offs.values())), 1)
        # deterministic — same host same slot every time
        for h, o in offs.items():
            self.assertEqual(
                self.api._devin_lane_stagger_offset(h), o)

    def test_clear_all_settles_hold_and_banks_hold_seconds(self):
        """POST /brake clear_all closes the devin hold window and
        banks hold_s into today's metrics."""
        self.api.do_brake({"host": "idc02", "family": "devin",
                           "sig": "429", "ttl_s": 300})
        st = self._state()
        brake = st["brake"]
        now = time.time()
        # simulate a hold that ran 100s then was cleared early
        brake["hold_since"] = now - 100
        brake["until"] = now + 300
        self._write_state(st)
        self.api.do_brake({"host": "tony", "clear_all": True})
        day = self._state()["stats"][self.api._ict_day()]
        self.assertGreaterEqual(day["hold_s"], 99.0)
        self.assertLessEqual(day["hold_s"], 101.0)
        # hold no longer denies
        r = self._acquire(host="idc02", key="card-a")
        self.assertTrue(r["granted"], r)

    def test_presence_reports_adopts_and_drops(self):
        """presence reconciles this host+owner's leases to the
        reported set — refresh, adopt, drop."""
        self.api.DEVIN_LANE_CAP = 10
        self._acquire(host="idc02", key="card-a")
        self._acquire(host="idc02", key="card-b")
        # report only card-a -> card-b's lease drops
        res = self.api.do_devin_lane(
            {"op": "presence", "host": "idc02", "owner": "runner-agent",
             "active": [{"key": "card-a", "card": "card-a",
                         "unit": "devin-task-1"}]})
        self.assertEqual(res["inflight"], 1)
        st = self._state()
        self.assertEqual(set(st["leases"]), {"idc02|card-a"})
        # report a card with no lease -> adopted (counts separately
        # from gate-granted claims)
        res = self.api.do_devin_lane(
            {"op": "presence", "host": "mn01", "owner": "kanban-dispatch",
             "active": [{"key": "card-z", "card": "card-z",
                         "unit": "devin-task-9"}]})
        self.assertEqual(res["inflight"], 2)
        day = self._state()["stats"][self.api._ict_day()]
        self.assertEqual(day["adopted"], 1)
        self.assertEqual(day["claims"], 2)  # only the two acquires

    def test_daily_metrics_counters(self):
        """The soak metric: claims issued, denies by reason,
        completed/failed, rate-limit events, hours-in-hold — all
        bucketed per ICT day and pruned past the retention window."""
        self.api.DEVIN_LANE_CAP = 1
        self._acquire(host="idc02", key="card-a")
        self._acquire(host="idc03", key="card-b")   # denied cap
        self.api.do_devin_lane({"op": "release", "host": "idc02",
                                "owner": "runner-agent", "key": "card-a",
                                "ok": True})
        self._acquire(host="idc03", key="card-b")   # granted
        self.api.do_devin_lane({"op": "release", "host": "idc03",
                                "owner": "runner-agent", "key": "card-b",
                                "ok": False})
        day = self._state()["stats"][self.api._ict_day()]
        self.assertEqual(day["claims"], 2)
        self.assertEqual(day["denied_cap"], 1)
        self.assertEqual(day["completed"], 1)
        self.assertEqual(day["failed"], 1)
        self.assertEqual(day["ended"], 2)
        # rate_limits + hold accounting via a brake arm/expiry
        self.api.DEVIN_LANE_CAP = 10
        self.api.do_brake({"host": "idc02", "family": "devin",
                           "sig": "429", "ttl_s": 60})
        st = self._state()
        st["brake"]["hold_since"] = time.time() - 30
        st["brake"]["until"] = time.time() - 1  # already lapsed
        self._write_state(st)
        self.api.do_devin_lane({"op": "status", "host": "idc02"})
        day = self._state()["stats"][self.api._ict_day()]
        self.assertEqual(day["rate_limits"], 1)
        self.assertGreaterEqual(day["hold_s"], 29.0)

    def test_expired_lease_frees_cap(self):
        """A lease past its TTL stops counting — a dead host can't
        hold the fleet slot forever."""
        self._acquire(host="idc02", key="card-a", ttl_s=60)
        st = self._state()
        for ent in st["leases"].values():
            ent["until"] = time.time() - 1
        self._write_state(st)
        r = self._acquire(host="idc03", key="card-b")
        self.assertTrue(r["granted"], r)
        self.assertEqual(r["inflight"], 1)

    def test_gate_disabled_still_records(self):
        """BOARD_API_DEVIN_GATE=0: acquire always grants (kill
        switch) but leases/metrics still record for observability."""
        self.api.DEVIN_LANE_GATE = False
        self.api.DEVIN_LANE_CAP = 1
        r1 = self._acquire(host="idc02", key="card-a")
        r2 = self._acquire(host="idc03", key="card-b")
        self.assertTrue(r1["granted"])
        self.assertTrue(r2["granted"])
        day = self._state()["stats"][self.api._ict_day()]
        self.assertEqual(day["claims"], 2)

    def test_check_and_status_ops(self):
        self.api.DEVIN_LANE_CAP = 1
        self._acquire(host="idc02", key="card-a")
        chk = self.api.do_devin_lane(
            {"op": "check", "host": "idc03", "owner": "runner-agent",
             "key": "card-b"})
        self.assertFalse(chk["granted"])
        self.assertEqual(chk["reason"], "cap")
        self.assertEqual(chk["inflight"], 1)
        st = self.api.do_devin_lane({"op": "status", "host": "idc03"})
        self.assertEqual(st["cap"], 1)
        self.assertEqual(st["inflight"], 1)
        self.assertEqual(st["would_deny"], "cap")
        self.assertEqual(len(st["leases"]), 1)

    def _expire_lane_hold(self):
        """Lapse the mirrored lane brake so the next /brake arm counts
        as a NEW hold window (decay), not an extension."""
        st = self._state()
        st["brake"]["until"] = time.time() - 1
        st["brake"]["hold_since"] = 0
        self._write_state(st)

    def test_adaptive_cap_decays_on_new_holds_recovers_on_clean(self):
        """card devin-lane-adaptive-cap: a NEW devin hold window drops
        effective_cap one step below min(inflight, current cap) —
        floor 1; extensions don't re-decay; once cap_decay_until has
        passed brake-free, effective_cap climbs back to the static
        cap one step per clean hour."""
        self.api.DEVIN_LANE_CAP = 3
        self.api.DEVIN_LANE_CAP_DECAY_S = 100
        self.api.DEVIN_LANE_CLEAN_S = 50
        # fill the lane to the static cap: 3 live leases
        for i in range(3):
            r = self._acquire(host="idc02", key=f"card-{i}")
            self.assertTrue(r["granted"], r)
        self.assertEqual(r["inflight"], 3)
        # brake #1 at live=3 -> effective_cap 2
        self.api.do_brake({"host": "idc02", "family": "devin",
                           "sig": "429", "ttl_s": 60})
        st = self._state()
        self.assertEqual(st["effective_cap"], 2)
        self.assertAlmostEqual(st["cap_decay_until"],
                               time.time() + 100, delta=10)
        # the decayed cap is observable on status (static cap stays 3)
        st_res = self.api.do_devin_lane({"op": "status", "host": "idc02"})
        self.assertEqual(st_res["effective_cap"], 2)
        self.assertEqual(st_res["cap"], 3)
        # extension of the SAME hold window must not decay again
        self.api.do_brake({"host": "idc02", "family": "devin",
                           "sig": "429", "ttl_s": 60})
        self.assertEqual(self._state()["effective_cap"], 2)
        # lapse the hold -> brake #2 is a NEW window -> decay to 1
        self._expire_lane_hold()
        self.api.do_brake({"host": "idc02", "family": "devin",
                           "sig": "429", "ttl_s": 60})
        self.assertEqual(self._state()["effective_cap"], 1)
        # brake #3 -> floor holds at 1
        self._expire_lane_hold()
        self.api.do_brake({"host": "idc02", "family": "devin",
                           "sig": "429", "ttl_s": 60})
        self.assertEqual(self._state()["effective_cap"], 1)
        # recovery: decay window (100s) + clean hours (50s each).
        # decay_until ~ now+100 from brake#3; push it 160s into the
        # past -> 160//50 = 3 clean steps -> cap back to 3.
        self._expire_lane_hold()
        st = self._state()
        st["cap_decay_until"] = time.time() - 160
        st["cap_recover_anchor"] = st["cap_decay_until"]
        self._write_state(st)
        res = self.api.do_devin_lane({"op": "status", "host": "idc02"})
        self.assertEqual(res["effective_cap"], 3)
        st = self._state()
        self.assertNotIn("cap_decay_until", st)
        self.assertNotIn("cap_recover_anchor", st)

    def test_adaptive_cap_partial_recovery_steps(self):
        """Recovery is gradual: one CLEAN_S of brake-free time past
        the decay window restores exactly one cap step."""
        self.api.DEVIN_LANE_CAP = 3
        self.api.DEVIN_LANE_CAP_DECAY_S = 100
        self.api.DEVIN_LANE_CLEAN_S = 50
        for i in range(3):
            self.assertTrue(self._acquire(
                host="idc02", key=f"card-{i}")["granted"])
        self.api.do_brake({"host": "idc02", "family": "devin",
                           "sig": "429", "ttl_s": 60})
        self.assertEqual(self._state()["effective_cap"], 2)
        self._expire_lane_hold()
        st = self._state()
        # decay_until just passed (10s ago), no clean hour yet -> no step
        st["cap_decay_until"] = time.time() - 10
        st["cap_recover_anchor"] = st["cap_decay_until"]
        self._write_state(st)
        res = self.api.do_devin_lane({"op": "status", "host": "idc02"})
        self.assertEqual(res["effective_cap"], 2)
        # 60s past decay with anchor pinned at decay_until -> one
        # clean step (60//50) restores the decayed step -> 3
        st = self._state()
        st["cap_decay_until"] = time.time() - 60
        st["cap_recover_anchor"] = st["cap_decay_until"]
        st["effective_cap"] = 2
        self._write_state(st)
        res = self.api.do_devin_lane({"op": "status", "host": "idc02"})
        self.assertEqual(res["effective_cap"], 3)

    def test_daily_completed_cap_soft_throttles_to_trickle(self):
        """Soft-throttle (card devin-lane-governance-soft-throttle-
        hone-c9d7bb): over the daily spend budget the lane no longer
        stops — claim_cap drops to 1 and a capped day still trickles
        one job at a time. A busy trickle slot denies daily_cap with a
        SHORT retry (slot frees on release), not a midnight lockout."""
        self.api.DEVIN_LANE_CAP = 5
        self.api.DEVIN_LANE_DAILY_COMPLETED_CAP = 2
        for key in ("card-1", "card-2"):
            r = self._acquire(host="idc02", key=key)
            self.assertTrue(r["granted"], r)
            rel = self.api.do_devin_lane(
                {"op": "release", "host": "idc02", "owner": "runner-agent",
                 "key": key, "ok": True})
            self.assertTrue(rel["released"])
        # over budget but inflight=0 -> the trickle slot is free: grant
        r3 = self._acquire(host="idc03", key="card-3")
        self.assertTrue(r3["granted"], r3)
        self.assertTrue(r3["throttled"])
        self.assertEqual(r3["claim_cap"], 1)
        self.assertEqual(r3["daily_spent"], 2)
        # trickle slot now busy -> next NEW claim denies daily_cap with
        # a seconds-scale retry, and the denial is counted
        r4 = self._acquire(host="idc02", key="card-4")
        self.assertFalse(r4["granted"])
        self.assertEqual(r4["reason"], "daily_cap")
        self.assertLessEqual(r4["retry_after_s"], 120)
        day = self._state()["stats"][self.api._ict_day()]
        self.assertEqual(day["denied_daily_cap"], 1)
        st = self.api.do_devin_lane({"op": "status", "host": "idc03"})
        self.assertEqual(st["daily_completed_cap"], 2)
        self.assertEqual(st["today_completed"], 2)
        self.assertEqual(st["today_failed"], 0)
        self.assertEqual(st["daily_spent"], 2)
        self.assertTrue(st["throttled"])
        self.assertEqual(st["claim_cap"], 1)
        self.assertEqual(st["would_deny"], "daily_cap")
        chk = self.api.do_devin_lane(
            {"op": "check", "host": "idc03", "owner": "runner-agent",
             "key": "card-4"})
        self.assertFalse(chk["granted"])
        self.assertEqual(chk["reason"], "daily_cap")
        self.assertEqual(chk["claim_cap"], 1)
        # the trickle session ends -> the next claim trickles through
        rel = self.api.do_devin_lane(
            {"op": "release", "host": "idc03", "owner": "runner-agent",
             "key": "card-3", "ok": True})
        self.assertTrue(rel["released"])
        r5 = self._acquire(host="idc02", key="card-5")
        self.assertTrue(r5["granted"], r5)
        # 0 disables the daily budget entirely
        self.api.DEVIN_LANE_DAILY_COMPLETED_CAP = 0
        st = self.api.do_devin_lane({"op": "status", "host": "idc02"})
        self.assertFalse(st["throttled"])
        self.assertEqual(st["claim_cap"], 5)

    def test_daily_spend_counts_failed_sessions(self):
        """Honest spend: a FAILED session burns ACUs too — completed +
        failed both count toward the daily budget (the 26-claims /
        23-completed / 3-failed under-count this fixes)."""
        self.api.DEVIN_LANE_CAP = 5
        self.api.DEVIN_LANE_DAILY_COMPLETED_CAP = 1
        r = self._acquire(host="idc02", key="card-f")
        self.assertTrue(r["granted"], r)
        rel = self.api.do_devin_lane(
            {"op": "release", "host": "idc02", "owner": "runner-agent",
             "key": "card-f", "ok": False})
        self.assertTrue(rel["released"])
        day = self._state()["stats"][self.api._ict_day()]
        self.assertEqual(day["failed"], 1)
        self.assertEqual(day["completed"], 0)
        # spent=1 >= cap=1 -> throttled even though nothing completed
        st = self.api.do_devin_lane({"op": "status", "host": "idc03"})
        self.assertTrue(st["throttled"])
        self.assertEqual(st["daily_spent"], 1)
        self.assertEqual(st["today_failed"], 1)
        self.assertEqual(st["claim_cap"], 1)
        # trickle still grants when the slot is free
        r2 = self._acquire(host="idc03", key="card-g")
        self.assertTrue(r2["granted"], r2)

    def test_day_cap_still_hard_stops_under_throttle(self):
        """DAY_CAP remains the hard bound: once claims+adopted hit it,
        the lane denies until ICT midnight even though the spend-budget
        trickle would otherwise keep one slot open."""
        self.api.DEVIN_LANE_CAP = 5
        self.api.DEVIN_LANE_DAILY_COMPLETED_CAP = 1
        self.api.DEVIN_LANE_DAY_CAP = 2
        for i, key in enumerate(("card-1", "card-2")):
            r = self._acquire(host="idc02", key=key)
            self.assertTrue(r["granted"], r)
            self.api.do_devin_lane(
                {"op": "release", "host": "idc02",
                 "owner": "runner-agent", "key": key, "ok": True})
        # spent=2 >= 1 (throttled) AND day_used=2 >= 2 (hard bound)
        d = self._acquire(host="idc03", key="card-3")
        self.assertFalse(d["granted"])
        self.assertEqual(d["reason"], "day_cap")
        self.assertGreater(d["retry_after_s"], 0)
        st = self.api.do_devin_lane({"op": "status", "host": "idc03"})
        self.assertEqual(st["would_deny"], "day_cap")
        self.assertTrue(st["throttled"])
        self.assertEqual(st["day_used"], 2)

    def test_queue_view_surfaces_lane_pressure(self):
        """Spillover signal: /queue carries lanes.devin — the spend
        budget, throttle state and claim_cap are visible to consumers
        that never call /devin-lane."""
        self.api.DEVIN_LANE_CAP = 5
        self.api.DEVIN_LANE_DAILY_COMPLETED_CAP = 2
        for key in ("card-1", "card-2"):
            self.assertTrue(self._acquire(host="idc02", key=key)["granted"])
            self.api.do_devin_lane(
                {"op": "release", "host": "idc02",
                 "owner": "runner-agent", "key": key, "ok": True})
        saved = (self.api.load_cards, self.api._ready_load)
        self.api.load_cards = lambda: {"cards": []}
        self.api._ready_load = lambda: {"hosts": {}}
        try:
            v = self.api.queue_view()
        finally:
            self.api.load_cards, self.api._ready_load = saved
        lane = v["lanes"]["devin"]
        self.assertTrue(lane["gate"])
        self.assertTrue(lane["throttled"])
        self.assertEqual(lane["claim_cap"], 1)
        self.assertEqual(lane["daily_spent"], 2)
        self.assertEqual(lane["daily_completed_cap"], 2)
        self.assertEqual(lane["today_completed"], 2)
        # trickle slot free -> no deny, but the pressure is still
        # surfaced proactively (this is the reroute signal)
        self.assertEqual(lane["would_deny"], "")
        self.assertEqual(lane["inflight"], 0)

    def test_cap_denial_retry_hint_and_owner_counters(self):
        self.api.DEVIN_LANE_CAP = 1
        self.api.DEVIN_LANE_CAP_RETRY_S = 60
        g = self._acquire(host="idc02", key="card-a", owner="runner-agent")
        self.assertTrue(g["granted"], g)
        self.assertIn("day_cap", g)
        self.assertEqual(g["day_used"], 1)
        d1 = self._acquire(host="idc03", key="card-b", owner="kanban-dispatch")
        self.assertFalse(d1["granted"])
        self.assertEqual(d1["reason"], "cap")
        self.assertGreaterEqual(d1["retry_after_s"], 60)
        self.assertLess(d1["retry_after_s"], 90)
        # deterministic per host
        d1_again = self._acquire(host="idc03", key="card-b", owner="kanban-dispatch")
        self.assertEqual(d1["retry_after_s"], d1_again["retry_after_s"])
        retries = {
            self._acquire(host=h, key=f"card-{h}", owner="runner-agent")["retry_after_s"]
            for h in ("idc02", "idc03", "mn01", "con01", "tony-dell")
        }
        self.assertTrue(all(60 <= r < 90 for r in retries))
        self.assertGreater(len(retries), 1)
        day = self._state()["stats"][self.api._ict_day()]
        self.assertEqual(day["claims_by_owner"]["runner-agent"], 1)
        self.assertEqual(day["claims_by_host"]["idc02"], 1)
        self.assertEqual(day["denied_by_owner"]["idc03:kanban-dispatch"], 2)

    def test_day_cap_blocks_claims_plus_adopted_and_exempts_refresh_presence(self):
        self.api.DEVIN_LANE_CAP = 5
        self.api.DEVIN_LANE_DAY_CAP = 2
        g = self._acquire(host="idc02", key="card-1", owner="runner-agent")
        self.assertTrue(g["granted"], g)
        self.assertEqual(g["day_cap"], 2)
        self.assertEqual(g["day_used"], 1)
        pres = self.api.do_devin_lane({
            "op": "presence", "host": "mn01", "owner": "kanban-dispatch",
            "active": [{"key": "card-pre", "card": "card-pre", "unit": "u1"}],
        })
        self.assertEqual(pres["inflight"], 2)
        d = self._acquire(host="idc03", key="card-2", owner="runner-agent")
        self.assertFalse(d["granted"])
        self.assertEqual(d["reason"], "day_cap")
        self.assertGreater(d["retry_after_s"], 0)
        self.assertEqual(d["day_cap"], 2)
        self.assertEqual(d["day_used"], 2)
        # refresh & presence stay ungated
        ref = self._acquire(host="idc02", key="card-1", owner="runner-agent")
        self.assertTrue(ref["granted"])
        self.assertEqual(ref["reason"], "refresh")
        pres2 = self.api.do_devin_lane({
            "op": "presence", "host": "mn01", "owner": "kanban-dispatch",
            "active": [{"key": "card-pre", "card": "card-pre", "unit": "u1"}],
        })
        self.assertEqual(pres2["inflight"], 2)
        # status & check expose day_cap/day_used
        st = self.api.do_devin_lane({"op": "status", "host": "idc03"})
        self.assertEqual(st["day_cap"], 2)
        self.assertEqual(st["day_used"], 2)
        self.assertEqual(st["would_deny"], "day_cap")
        chk = self.api.do_devin_lane({"op": "check", "host": "idc03", "key": "card-2"})
        self.assertEqual(chk["day_cap"], 2)
        self.assertEqual(chk["day_used"], 2)
        self.assertEqual(chk["reason"], "day_cap")
        day = self._state()["stats"][self.api._ict_day()]
        self.assertEqual(day["denied_day_cap"], 1)
        # 0 disables
        self.api.DEVIN_LANE_DAY_CAP = 0
        self.assertTrue(self._acquire(host="idc03", key="card-2")["granted"])

    def test_unknown_op_and_bad_host_rejected(self):
        with self.assertRaises(ValueError):
            self.api.do_devin_lane({"op": "explode", "host": "idc02"})
        with self.assertRaises(ValueError):
            self.api.do_devin_lane({"op": "status", "host": "bad host!"})


class RunnerAgentDevinLaneTest(unittest.TestCase):
    """runner-agent client contract: fail-open, deny mapping,
    devin-only predicate, claim_pass gate placement."""

    @classmethod
    def setUpClass(cls):
        cls.m = _load("runner_agent_devin_lane", "runner-agent.py")

    def setUp(self):
        m = self.m
        self._saved = {}
        for k in ("STATE_DIR", "RATELIMIT_FILE", "RETRY_FILE",
                  "RETRY_MAX", "HOST", "CAP", "MAX_LOAD_PC",
                  "WAITING_GATE", "DEVIN_LANE_ON", "DEVIN_LANE_TTL_S",
                  "DEVIN_LANE_TIMEOUT_S", "API", "OPENCODE_LANES",
                  "CLAUDE_LANES", "KK_MAC_LANES", "NLM_LANES",
                  "JEV_LANE", "DEFER_FILE", "WAITING_KILL",
                  "RATELIMIT_COOLDOWN_S", "claimable", "claim_executor",
                  "_claim_uses_devin", "start_task", "_claim_order",
                  "_capacity_reason", "ratelimit_blocked_merged",
                  "FLEET_BRAKE_ENABLED", "note_defer", "retry_gate",
                  "blocker_released", "_card_rec", "WAITING_NEVER",
                  "gpu_preflight", "push_guard_reason",
                  "executor_defer_reason", "dr_module",
                  "self_stale_reason", "card_profile", "classify_lane",
                  "LAST_PRIMER_LINES", "LAST_GOOD_LINES", "_notify",
                  "kk_mac_servable", "_devin_lane_post"):
            if hasattr(m, k):
                self._saved[k] = getattr(m, k)
        self._tmpdir = tempfile.TemporaryDirectory()
        m.STATE_DIR = Path(self._tmpdir.name)
        m.RATELIMIT_FILE = m.STATE_DIR / "ratelimit.json"
        m.RETRY_FILE = m.STATE_DIR / "retry-ledger.json"
        m.DEFER_FILE = m.STATE_DIR / "defer-notes.json"
        m.WAITING_KILL = m.STATE_DIR / "no-claim"
        m.RATELIMIT_COOLDOWN_S = 1800
        m.RETRY_MAX = 3
        m.HOST = "testhost"
        m.CAP = 2
        m.MAX_LOAD_PC = 0
        m.WAITING_GATE = "off"
        m.DEVIN_LANE_ON = True
        m.DEVIN_LANE_TTL_S = 900
        m.DEVIN_LANE_TIMEOUT_S = 1
        m.API = "http://127.0.0.1:1"
        m.OPENCODE_LANES = False
        m.CLAUDE_LANES = False
        m.KK_MAC_LANES = False
        m.NLM_LANES = False
        m.JEV_LANE = "0"
        self._saved_post = m._devin_lane_post
        self.posts = []
        m._devin_lane_post = lambda op, body=None: (
            self.posts.append((op, body))
            or {"op": op, "granted": True})

    def tearDown(self):
        m = self.m
        for k, v in self._saved.items():
            setattr(m, k, v)
        m._devin_lane_post = self._saved_post
        self._tmpdir.cleanup()

    def _card(self, cid="c1", **action):
        a = {"status": "queued", "type": "dispatch"}
        a.update(action)
        return {"id": cid, "title": cid, "column": "backlog",
                "action": a}

    def test_acquire_fail_open_on_error(self):
        m = self.m
        m._devin_lane_post = lambda *a, **k: None
        ok, why = m.devin_lane_acquire("c1")
        self.assertTrue(ok)
        self.assertEqual(why, "")
        m.DEVIN_LANE_ON = False
        ok, _ = m.devin_lane_acquire("c1")
        self.assertTrue(ok)  # opted out — still proceeds

    def test_acquire_deny_maps_reason(self):
        m = self.m
        m._devin_lane_post = lambda *a, **k: {
            "granted": False, "reason": "cap", "retry_after_s": 0}
        ok, why = m.devin_lane_acquire("c1")
        self.assertFalse(ok)
        self.assertIn("cap", why)
        m._devin_lane_post = lambda *a, **k: {
            "granted": False, "reason": "rate_limit_hold",
            "retry_after_s": 1500}
        ok, why = m.devin_lane_acquire("c1")
        self.assertFalse(ok)
        self.assertIn("hold", why)

    def test_acquire_caches_denial_and_release_clears_cap(self):
        m = self.m
        calls = []
        def stub(op, body=None):
            calls.append(op)
            if op == "acquire":
                return {"granted": False, "reason": "cap", "retry_after_s": 75}
            return {"released": True}
        m._devin_lane_post = stub
        ok1, why1 = m.devin_lane_acquire("c1")
        ok2, why2 = m.devin_lane_acquire("c2")
        self.assertFalse(ok1)
        self.assertFalse(ok2)
        self.assertIn("cap", why1)
        self.assertIn("cap", why2)
        self.assertEqual(calls, ["acquire"])
        # release clears cap cache -> next acquire calls server again
        m.devin_lane_release("c1", ok=True)
        m.devin_lane_acquire("c3")
        self.assertEqual(calls, ["acquire", "release", "acquire"])

    def test_claim_uses_devin_predicate(self):
        m = self.m
        # explicit devin pin -> gated
        self.assertTrue(m._claim_uses_devin(
            self._card(executor="devin"), "dispatch"))
        # default '' path -> gated
        self.assertTrue(m._claim_uses_devin(self._card(), "dispatch"))
        # non-dispatch types never touch the devin quota
        self.assertFalse(m._claim_uses_devin(
            self._card(type="script", script={"cmd": "x"}), "script"))
        # resolved non-devin executors stay ungated
        for ex in ("opencode", "claude", "nlm_batch"):
            self.assertFalse(m._claim_uses_devin(
                self._card(executor=ex), "dispatch"), ex)
        # kk_mac_local resolves remote only when THIS host can serve
        # the lane — servable stays ungated
        m.kk_mac_servable = lambda: True
        self.assertFalse(m._claim_uses_devin(
            self._card(executor="kk_mac_local"), "dispatch"))
        # unservable kk_mac falls back to the devin path -> gated
        m.kk_mac_servable = lambda: False
        self.assertTrue(m._claim_uses_devin(
            self._card(executor="kk_mac_local"), "dispatch"))
        # opencode lane route (free_lane + profile + OPENCODE_LANES)
        # is not a devin claim even on the '' executor path
        m.OPENCODE_LANES = True
        card = self._card(lane="free_lane", agent_profile="ops-readonly")
        self.assertFalse(m._claim_uses_devin(card, "dispatch"))
        m.OPENCODE_LANES = False

    def test_st_uses_devin_flag_and_fallback(self):
        m = self.m
        # explicit flag wins
        self.assertTrue(m._st_uses_devin(
            {"devin_lane": True, "unit": "x", "ex": "opencode"}))
        self.assertFalse(m._st_uses_devin(
            {"devin_lane": False, "unit": "devin-task-1", "ex": ""}))
        # legacy entries: devin-task unit + devin-ish executor
        self.assertTrue(m._st_uses_devin(
            {"unit": "devin-task-abc", "ex": ""}))
        self.assertTrue(m._st_uses_devin(
            {"unit": "devin-task-abc", "ex": "devin"}))
        # claude-dispatch shares the devin-task- name — ex excludes it
        self.assertFalse(m._st_uses_devin(
            {"unit": "devin-task-abc", "ex": "claude"}))
        self.assertFalse(m._st_uses_devin(
            {"unit": "opencode-x", "ex": "opencode"}))
        # parked awaiting-input claims hold no session
        self.assertFalse(m._st_uses_devin(
            {"devin_lane": True, "job_awaiting": {"q": "?"}}))

    def test_claim_pass_acquires_before_claim_post(self):
        """A devin claim takes the lease BEFORE /action do=claim; a
        deny leaves the card queued with a defer note and no claim."""
        m = self.m
        card = self._card(cid="c-devin", executor="devin")
        card_op = self._card(cid="c-open", executor="opencode")
        cards = [card, card_op]
        posts = []
        m.api = lambda path, body=None: (
            posts.append((path, body))
            or ({"cards": cards} if path == "/cards" else {"ok": True}))
        m.claimable = lambda c: "dispatch"
        m.claim_executor = lambda c: str(
            (c.get("action") or {}).get("executor") or "")
        m._claim_uses_devin = lambda c, t: (
            str((c.get("action") or {}).get("executor")) == "devin")
        m.start_task = lambda c, t: ("devin-task-x", "tid-x", "")
        m._claim_order = lambda cs: cs
        m._capacity_reason = lambda st: ""
        m.ratelimit_blocked_merged = lambda: (set(), set(), set())
        m.FLEET_BRAKE_ENABLED = False
        m.note_defer = lambda *a, **k: posts.append(("defer", a))
        m.retry_gate = lambda c: ""
        m.blocker_released = lambda b: True
        m._card_rec = lambda c: "R0"
        m.WAITING_NEVER = set()
        m.gpu_preflight = lambda c: ""
        m.push_guard_reason = lambda c: ""
        m.executor_defer_reason = lambda c: ""
        m.dr_module = lambda: None
        m.self_stale_reason = lambda: ""
        m.card_profile = lambda c: ""
        m.classify_lane = lambda c: "devin"
        m.LAST_PRIMER_LINES = []
        m.LAST_GOOD_LINES = []
        m._notify = lambda *a, **k: None
        # deny the devin lane -> no claim POST for c-devin
        self.posts = []
        m._devin_lane_post = lambda op, body=None: (
            self.posts.append((op, body))
            or {"op": op, "granted": False, "reason": "cap",
                "retry_after_s": 0, "inflight": 1, "cap": 1})
        st = {}
        with mock.patch("sys.stdout", io.StringIO()):
            m.claim_pass(st)
        claims = [b for p, b in posts
                  if p == "/action" and isinstance(b, dict)
                  and b.get("do") == "claim"]
        self.assertFalse(any(b.get("id") == "c-devin" for b in claims),
                         f"denied devin card must not claim: {claims}")
        self.assertTrue(any(b.get("id") == "c-open" for b in claims),
                        f"non-devin card still claims: {claims}")
        # acquire ran BEFORE the claim POST ordering-wise (op logged)
        self.assertTrue(any(op == "acquire" for op, _b in self.posts))

    def test_claim_pass_granted_sets_state_flag(self):
        m = self.m
        card = self._card(cid="c-devin", executor="devin")
        posts = []
        m.api = lambda path, body=None: (
            posts.append((path, body))
            or ({"cards": [card]} if path == "/cards" else {"ok": True}))
        m.claimable = lambda c: "dispatch"
        m.claim_executor = lambda c: "devin"
        m._claim_uses_devin = lambda c, t: True
        m.start_task = lambda c, t: ("devin-task-t1", "t1", "")
        m._claim_order = lambda cs: cs
        m._capacity_reason = lambda st: ""
        m.ratelimit_blocked_merged = lambda: (set(), set(), set())
        m.FLEET_BRAKE_ENABLED = False
        m.retry_gate = lambda c: ""
        m.blocker_released = lambda b: True
        m._card_rec = lambda c: "R0"
        m.WAITING_NEVER = set()
        m.gpu_preflight = lambda c: ""
        m.push_guard_reason = lambda c: ""
        m.executor_defer_reason = lambda c: ""
        m.dr_module = lambda: None
        m.self_stale_reason = lambda: ""
        m.card_profile = lambda c: ""
        m.LAST_PRIMER_LINES = []
        m.LAST_GOOD_LINES = []
        m._notify = lambda *a, **k: None
        st = {}
        with mock.patch("sys.stdout", io.StringIO()):
            m.claim_pass(st)
        self.assertIn("c-devin", st)
        self.assertTrue(st["c-devin"].get("devin_lane"))
        # presence reports the tracked devin claim
        self.posts = []
        m.devin_lane_presence(st)
        pres = [b for op, b in self.posts if op == "presence"]
        self.assertEqual(len(pres), 1)
        self.assertEqual(pres[0]["active"][0]["key"], "c-devin")


class KanbanDispatchDevinLaneTest(unittest.TestCase):
    """kanban-dispatch client contract + the phase-B revert."""

    @classmethod
    def setUpClass(cls):
        cls.m = _load("kanban_dispatch_devin_lane", "kanban-dispatch.py")

    def setUp(self):
        m = self.m
        self._saved = {}
        for k in ("DEVIN_LANE_ON", "DEVIN_LANE_TTL_S",
                  "DEVIN_LANE_TIMEOUT_S", "HOST", "LOCK"):
            if hasattr(m, k):
                self._saved[k] = getattr(m, k)
        self._tmpdir = tempfile.TemporaryDirectory()
        t = Path(self._tmpdir.name)
        m.DEVIN_LANE_ON = True
        m.DEVIN_LANE_TTL_S = 900
        m.DEVIN_LANE_TIMEOUT_S = 1
        m.HOST = "testhost"
        m.LOCK = t / "board-api.lock"
        self._saved_post = m._devin_lane_post
        self.posts = []
        m._devin_lane_post = lambda op, body=None: (
            self.posts.append((op, body))
            or {"op": op, "granted": True})

    def tearDown(self):
        m = self.m
        for k, v in self._saved.items():
            setattr(m, k, v)
        m._devin_lane_post = self._saved_post
        self._tmpdir.cleanup()

    def test_gate_reason_and_slots_mapping(self):
        m = self.m
        m._devin_lane_post = lambda *a, **k: None
        self.assertEqual(m.devin_lane_gate_reason(), "")
        self.assertIsNone(m.devin_lane_slots())
        m._devin_lane_post = lambda *a, **k: {
            "gate": True, "cap": 1, "inflight": 0, "would_deny": "",
            "retry_after_s": 0}
        self.assertEqual(m.devin_lane_gate_reason(), "")
        self.assertEqual(m.devin_lane_slots(), 1)
        m._devin_lane_post = lambda *a, **k: {
            "gate": True, "cap": 1, "inflight": 1, "would_deny": "cap",
            "retry_after_s": 0}
        self.assertIn("cap", m.devin_lane_gate_reason())
        self.assertEqual(m.devin_lane_slots(), 0)
        m._devin_lane_post = lambda *a, **k: {
            "gate": True, "cap": 2, "inflight": 1,
            "would_deny": "stagger", "retry_after_s": 42}
        self.assertIn("stagger", m.devin_lane_gate_reason())
        self.assertEqual(m.devin_lane_slots(), 0)

    def test_status_floor_debounce_and_acquire_deny_cache(self):
        m = self.m
        calls = []
        def stub_status(op, body=None):
            calls.append(op)
            return {"gate": True, "cap": 1, "inflight": 0, "would_deny": "",
                    "retry_after_s": 0}
        m._devin_lane_post = stub_status
        self.assertEqual(m.devin_lane_gate_reason(), "")
        self.assertEqual(m.devin_lane_slots(), 1)
        self.assertEqual(calls, ["status"])

        calls_a = []
        def stub_deny(op, body=None):
            calls_a.append(op)
            return {"granted": False, "reason": "daily_cap",
                    "retry_after_s": 600}
        m._devin_lane_post = stub_deny
        ok1, why1 = m.devin_lane_acquire("card-1")
        ok2, why2 = m.devin_lane_acquire("card-2")
        self.assertFalse(ok1)
        self.assertFalse(ok2)
        self.assertIn("daily completed cap", why1)
        self.assertIn("daily completed cap", why2)
        self.assertEqual(calls_a, ["acquire"])

    def test_ratelimit_record_posts_fleet_brake(self):
        """kanban-dispatch only runs devin units — every local
        cooldown is a devin-family fleet-brake event (the shared
        hold that stops the thundering herd)."""
        m = self.m
        calls = []
        self._saved_rl = m.RATELIMIT_FILE
        m.RATELIMIT_FILE = Path(self._tmpdir.name) / "rl.json"
        try:
            with mock.patch.object(m, "fleet_brake_post",
                                   lambda *a: calls.append(a)):
                m.ratelimit_record("devin-task-x", "429 too many")
            self.assertEqual(calls, [("devin", "429 too many",
                                      "devin-task-x")])
        finally:
            m.RATELIMIT_FILE = self._saved_rl

    def test_lane_defer_revert_unburns_attempt(self):
        """A phase-B acquire deny hands the phase-A claim back:
        attempts -1, status re-queued, runner/task cleared — the
        gate never launched anything so it isn't an attempt."""
        m = self.m
        card_path = Path(self._tmpdir.name) / "card-x.yml"
        card = {"id": "card-x", "title": "x", "column": "doing",
                "action": {"status": "starting", "runner": "testhost",
                           "attempts": 1, "type": "dispatch",
                           "repo": "chaba"},
                "claim": {"since": "2026-12-15 12:00", "session": "t-1"},
                "comms": []}
        import yaml
        card_path.write_text(yaml.safe_dump(card))
        out = m._lane_defer_revert(card_path, "card-x",
                                   "fleet devin concurrency cap reached")
        self.assertIn("devin-lane deferred", out)
        import yaml as _y
        got = _y.safe_load(card_path.read_text())
        a = got["action"]
        self.assertEqual(a["status"], "queued")
        self.assertEqual(a["attempts"], 0)
        self.assertNotIn("runner", a)
        self.assertNotIn("task_id", a)
        self.assertEqual(got["column"], "backlog")
        self.assertNotIn("session", got.get("claim") or {})
        # the defer reason is on the card comms (debounced)
        self.assertTrue(any("devin-lane" in str(c.get("text") or "")
                            for c in got.get("comms") or []))

    def test_lane_defer_revert_noop_when_claim_moved(self):
        m = self.m
        card_path = Path(self._tmpdir.name) / "card-y.yml"
        import yaml
        card_path.write_text(yaml.safe_dump(
            {"id": "card-y", "title": "y", "column": "backlog",
             "action": {"status": "running", "runner": "otherhost"},
             "comms": []}))
        out = m._lane_defer_revert(card_path, "card-y", "cap")
        self.assertIn("nothing to revert", out)


if __name__ == "__main__":
    unittest.main()
