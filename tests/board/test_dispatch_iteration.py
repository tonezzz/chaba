"""Tests for scripts/board/dispatch_iteration.py — the shadow-mode
iteration loop (card kanban-iteration-control, OPS-3866).

Covers: collect fail-softness, catalog normalization/dedup, urgency x
resource-fit scoring, the shadow activation plan, ledger writes, and
the structural no-mutation invariant (GET paths only, --activate
refused).
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import time
import unittest
import unittest.mock
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "board"))

_spec = importlib.util.spec_from_file_location(
    "dispatch_iteration",
    REPO / "scripts" / "board" / "dispatch_iteration.py")
di = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(di)

# Isolate run_once/collect fixtures from host-local state: the real
# converge-check.json census drift and opencode stage.json on the dev
# host would otherwise leak census-drift/lane-stage items into every
# fixture's plan and actuation results. Empty census -> ok, zero
# actionable pairs; missing stage dir -> skipped-ok. Tests that need
# real values patch these env vars themselves.
_FIXTURE_TMP = tempfile.TemporaryDirectory()
_FIXTURE_CC = Path(_FIXTURE_TMP.name) / "converge-check.json"
_FIXTURE_CC.write_text(json.dumps({"census": {}}))
os.environ["CONVERGE_STATE"] = str(_FIXTURE_CC)
os.environ["OPENCODE_LANE_STATE"] = str(
    Path(_FIXTURE_TMP.name) / "no-opencode-lane")
_FIXTURE_JH = Path(_FIXTURE_TMP.name) / "job-health-sweep.json"
_FIXTURE_JH.write_text(json.dumps({"host": "fixture", "jobs": {}}))
os.environ["JOB_HEALTH_STATE"] = str(_FIXTURE_JH)

NOW = datetime(2026, 12, 31, 12, 0, tzinfo=di._BANGKOK)


def card(cid, column="backlog", **kw):
    c = {"id": cid, "ref": f"OPS-{cid}", "title": f"card {cid}",
         "column": column, "priority": "medium",
         "updated": (NOW - timedelta(days=2)).isoformat(),
         "spec": "do the thing", "action": {"status": "idle",
                                          "executor": "devin",
                                          "type": "repo"},
         "requests": [], "claim": {}, "awaiting_action": False}
    c.update(kw)
    return c


def payloads(**over):
    base = {
        "queue": {"ok": True, "queued": [], "human_waiting": [],
                  "claimed": [], "counts": {"queued": 0,
                                            "human_waiting": 0,
                                            "claimed": 0},
                  "hosts": {}},
        "cards": {"cards": []},
        "devin_lane": {"ok": True, "would_deny": None, "inflight": 0,
                       "cap": 8, "effective_cap": 8},
        "brake": {"ok": True, "families": {}},
        "needs_you": {"items": []},
        "fleet_vitals": {"ok": True, "hosts": {}},
        "job_health": None,
        "focus_inbox": {"entries": []},
    }
    base.update(over)
    return base


class FakeFetch:
    """Records every request; serves canned payloads by path prefix."""

    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def __call__(self, api, path, timeout=30):
        self.calls.append((api, path))
        for prefix, value in self.routes.items():
            if path.startswith(prefix):
                if isinstance(value, Exception):
                    raise value
                return value
        return {}


class Collect(unittest.TestCase):
    def test_all_sources_ok(self):
        fetch = FakeFetch({"/queue": {"ok": True},
                           "/cards": {"cards": []},
                           "/devin-lane": {"ok": True},
                           "/brake": {"ok": True},
                           "/board/needs-you": {"items": []},
                           "/fleet-vitals": {"ok": True}})
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            (repo / "docs/ssot/focus-inbox").mkdir(parents=True)
            p, health = di.collect(fetch, "http://x", repo)
        self.assertTrue(all(v["ok"] for v in health.values()))
        # job_health has no local file in tmp HOME? it reads real HOME —
        # either ok or a recorded degradation, never an exception.
        self.assertIn("queue", p)
        self.assertTrue(all(not c[0].endswith("POST") for c in fetch.calls))

    def test_dead_source_degrades_not_fatal(self):
        fetch = FakeFetch({"/queue": RuntimeError("down"),
                           "/cards": {"cards": []}})
        with tempfile.TemporaryDirectory() as td:
            p, health = di.collect(fetch, "http://x", Path(td))
        self.assertFalse(health["queue"]["ok"])
        self.assertIn("error", health["queue"])
        self.assertIsNone(p["queue"])


class Catalog(unittest.TestCase):
    def test_dispatch_candidate_detection(self):
        cards = [card("a"),
                 card("b", spec=None, brief=None),          # no spec -> no
                 card("c", awaiting_action=True),           # parked -> no
                 card("d", action={"status": "queued"}),    # queued -> no
                 card("e", action={"executor": "manual"})]  # manual -> still candidate? see decide
        p = payloads(cards={"cards": cards})
        items = di.catalog(p, NOW)
        cands = [i for i in items if i["kind"] == "dispatch-candidate"]
        ids = {i["id"] for i in cands}
        self.assertIn("a", ids)
        self.assertIn("e", ids)   # catalog includes; decide skips manual
        self.assertNotIn("b", ids)
        self.assertNotIn("c", ids)
        self.assertNotIn("d", ids)

    def test_failed_and_awaiting_kinds(self):
        cards = [card("f", action={"status": "failed", "executor": "devin"}),
                 card("g", awaiting_action=True,
                      requests=[{"id": "r1", "status": "open"}])]
        items = di.catalog(payloads(cards={"cards": cards}), NOW)
        kinds = {(i["kind"], i["id"]) for i in items}
        self.assertIn(("failed", "f"), kinds)
        self.assertIn(("awaiting", "g"), kinds)

    def test_needs_you_maps_and_dedups(self):
        c = card("h", column="review")
        p = payloads(cards={"cards": [c]},
                     needs_you={"items": [
                         {"kind": "stale-review", "card": {"id": "h"}},
                         {"kind": "request",
                          "card": {"id": "h"},
                          "request": {"id": "r1"}}]})
        items = di.catalog(p, NOW)
        kinds = [i["kind"] for i in items if i["id"] == "h"]
        self.assertIn("review-stale", kinds)
        self.assertIn("ask", kinds)

    def test_queue_items_become_queued_kind(self):
        p = payloads(queue={"queued": [{"id": "q1", "eligible": ["idc02"],
                                        "blocked": {}}],
                             "human_waiting": [{"id": "w1",
                                                "kind": "human",
                                                "reason": "needs tony"}],
                             "claimed": [{"id": "c1", "host": "mn01",
                                          "status": "running"}],
                             "counts": {}, "hosts": {}})
        items = di.catalog(p, NOW)
        kinds = {(i["kind"], i["id"]) for i in items}
        self.assertIn(("queued", "q1"), kinds)
        self.assertIn(("wait", "w1"), kinds)
        self.assertIn(("claimed", "c1"), kinds)

    def test_job_health_failures_become_items(self):
        p = payloads(job_health={"host": "idc03", "jobs_bad": {
            "nightly-thing": {"state": "failing", "consec": 5,
                              "last_error": "boom"}}})
        items = di.catalog(p, NOW)
        jf = [i for i in items if i["kind"] == "job-failure"]
        self.assertEqual(len(jf), 1)
        self.assertEqual(jf[0]["id"], "job:idc03:nightly-thing")

    def _pinned_card(self, cid, **action_extra):
        c = card(cid, action={"status": "queued",
                              "executor": "devin",
                              "type": "dispatch",
                              "target_host": "mn01"})
        c["action"].update(action_extra)
        return c

    def test_pin_stuck_hard_pin_not_eligible(self):
        c = self._pinned_card("pin-1")
        p = payloads(
            cards={"cards": [c]},
            queue={"queued": [{"id": "pin-1",
                               "eligible": ["tony-dell", "idc02"],
                               "blocked": {}}],
                   "human_waiting": [], "claimed": [],
                   "counts": {}, "hosts": {}})
        items = di.catalog(p, NOW)
        ps = [i for i in items if i["kind"] == "pin-stuck"]
        self.assertEqual(len(ps), 1)
        self.assertEqual(ps[0]["pin_host"], "mn01")

    def test_pin_stuck_pin_host_eligible_no_item(self):
        c = self._pinned_card("pin-2")
        p = payloads(
            cards={"cards": [c]},
            queue={"queued": [{"id": "pin-2", "eligible": ["mn01"],
                               "blocked": {}}],
                   "human_waiting": [], "claimed": [],
                   "counts": {}, "hosts": {}})
        items = di.catalog(p, NOW)
        self.assertFalse([i for i in items if i["kind"] == "pin-stuck"])

    def test_pin_stuck_soft_pin_and_envelope_exempt(self):
        soft = self._pinned_card("pin-3", pin_soft=True)
        env = self._pinned_card("pin-4",
                                lane_envelope={"profile": "ops-readonly"})
        p = payloads(
            cards={"cards": [soft, env]},
            queue={"queued": [{"id": "pin-3", "eligible": ["tony-dell"],
                               "blocked": {}},
                              {"id": "pin-4", "eligible": ["tony-dell"],
                               "blocked": {}}],
                   "human_waiting": [], "claimed": [],
                   "counts": {}, "hosts": {}})
        items = di.catalog(p, NOW)
        self.assertFalse([i for i in items if i["kind"] == "pin-stuck"])

    def test_pin_stuck_decides_triage(self):
        c = self._pinned_card("pin-5")
        p = payloads(cards={"cards": [c]})
        by_id = {"pin-5": c}
        plan = di.decide(
            [{"kind": "pin-stuck", "id": "pin-5", "pin_host": "mn01"}],
            p, by_id)["plan"]
        self.assertEqual(plan[0]["verdict"], "would-triage")
        self.assertIn("mn01", plan[0]["reason"])


class Decide(unittest.TestCase):
    def _plan(self, items, p):
        cards = ((p.get("cards") or {}).get("cards")) or []
        by_id = {c.get("id"): c for c in cards}
        return di.decide(items, p, by_id)["plan"]

    def test_high_priority_queues_low_holds(self):
        hi = card("hi", priority="high", age_days=0)
        hi["updated"] = NOW.isoformat()
        lo = card("lo", priority="low")
        lo["updated"] = NOW.isoformat()
        lo["spec"] = None
        lo["brief"] = None
        p = payloads(cards={"cards": [hi, lo]})
        items = di.catalog(p, NOW)
        plan = {x["id"]: x for x in self._plan(items, p)
                if x["kind"] == "dispatch-candidate"}
        # hi: 30 urgency -> would-queue; lo lacks spec so not a candidate
        self.assertEqual(plan["hi"]["verdict"], "would-queue")
        self.assertNotIn("lo", plan)

    def test_devin_lane_deny_holds(self):
        c = card("x", priority="high")
        p = payloads(cards={"cards": [c]},
                     devin_lane={"ok": True, "would_deny": "rate-limited",
                                 "inflight": 3, "cap": 8,
                                 "effective_cap": 8})
        items = di.catalog(p, NOW)
        plan = {x["id"]: x for x in self._plan(items, p)}
        self.assertEqual(plan["x"]["verdict"], "would-hold")
        self.assertIn("rate-limited", plan["x"]["reason"])

    def test_devin_lane_saturation_holds(self):
        c = card("x", priority="high")
        p = payloads(cards={"cards": [c]},
                     devin_lane={"ok": True, "would_deny": None,
                                 "inflight": 8, "cap": 8,
                                 "effective_cap": 8})
        items = di.catalog(p, NOW)
        plan = {x["id"]: x for x in self._plan(items, p)}
        self.assertEqual(plan["x"]["verdict"], "would-hold")
        self.assertIn("saturated", plan["x"]["reason"])

    def test_manual_executor_skipped(self):
        c = card("m", action={"status": "idle", "executor": "manual",
                              "type": "manual"})
        p = payloads(cards={"cards": [c]})
        items = di.catalog(p, NOW)
        plan = {x["id"]: x for x in self._plan(items, p)}
        self.assertEqual(plan["m"]["verdict"], "skip")

    def test_failed_card_proposes_retry(self):
        c = card("f", action={"status": "failed", "executor": "devin"})
        p = payloads(cards={"cards": [c]})
        items = di.catalog(p, NOW)
        plan = {x["id"]: x for x in self._plan(items, p)}
        self.assertEqual(plan["f"]["verdict"], "would-retry")

    def test_opencode_executor_maps_to_free_line(self):
        c = card("oc", action={"status": "idle", "executor": "opencode",
                               "type": "report"}, priority="high")
        c["updated"] = NOW.isoformat()
        p = payloads(cards={"cards": [c]})
        items = di.catalog(p, NOW)
        plan = {x["id"]: x for x in self._plan(items, p)}
        self.assertEqual(plan["oc"]["line"], "agent-work/free-opencode")

    def test_active_brake_family_holds_executor(self):
        c = card("cl", action={"status": "idle", "executor": "claude",
                               "type": "repo"}, priority="high")
        c["updated"] = NOW.isoformat()
        future = time.time() + 3600
        p = payloads(cards={"cards": [c]},
                     brake={"ok": True, "now": time.time(),
                            "families": {"claude": {"until": future,
                                                    "sig": "BillingHold",
                                                    "source": "quota",
                                                    "by": "tony-omen"}}})
        items = di.catalog(p, NOW)
        plan = {x["id"]: x for x in self._plan(items, p)}
        self.assertEqual(plan["cl"]["verdict"], "would-hold")
        self.assertIn("BillingHold", plan["cl"]["reason"])

    def test_expired_brake_family_ignored(self):
        c = card("oc2", action={"status": "idle", "executor": "opencode",
                                "type": "report"}, priority="high")
        c["updated"] = NOW.isoformat()
        p = payloads(cards={"cards": [c]},
                     brake={"ok": True, "now": time.time(),
                            "families": {"opencode": {"until": time.time() - 10,
                                                      "sig": "429"}}})
        items = di.catalog(p, NOW)
        plan = {x["id"]: x for x in self._plan(items, p)}
        self.assertEqual(plan["oc2"]["verdict"], "would-queue")

    def test_timer_alert_becomes_triage_not_dispatch(self):
        c = card("timer-alert-x-thing", priority="high")
        c["updated"] = NOW.isoformat()
        p = payloads(cards={"cards": [c]})
        items = di.catalog(p, NOW)
        kinds = {i["kind"] for i in items}
        self.assertIn("alert-triage", kinds)
        self.assertNotIn("dispatch-candidate", kinds)
        plan = {x["id"]: x for x in self._plan(items, p)}
        self.assertEqual(plan["timer-alert-x-thing"]["verdict"],
                         "would-triage")

    def test_metered_floor_is_higher_than_free(self):
        # Same card shape, executor is the only difference: devin is
        # metered (floor 30) so a medium/2d card (urgency 24) observes;
        # opencode is free (floor 20) so it queues.
        dev = card("dv", priority="medium",
                   action={"status": "idle", "executor": "devin",
                           "type": "repo"})
        oc = card("oc", priority="medium",
                  action={"status": "idle", "executor": "opencode",
                          "type": "report"})
        p = payloads(cards={"cards": [dev, oc]})
        items = di.catalog(p, NOW)
        plan = {x["id"]: x for x in self._plan(items, p)}
        self.assertEqual(plan["dv"]["verdict"], "observe")
        self.assertIn("floor 30", plan["dv"]["reason"])
        self.assertEqual(plan["oc"]["verdict"], "would-queue")

    def test_capacity_demotes_would_queue_overflow(self):
        # opencode pool = 4 hosts -> 4 slots; 5 high-urgency candidates
        # means the lowest-urgency one demotes to would-hold.
        cards = [card(f"oc{i}", priority="high",
                      action={"status": "idle", "executor": "opencode",
                              "type": "report"})
                 for i in range(5)]
        # stagger urgency via age so ordering is deterministic
        for i, c in enumerate(cards):
            c["updated"] = (NOW - timedelta(days=1 + i)).isoformat()
        p = payloads(cards={"cards": cards})
        items = di.catalog(p, NOW)
        plan = {x["id"]: x for x in self._plan(items, p)}
        verdicts = [plan[f"oc{i}"]["verdict"] for i in range(5)]
        self.assertEqual(verdicts.count("would-queue"), 4)
        self.assertEqual(verdicts.count("would-hold"), 1)
        held = [i for i in range(5) if plan[f"oc{i}"]["verdict"]
                == "would-hold"][0]
        self.assertEqual(held, 0)   # youngest = lowest urgency demoted
        self.assertIn("capacity full", plan[f"oc{held}"]["reason"])

    def test_opencode_pool_gated_by_unhealthy_vitals(self):
        c = card("oc", priority="high",
                 action={"status": "idle", "executor": "opencode",
                         "type": "report"})
        hosts = {h: {"load": 99.0, "mem_avail": 1}
                 for h in di.OPENCODE_POOL_HOSTS}
        p = payloads(cards={"cards": [c]},
                     fleet_vitals={"ok": True, "hosts": hosts})
        items = di.catalog(p, NOW)
        plan = {x["id"]: x for x in self._plan(items, p)}
        self.assertEqual(plan["oc"]["verdict"], "would-hold")
        self.assertIn("capacity full", plan["oc"]["reason"])

    def test_ansible_stamp_routes_to_playbook_verdict(self):
        c = card("pb", priority="high",
                 ansible="ansible/playbooks/deploy-runner-tools.yml")
        p = payloads(cards={"cards": [c]})
        items = di.catalog(p, NOW)
        plan = {x["id"]: x for x in self._plan(items, p)}
        self.assertEqual(plan["pb"]["verdict"], "would-run-playbook")
        self.assertIn("deploy-runner-tools", plan["pb"]["reason"])

    def test_ansible_na_stamp_does_not_route(self):
        c = card("na", priority="high",
                 ansible="na: monitoring script + systemd job")
        p = payloads(cards={"cards": [c]})
        items = di.catalog(p, NOW)
        plan = {x["id"]: x for x in self._plan(items, p)}
        self.assertNotEqual(plan["na"]["verdict"], "would-run-playbook")

    def test_drift_card_routes_to_remediation_line(self):
        c = card("runner-auto-idc02", column="review",
                 action={"status": "idle"})
        p = payloads(cards={"cards": [c]})
        items = di.catalog(p, NOW)
        kinds = {i["kind"] for i in items}
        self.assertIn("drift-finding", kinds)
        self.assertNotIn("dispatch-candidate", kinds)
        plan = {x["id"]: x for x in self._plan(items, p)}
        self.assertEqual(plan["runner-auto-idc02"]["verdict"],
                         "would-assess-drift")
        self.assertEqual(plan["runner-auto-idc02"]["line"],
                         "infra-actuation/drift-remediation")
        self.assertIn("deploy-runner-tools", plan["runner-auto-idc02"]["reason"])

    def test_done_drift_card_not_cataloged(self):
        c = card("runner-auto-idc02", column="done",
                 action={"status": "done"})
        p = payloads(cards={"cards": [c]})
        items = di.catalog(p, NOW)
        self.assertNotIn("drift-finding", {i["kind"] for i in items})

    def test_attempts_escalate_failed_urgency(self):
        c = card("f", action={"status": "failed", "executor": "devin",
                              "attempts": 3})
        p = payloads(cards={"cards": [c]})
        items = di.catalog(p, NOW)
        plan = {x["id"]: x for x in self._plan(items, p)}
        # medium 20 + age(2d)=4 + FAILED 15 + attempts 3*5=15 -> 54
        self.assertGreaterEqual(plan["f"]["urgency"], 50)

    # OPS-3954: trading-research work-kind sub-line attribution (shadow).

    def test_trading_tags_attribute_sub_line(self):
        c = card("set-foo-god", tags=["trading", "strategy-eval"])
        p = payloads(cards={"cards": [c]})
        items = di.catalog(p, NOW)
        plan = {x["id"]: x for x in self._plan(items, p)}
        self.assertEqual(plan["set-foo-god"]["sub_line"],
                         "trading-research")
        # executor lane unchanged — capacity accounting untouched
        self.assertEqual(plan["set-foo-god"]["line"], "agent-work/devin")

    def test_trading_id_prefix_attributes_without_tags(self):
        c = card("trl-sector-mom12-s4-d19648")
        p = payloads(cards={"cards": [c]})
        items = di.catalog(p, NOW)
        plan = {x["id"]: x for x in self._plan(items, p)}
        self.assertEqual(plan["trl-sector-mom12-s4-d19648"]["sub_line"],
                         "trading-research")

    def test_trl_scope_prefixes_attribute_sub_line(self):
        # OPS-3954 eval finding: vi-*/edge-exhaust-*/signal-geom-*
        # cards are inside trl_sweep SCOPE_RE — they must attribute.
        for cid in ("vi-bank-scorecard", "edge-exhaust-mom6-pit-verify",
                    "signal-geom-foo"):
            c = card(cid)
            p = payloads(cards={"cards": [c]})
            items = di.catalog(p, NOW)
            plan = {x["id"]: x for x in self._plan(items, p)}
            self.assertEqual(plan[cid]["sub_line"], "trading-research",
                             cid)

    def test_non_trading_card_has_no_sub_line(self):
        c = card("ada-voice-thing", tags=["voice"])
        p = payloads(cards={"cards": [c]})
        items = di.catalog(p, NOW)
        plan = {x["id"]: x for x in self._plan(items, p)}
        self.assertIsNone(plan["ada-voice-thing"]["sub_line"])
        self.assertIsNone(plan["ada-voice-thing"]["gate_evidence"])

    def test_gate_evidence_marker(self):
        with_gate = card("trading-x", tags=["trading"],
                         spec="run graveyard search then scorecard")
        without = card("trading-y", tags=["trading"],
                       spec="do the thing")
        p = payloads(cards={"cards": [with_gate, without]})
        items = di.catalog(p, NOW)
        plan = {x["id"]: x for x in self._plan(items, p)}
        self.assertTrue(plan["trading-x"]["gate_evidence"])
        self.assertFalse(plan["trading-y"]["gate_evidence"])

    def test_sub_line_never_changes_verdict(self):
        c = card("set-z", tags=["trading"], priority="low")
        c["updated"] = NOW.isoformat()
        p = payloads(cards={"cards": [c]})
        items = di.catalog(p, NOW)
        plan = {x["id"]: x for x in self._plan(items, p)}
        self.assertEqual(plan["set-z"]["sub_line"], "trading-research")
        self.assertEqual(plan["set-z"]["verdict"], "observe")

    def test_trading_queue_without_gate_evidence_flags(self):
        c = card("set-new-god", tags=["trading"], priority="high")
        c["updated"] = NOW.isoformat()
        c["spec"] = "evaluate this idea"   # no TRL gate markers
        p = payloads(cards={"cards": [c]})
        items = di.catalog(p, NOW)
        plan = {x["id"]: x for x in self._plan(items, p)}
        self.assertEqual(plan["set-new-god"]["verdict"], "would-flag")
        self.assertIn("trl-gate", plan["set-new-god"]["reason"])

    def test_trading_queue_with_gate_evidence_still_queues(self):
        c = card("set-gated-god", tags=["trading"], priority="high")
        c["updated"] = NOW.isoformat()
        c["spec"] = "graveyard search first, then scorecard vs holdout"
        p = payloads(cards={"cards": [c]})
        items = di.catalog(p, NOW)
        plan = {x["id"]: x for x in self._plan(items, p)}
        self.assertEqual(plan["set-gated-god"]["verdict"], "would-queue")

    def test_non_trading_queue_never_flags(self):
        c = card("ada-thing", priority="high")
        c["updated"] = NOW.isoformat()
        p = payloads(cards={"cards": [c]})
        items = di.catalog(p, NOW)
        plan = {x["id"]: x for x in self._plan(items, p)}
        self.assertEqual(plan["ada-thing"]["verdict"], "would-queue")


class RunOnce(unittest.TestCase):
    def _routes(self):
        return {"/queue": {"ok": True, "queued": [], "human_waiting": [],
                           "claimed": [], "counts": {}, "hosts": {}},
                "/cards": {"cards": [card("a", priority="high")]},
                "/devin-lane": {"ok": True, "would_deny": None,
                                "inflight": 0, "cap": 8,
                                "effective_cap": 8},
                "/brake": {"ok": True, "families": {}},
                "/board/needs-you": {"items": []},
                "/fleet-vitals": {"ok": True}}

    def test_ledger_written_and_get_only(self):
        fetch = FakeFetch(self._routes())
        with tempfile.TemporaryDirectory() as td:
            state = Path(td) / "state"
            rec = di.run_once("http://test", Path(td), fetch=fetch,
                              state_dir=state)
            self.assertTrue((state / "iterations.jsonl").exists())
            latest = json.loads((state / "latest.json").read_text())
            self.assertEqual(latest["mode"], "shadow")
            self.assertEqual(rec["decision"]["summary"]["items"] > 0, True)
        # structural invariant: fetch_json only issues GETs and the
        # module exposes no POST helper — the only mutation endpoints
        # are the POST-only board-api doors, none of which are read.
        for _api, path in fetch.calls:
            self.assertTrue(path.startswith("/"))
            for door in ("/action", "/comment", "/respond", "/card-set",
                         "/request", "/inbox", "/ready"):
                self.assertFalse(path.startswith(door),
                                 f"shadow tick touched mutation door {door}")

    def test_carried_streak_across_iterations(self):
        # Same board twice -> second tick's plan marks the card carried=1.
        fetch = FakeFetch(self._routes())
        with tempfile.TemporaryDirectory() as td:
            state = Path(td) / "state"
            di.run_once("http://test", Path(td), fetch=fetch,
                        state_dir=state)
            rec2 = di.run_once("http://test", Path(td), fetch=fetch,
                               state_dir=state)
        plan = {p["id"]: p for p in rec2["decision"]["plan"]}
        self.assertEqual(plan["a"]["carried"], 1)
        # host-local job_health may add its own carried items
        self.assertGreaterEqual(rec2["decision"]["summary"]["carried"], 1)

    def test_activate_refused(self):
        rc = di.main(["--activate"])
        self.assertEqual(rc, 2)


class PipelineAssessment(unittest.TestCase):
    """Board-pipeline stall detection (OPS-3866): queued>0 with zero
    claims streaks toward would-card."""

    def _routes(self, queued_cards, claimed=None):
        queued = [{"id": c["id"]} for c in queued_cards]
        claimed = claimed or []
        return {"/queue": {"ok": True, "queued": queued,
                           "human_waiting": [], "claimed": claimed,
                           "counts": {"queued": len(queued),
                                      "claimed": len(claimed),
                                      "human_waiting": 0},
                           "hosts": {}},
                "/cards": {"cards": queued_cards},
                "/devin-lane": {"ok": True, "would_deny": "daily_cap",
                                "inflight": 0, "cap": 4,
                                "effective_cap": 1},
                "/brake": {"ok": True, "families": {}},
                "/board/needs-you": {"items": []},
                "/fleet-vitals": {"ok": True}}

    def test_flowing_pipeline_observes(self):
        c = card("a")
        fetch = FakeFetch(self._routes([c], claimed=[{"id": "a"}]))
        with tempfile.TemporaryDirectory() as td:
            rec = di.run_once("http://test", Path(td), fetch=fetch,
                              state_dir=Path(td) / "state",
                              dry_run=False)
        pipe = rec["decision"]["summary"]["pipeline"]
        self.assertEqual(pipe["stall_streak"], 0)
        item = [p for p in rec["decision"]["plan"]
                if p["kind"] == "pipeline"][0]
        self.assertEqual(item["verdict"], "observe")

    def test_stall_flags_then_cards_after_streak(self):
        c = card("a")
        fetch = FakeFetch(self._routes([c]))
        with tempfile.TemporaryDirectory() as td:
            state = Path(td) / "state"
            verdicts = []
            for _ in range(di.PIPELINE_STALL_TICKS + 1):
                rec = di.run_once("http://test", Path(td), fetch=fetch,
                                  state_dir=state, dry_run=False)
                pipe = rec["decision"]["summary"]["pipeline"]
                verdicts.append(pipe["verdict"])
                self.assertEqual(pipe["stall_streak"],
                                 len(verdicts))
        self.assertEqual(verdicts[:di.PIPELINE_STALL_TICKS - 1],
                         ["would-flag"] * (di.PIPELINE_STALL_TICKS - 1))
        self.assertEqual(verdicts[-1], "would-card")
        # blockers name the devin daily_cap gate
        self.assertIn("daily_cap", rec["decision"]["summary"]
                      ["pipeline"]["reason"])

    def test_empty_queue_is_not_a_stall(self):
        fetch = FakeFetch(self._routes([]))
        with tempfile.TemporaryDirectory() as td:
            rec = di.run_once("http://test", Path(td), fetch=fetch,
                              state_dir=Path(td) / "state",
                              dry_run=False)
        pipe = rec["decision"]["summary"]["pipeline"]
        self.assertEqual(pipe["stall_streak"], 0)
        self.assertEqual(pipe["verdict"], "observe")


class Reroute(unittest.TestCase):
    """would-reroute (OPS-3866 phase 4): queued cards the classifier
    would place on an open line get a reroute proposal."""

    def _routes(self, queued_cards):
        queued = [{"id": c["id"]} for c in queued_cards]
        return {"/queue": {"ok": True, "queued": queued,
                           "human_waiting": [], "claimed": [],
                           "counts": {"queued": len(queued),
                                      "claimed": 0, "human_waiting": 0},
                           "hosts": {}},
                "/cards": {"cards": queued_cards},
                "/devin-lane": {"ok": True, "would_deny": "daily_cap",
                                "inflight": 0, "cap": 4,
                                "effective_cap": 1},
                "/brake": {"ok": True, "families": {}},
                "/board/needs-you": {"items": []},
                "/fleet-vitals": {"ok": True, "hosts": {}}}

    def _run(self, cards, lane="free_lane", envelope_plan=True,
             fallback=None):
        fetch = FakeFetch(self._routes(cards))
        plan = {"envelope": {}, "action": {}} if envelope_plan else None
        fb = fallback if fallback is not None else \
            {"executor": "devin", "reason": "mutating-intent"}
        patcher = unittest.mock.patch.object(
            di._dispatch_repos, "classify_lane", return_value=lane)
        epatch = unittest.mock.patch.object(
            di._dispatch_repos, "lane_envelope_plan",
            return_value=plan)
        fpatch = unittest.mock.patch.object(
            di._dispatch_repos, "lane_envelope_fallback",
            return_value=fb)
        with tempfile.TemporaryDirectory() as td, patcher, epatch, fpatch:
            return di.run_once("http://test", Path(td), fetch=fetch,
                               state_dir=Path(td) / "state",
                               dry_run=False)

    def test_queued_card_reroutes_to_open_free_lane(self):
        c = card("q1", action={"status": "queued", "executor": "devin",
                               "type": "repo"})
        rec = self._run([c])
        p = [x for x in rec["decision"]["plan"] if x["id"] == "q1"][0]
        self.assertEqual(p["verdict"], "would-reroute")
        self.assertEqual(p["reroute_to"], "opencode")
        self.assertIn("free-opencode", p["reason"])

    def test_reroute_follows_fallback_to_antigravity(self):
        # envelope unstageable but queue fallback would pick agy —
        # the proposal names the executor the queue would really use.
        c = card("q1", action={"status": "queued", "executor": "devin",
                               "type": "repo"})
        rec = self._run([c], envelope_plan=None,
                        fallback={"executor": "antigravity",
                                  "reason": "single-repo"})
        p = [x for x in rec["decision"]["plan"] if x["id"] == "q1"][0]
        self.assertEqual(p["verdict"], "would-reroute")
        self.assertEqual(p["reroute_to"], "antigravity")
        self.assertIn("antigravity", p["reason"])

    def test_no_reroute_when_classifier_agrees(self):
        c = card("q1", action={"status": "queued", "executor": "devin",
                               "type": "repo"})
        rec = self._run([c], lane="devin")
        p = [x for x in rec["decision"]["plan"] if x["id"] == "q1"][0]
        self.assertEqual(p["verdict"], "observe")

    def test_no_reroute_when_envelope_unstageable(self):
        # free_lane classify hit but queue-time envelope staging
        # refuses (mutating-intent/code-intent) — the devin fallback
        # re-pins, so a reroute proposal would be a false positive.
        c = card("q1", action={"status": "queued", "executor": "devin",
                               "type": "repo"})
        rec = self._run([c], envelope_plan=None)
        p = [x for x in rec["decision"]["plan"] if x["id"] == "q1"][0]
        self.assertEqual(p["verdict"], "observe")

    def test_no_reroute_when_fallback_returns_devin(self):
        # unstageable envelope + fallback lands back on devin — the
        # pinned line — so there is genuinely nothing to reroute to.
        c = card("q1", action={"status": "queued", "executor": "devin",
                               "type": "repo"})
        rec = self._run([c], envelope_plan=None,
                        fallback={"executor": "devin",
                                  "reason": "mutating-intent"})
        p = [x for x in rec["decision"]["plan"] if x["id"] == "q1"][0]
        self.assertEqual(p["verdict"], "observe")

    def test_no_reroute_when_target_line_full(self):
        # fill the opencode pool: all 4 hosts overloaded
        cards = [card(f"q{i}",
                      action={"status": "queued", "executor": "devin",
                              "type": "repo"}) for i in range(6)]
        fetch = FakeFetch(self._routes(cards))
        hosts = {h: {"load": 99.0, "mem_avail": 1}
                 for h in di.OPENCODE_POOL_HOSTS}
        fetch.routes["/fleet-vitals"] = {"ok": True, "hosts": hosts}
        with tempfile.TemporaryDirectory() as td, \
                unittest.mock.patch.object(di._dispatch_repos,
                                           "classify_lane",
                                           return_value="free_lane"), \
                unittest.mock.patch.object(
                    di._dispatch_repos, "lane_envelope_plan",
                    return_value={"envelope": {}, "action": {}}), \
                unittest.mock.patch.object(
                    di._dispatch_repos, "lane_envelope_fallback",
                    return_value=None):
            rec = di.run_once("http://test", Path(td), fetch=fetch,
                              state_dir=Path(td) / "state",
                              dry_run=False)
        rerouted = [p for p in rec["decision"]["plan"]
                    if p["verdict"] == "would-reroute"]
        # capacity 0 -> nothing reroutes
        self.assertEqual(rerouted, [])


class DryRunActuation(unittest.TestCase):
    """Stage-1 ansible actuation (OPS-3876): --check --diff dry-runs
    for would-assess-drift items. Read-only by contract."""

    def _routes(self, *cards_):
        return {"/queue": {"ok": True, "queued": [], "human_waiting": [],
                           "claimed": [], "counts": {}, "hosts": {}},
                "/cards": {"cards": list(cards_)},
                "/devin-lane": {"ok": True, "would_deny": None,
                                "inflight": 0, "cap": 8,
                                "effective_cap": 8},
                "/brake": {"ok": True, "families": {}},
                "/board/needs-you": {"items": []},
                "/fleet-vitals": {"ok": True}}

    def _repo(self, td):
        repo = Path(td) / "repo"
        pb = repo / "ansible" / "playbooks" / "deploy-runner-tools.yml"
        pb.parent.mkdir(parents=True)
        pb.write_text("- hosts: all\n  tasks: []\n")
        return repo

    @staticmethod
    def _runner(rc=0, changed=3):
        import subprocess
        return lambda: subprocess.CompletedProcess(
            args=[], returncode=rc,
            stdout=f"host1 : ok=10 changed={changed} unreachable=0 "
                   f"failed=0\nPLAY RECAP\n",
            stderr="")

    def test_dry_run_disabled_by_default(self):
        drift = card("runner-auto-idc02", column="review",
                     action={"status": "idle"})
        fetch = FakeFetch(self._routes(drift))
        with tempfile.TemporaryDirectory() as td:
            rec = di.run_once("http://test", self._repo(td), fetch=fetch,
                              state_dir=Path(td) / "state",
                              dry_run=False)
        self.assertNotIn("actuation", rec)
        plan = {p["id"]: p for p in rec["decision"]["plan"]}
        self.assertNotIn("would_apply", plan["runner-auto-idc02"])

    def test_dry_run_records_would_apply(self):
        drift = card("runner-auto-idc02", column="review",
                     action={"status": "idle"})
        fetch = FakeFetch(self._routes(drift))
        with tempfile.TemporaryDirectory() as td:
            rec = di.run_once("http://test", self._repo(td), fetch=fetch,
                              state_dir=Path(td) / "state",
                              dry_run=True, dry_runner=self._runner())
        act = rec["actuation"]
        self.assertEqual(act["mode"], "dry-run")
        self.assertEqual(len(act["results"]), 1)
        r = act["results"][0]
        self.assertEqual(r["id"], "runner-auto-idc02")
        self.assertEqual(r["playbook"],
                         "ansible/playbooks/deploy-runner-tools.yml")
        self.assertEqual(r["rc"], 0)
        self.assertEqual(r["changed"], 3)
        plan = {p["id"]: p for p in rec["decision"]["plan"]}
        self.assertEqual(plan["runner-auto-idc02"]["would_apply"]["changed"], 3)

    def test_unmapped_drift_card_skips(self):
        drift = card("config-drift-v2", column="review",
                     action={"status": "idle"})
        fetch = FakeFetch(self._routes(drift))
        with tempfile.TemporaryDirectory() as td:
            rec = di.run_once("http://test", self._repo(td), fetch=fetch,
                              state_dir=Path(td) / "state",
                              dry_run=True, dry_runner=self._runner())
        plan = {p["id"]: p for p in rec["decision"]["plan"]}
        self.assertEqual(plan["config-drift-v2"]["would_apply"]["skipped"],
                         "no check-mode playbook mapped")
        self.assertEqual(rec["actuation"]["results"], [])

    def test_missing_playbook_records_skipped(self):
        drift = card("ansible-log-shipper-x", column="review",
                     action={"status": "idle"})
        fetch = FakeFetch(self._routes(drift))
        with tempfile.TemporaryDirectory() as td:
            # repo has deploy-runner-tools but NOT log-shipper.yml
            rec = di.run_once("http://test", self._repo(td), fetch=fetch,
                              state_dir=Path(td) / "state",
                              dry_run=True, dry_runner=self._runner())
        plan = {p["id"]: p for p in rec["decision"]["plan"]}
        self.assertIn("playbook missing",
                      plan["ansible-log-shipper-x"]["would_apply"]["skipped"])

    def test_runner_auto_scopes_check_to_host(self):
        self.assertEqual(di._dryrun_limit("runner-auto-idc03"), "idc03")
        self.assertIsNone(di._dryrun_limit("runner-auto-unknownhost"))
        self.assertIsNone(di._dryrun_limit("config-drift-v2"))

    def test_stage2_apply_fires_only_on_changed_drift(self):
        drift = card("runner-auto-idc03", column="review",
                     action={"status": "idle"})
        fetch = FakeFetch(self._routes(drift))
        applies = []

        def apply_runner():
            import subprocess
            applies.append(True)
            return subprocess.CompletedProcess(
                args=[], returncode=0,
                stdout="idc03 : ok=7 changed=1 failed=0\n", stderr="")
        with tempfile.TemporaryDirectory() as td:
            with unittest.mock.patch.dict(
                    "os.environ",
                    {di.APPLY_RUNNER_TOOLS_ENV: "1"}):
                rec = di.run_once("http://test", self._repo(td), fetch=fetch,
                                  state_dir=Path(td) / "state",
                                  dry_run=True, apply=True,
                                  dry_runner=self._runner(changed=2),
                                  apply_runner=apply_runner)
        r = rec["actuation"]["results"][0]
        self.assertEqual(rec["actuation"]["mode"], "dry-run+apply")
        self.assertTrue(applies)
        self.assertEqual(r["applied"]["rc"], 0)
        self.assertEqual(r["applied"]["card_id"], "runner-auto-idc03")
        self.assertEqual(r["applied"]["limit"], "idc03")
        plan = {p["id"]: p for p in rec["decision"]["plan"]}
        self.assertIn("applied", plan["runner-auto-idc03"])

    def test_stage2_apply_skipped_when_check_clean(self):
        drift = card("runner-auto-idc03", column="review",
                     action={"status": "idle"})
        fetch = FakeFetch(self._routes(drift))
        with tempfile.TemporaryDirectory() as td:
            with unittest.mock.patch.dict(
                    "os.environ", {di.APPLY_RUNNER_TOOLS_ENV: "1"}):
                rec = di.run_once("http://test", self._repo(td), fetch=fetch,
                                  state_dir=Path(td) / "state",
                                  dry_run=True, apply=True,
                                  dry_runner=self._runner(changed=0),
                                  apply_runner=lambda: self.fail(
                                      "apply must not run on clean check"))
        r = rec["actuation"]["results"][0]
        self.assertNotIn("applied", r)

    def test_stage2_apply_never_fires_for_non_runner_auto(self):
        drift = card("ansible-log-shipper-x", column="review",
                     action={"status": "idle"})
        fetch = FakeFetch(self._routes(drift))
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo(td)
            (repo / "ansible/playbooks/log-shipper.yml").write_text("x")
            with unittest.mock.patch.dict(
                    "os.environ", {di.APPLY_RUNNER_TOOLS_ENV: "1"}):
                rec = di.run_once("http://test", repo, fetch=fetch,
                                  state_dir=Path(td) / "state",
                                  dry_run=True, apply=True,
                                  dry_runner=self._runner(changed=5),
                                  apply_runner=lambda: self.fail(
                                      "apply must not fire for "
                                      "non-runner-auto"))
        r = rec["actuation"]["results"][0]
        self.assertNotIn("applied", r)

    def test_stage2_apply_env_flag(self):
        drift = card("runner-auto-idc03", column="review",
                     action={"status": "idle"})
        fetch = FakeFetch(self._routes(drift))
        applies = []

        def apply_runner():
            import subprocess
            applies.append(True)
            return subprocess.CompletedProcess(
                args=[], returncode=0, stdout="ok=1 changed=1\n", stderr="")
        with tempfile.TemporaryDirectory() as td:
            with unittest.mock.patch.dict(
                    "os.environ",
                    {di.DRYRUN_ENV: "1", di.APPLY_RUNNER_TOOLS_ENV: "1"}):
                rec = di.run_once("http://test", self._repo(td),
                                  fetch=fetch,
                                  state_dir=Path(td) / "state",
                                  dry_runner=self._runner(changed=1),
                                  apply_runner=apply_runner)
        self.assertTrue(applies)
        self.assertEqual(rec["actuation"]["mode"], "dry-run+apply")

    def _repo_with_policy(self, td, policy_yaml):
        repo = self._repo(td)
        ssot = (repo / "docs" / "ssot" / "infrastructure"
                / "ssot.production-lines.yml")
        ssot.parent.mkdir(parents=True, exist_ok=True)
        ssot.write_text(policy_yaml)
        return repo

    def test_ssot_policy_table_drives_mapping(self):
        # a card class only the SSOT table knows about still gets its
        # declared playbook checked — no code change needed.
        drift = card("config-drift-custom-foo", column="review",
                     action={"status": "idle"})
        fetch = FakeFetch(self._routes(drift))
        policy = """
lines:
  infra-actuation:
    ansible_actuation:
      my-fix-playbook:
        playbook: ansible/playbooks/deploy-runner-tools.yml
        mode: check
        card_classes: ['^config-drift-custom-']
"""
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo_with_policy(td, policy)
            rec = di.run_once("http://test", repo, fetch=fetch,
                              state_dir=Path(td) / "state",
                              dry_run=True, dry_runner=self._runner())
        plan = {p["id"]: p for p in rec["decision"]["plan"]}
        self.assertEqual(
            plan["config-drift-custom-foo"]["would_apply"]["playbook"],
            "ansible/playbooks/deploy-runner-tools.yml")

    _MULTI_POLICY = """
lines:
  infra-actuation:
    ansible_actuation:
      primary-fix:
        playbook: ansible/playbooks/deploy-runner-tools.yml
        mode: apply
        card_classes: ['^runner-auto-']
        host_scope: card-id
        max_changes: 50
        apply_env: DISPATCH_ITERATION_APPLY_RUNNER_TOOLS
      secondary-fix:
        playbook: ansible/playbooks/fleet-repo-sync.yml
        mode: apply
        card_classes: ['^runner-auto-']
        host_scope: card-id
        max_changes: 10
        apply_env: DISPATCH_ITERATION_APPLY_FLEET_REPO_SYNC
"""

    def _repo_multi(self, td):
        repo = self._repo_with_policy(td, self._MULTI_POLICY)
        (repo / "ansible/playbooks/fleet-repo-sync.yml").write_text("x")
        return repo

    def test_multi_policy_rows_check_every_mapped_playbook(self):
        # OPS-3866 sensor-mismatch: a drift finding spanning several
        # remediation surfaces gets a --check per mapped policy row —
        # first row stays would_apply, extras land in
        # would_apply_extra, and every result carries its policy key.
        drift = card("runner-auto-idc03", column="review",
                     action={"status": "idle"})
        fetch = FakeFetch(self._routes(drift))
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo_multi(td)
            rec = di.run_once("http://test", repo, fetch=fetch,
                              state_dir=Path(td) / "state",
                              dry_run=True, dry_runner=self._runner())
        act = rec["actuation"]
        pbs = [r["playbook"] for r in act["results"]]
        self.assertEqual(pbs, [
            "ansible/playbooks/deploy-runner-tools.yml",
            "ansible/playbooks/fleet-repo-sync.yml"])
        self.assertEqual([r["policy"] for r in act["results"]],
                         ["primary-fix", "secondary-fix"])
        plan = {p["id"]: p for p in rec["decision"]["plan"]}
        p = plan["runner-auto-idc03"]
        self.assertEqual(p["would_apply"]["playbook"], pbs[0])
        self.assertEqual(
            [r["playbook"] for r in p["would_apply_extra"]], [pbs[1]])

    def test_multi_row_apply_gated_per_row(self):
        # Each row's apply_env gates independently: armed primary +
        # disarmed secondary -> only the primary playbook applies even
        # though both checks report changed>0.
        drift = card("runner-auto-idc03", column="review",
                     action={"status": "idle"})
        fetch = FakeFetch(self._routes(drift))
        applies = []

        def apply_runner():
            import subprocess
            applies.append(True)
            return subprocess.CompletedProcess(
                args=[], returncode=0,
                stdout="idc03 : ok=7 changed=1 failed=0\n", stderr="")
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo_multi(td)
            with unittest.mock.patch.dict(
                    "os.environ",
                    {di.APPLY_RUNNER_TOOLS_ENV: "1"}):
                rec = di.run_once("http://test", repo, fetch=fetch,
                                  state_dir=Path(td) / "state",
                                  dry_run=True, apply=True,
                                  dry_runner=self._runner(changed=2),
                                  apply_runner=apply_runner)
        # master env armed + primary apply_env armed -> exactly ONE
        # apply (the secondary row's DISPATCH_ITERATION_APPLY_
        # FLEET_REPO_SYNC stays unset).
        self.assertEqual(len(applies), 1)
        act = rec["actuation"]
        self.assertEqual(act["results"][0]["applied"]["rc"], 0)
        self.assertNotIn("applied", act["results"][1])
        plan = {p["id"]: p for p in rec["decision"]["plan"]}
        self.assertIn("applied", plan["runner-auto-idc03"])
        self.assertNotIn("applied_extra",
                         plan["runner-auto-idc03"])

    def test_multi_row_both_armed_apply_both(self):
        drift = card("runner-auto-idc03", column="review",
                     action={"status": "idle"})
        fetch = FakeFetch(self._routes(drift))
        applies = []

        def apply_runner():
            import subprocess
            applies.append(True)
            return subprocess.CompletedProcess(
                args=[], returncode=0,
                stdout="idc03 : ok=7 changed=1 failed=0\n", stderr="")
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo_multi(td)
            with unittest.mock.patch.dict(
                    "os.environ",
                    {di.APPLY_RUNNER_TOOLS_ENV: "1",
                     "DISPATCH_ITERATION_APPLY_FLEET_REPO_SYNC": "1"}):
                rec = di.run_once("http://test", repo, fetch=fetch,
                                  state_dir=Path(td) / "state",
                                  dry_run=True, apply=True,
                                  dry_runner=self._runner(changed=1),
                                  apply_runner=apply_runner)
        self.assertEqual(len(applies), 2)
        act = rec["actuation"]
        self.assertEqual(act["results"][0]["applied"]["rc"], 0)
        self.assertEqual(act["results"][1]["applied"]["rc"], 0)
        plan = {p["id"]: p for p in rec["decision"]["plan"]}
        p = plan["runner-auto-idc03"]
        self.assertEqual(len(p["applied_extra"]), 1)
        self.assertEqual(p["applied_extra"][0]["playbook"],
                         "ansible/playbooks/fleet-repo-sync.yml")

    def test_multi_row_clean_streak_needs_all_clean(self):
        # One dirty mapped playbook keeps the finding non-clean even
        # when the primary check is clean — partial coverage is not
        # evidence the drift class is invisible.
        drift = card("runner-auto-idc03", column="review",
                     action={"status": "idle"})
        fetch = FakeFetch(self._routes(drift))
        calls = []

        def runner():
            import subprocess
            calls.append(len(calls))
            # alternate: primary clean, secondary reports drift
            changed = 0 if len(calls) % 2 == 1 else 4
            return subprocess.CompletedProcess(
                args=[], returncode=0,
                stdout=f"h : ok=1 changed={changed} failed=0\n",
                stderr="")
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo_multi(td)
            rec = di.run_once("http://test", repo, fetch=fetch,
                              state_dir=Path(td) / "state",
                              dry_run=True, dry_runner=runner)
        plan = {p["id"]: p for p in rec["decision"]["plan"]}
        p = plan["runner-auto-idc03"]
        self.assertEqual(p["would_apply"]["changed"], 0)
        self.assertEqual(p["would_apply_extra"][0]["changed"], 4)
        self.assertNotIn("apply_blocked", p)

    def test_every_ticks_canary_runs_without_card(self):
        # converge playbooks double as drift canaries: iteration 0 of
        # the ledger fires the scheduled --check even with no finding.
        fetch = FakeFetch(self._routes())
        policy = """
lines:
  infra-actuation:
    ansible_actuation:
      jobs-canary:
        playbook: ansible/playbooks/deploy-runner-tools.yml
        mode: check
        every_ticks: 1
"""
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo_with_policy(td, policy)
            rec = di.run_once("http://test", repo, fetch=fetch,
                              state_dir=Path(td) / "state",
                              dry_run=True, dry_runner=self._runner())
        ids = [r["id"] for r in rec["actuation"]["results"]]
        self.assertIn("canary:jobs-canary", ids)

    def test_apply_escalation_blocks_after_fail_max(self):
        # OPS-3927: consecutive apply failures hit FAIL_MAX -> blocked
        # + surfaced as would-card, no further apply attempts.
        drift = card("runner-auto-idc03", column="review",
                     action={"status": "idle"})
        fetch = FakeFetch(self._routes(drift))
        calls = []

        def failing_apply():
            import subprocess
            calls.append(True)
            return subprocess.CompletedProcess(
                args=[], returncode=2, stdout="boom\n", stderr="")
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo(td)
            sd = Path(td) / "state"
            rec = None
            with unittest.mock.patch.dict(
                    "os.environ", {di.APPLY_RUNNER_TOOLS_ENV: "1"}):
                for _ in range(di.APPLY_FAIL_MAX + 1):
                    rec = di.run_once("http://test", repo, fetch=fetch,
                                      state_dir=sd, dry_run=True,
                                      apply=True,
                                      dry_runner=self._runner(changed=1),
                                      apply_runner=failing_apply)
        self.assertEqual(len(calls), di.APPLY_FAIL_MAX)
        plan = {p["id"]: p for p in rec["decision"]["plan"]}
        self.assertEqual(plan["runner-auto-idc03"]["verdict"],
                         "would-card")
        self.assertIn("apply_blocked",
                      plan["runner-auto-idc03"]["would_apply"])

    def test_apply_escalation_blocks_after_apply_max(self):
        # OPS-3927: applies that succeed (rc=0) but leave drift in
        # place (persistent changed>0) hit APPLY_MAX -> blocked +
        # surfaced as would-card, no further apply attempts.
        drift = card("runner-auto-idc03", column="review",
                     action={"status": "idle"})
        fetch = FakeFetch(self._routes(drift))
        calls = []

        def ok_apply():
            import subprocess
            calls.append(True)
            return subprocess.CompletedProcess(
                args=[], returncode=0,
                stdout="idc03 : ok=7 changed=1 failed=0\n", stderr="")
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo(td)
            sd = Path(td) / "state"
            rec = None
            with unittest.mock.patch.dict(
                    "os.environ", {di.APPLY_RUNNER_TOOLS_ENV: "1"}):
                for _ in range(di.APPLY_MAX + 1):
                    rec = di.run_once("http://test", repo, fetch=fetch,
                                      state_dir=sd, dry_run=True,
                                      apply=True,
                                      dry_runner=self._runner(changed=1),
                                      apply_runner=ok_apply)
        self.assertEqual(len(calls), di.APPLY_MAX)
        plan = {p["id"]: p for p in rec["decision"]["plan"]}
        self.assertEqual(plan["runner-auto-idc03"]["verdict"],
                         "would-card")
        self.assertIn("apply_blocked",
                      plan["runner-auto-idc03"]["would_apply"])

    def test_apply_escalation_fail_streak_resets_on_rc0(self):
        # OPS-3927: rc==0 resets the consecutive-failure streak —
        # FAIL_MAX-1 fails, one success, FAIL_MAX-1 fails must NOT
        # block (streak never reaches FAIL_MAX).
        drift = card("runner-auto-idc03", column="review",
                     action={"status": "idle"})
        fetch = FakeFetch(self._routes(drift))
        calls = []
        outcomes = ([2] * (di.APPLY_FAIL_MAX - 1)
                    + [0] + [2] * (di.APPLY_FAIL_MAX - 1))

        def scripted_apply():
            import subprocess
            calls.append(True)
            rc = outcomes[len(calls) - 1]
            return subprocess.CompletedProcess(
                args=[], returncode=rc, stdout="boom\n", stderr="")
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo(td)
            sd = Path(td) / "state"
            rec = None
            with unittest.mock.patch.dict(
                    "os.environ", {di.APPLY_RUNNER_TOOLS_ENV: "1"}):
                for _ in outcomes:
                    rec = di.run_once("http://test", repo, fetch=fetch,
                                      state_dir=sd, dry_run=True,
                                      apply=True,
                                      dry_runner=self._runner(changed=1),
                                      apply_runner=scripted_apply)
        self.assertEqual(len(calls), len(outcomes))
        plan = {p["id"]: p for p in rec["decision"]["plan"]}
        self.assertEqual(plan["runner-auto-idc03"]["verdict"],
                         "would-assess-drift")
        self.assertNotIn("apply_blocked",
                         plan["runner-auto-idc03"]["would_apply"])

    def test_canary_drift_emits_would_card(self):
        # OPS-3928: scheduled canary with changed>0 becomes a
        # canary-drift plan item.
        fetch = FakeFetch(self._routes())
        policy = """
lines:
  infra-actuation:
    ansible_actuation:
      jobs-canary:
        playbook: ansible/playbooks/deploy-runner-tools.yml
        mode: check
        every_ticks: 1
"""
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo_with_policy(td, policy)
            rec = di.run_once("http://test", repo, fetch=fetch,
                              state_dir=Path(td) / "state",
                              dry_run=True,
                              dry_runner=self._runner(changed=4))
        plan = {p["id"]: p for p in rec["decision"]["plan"]}
        p = plan.get("canary-drift-jobs-canary")
        self.assertIsNotNone(p)
        self.assertEqual(p["verdict"], "would-card")
        self.assertIn("changed=4", p["reason"])
        self.assertIn("deploy-runner-tools.yml", p["reason"])
        self.assertEqual(p.get("playbook_rel"),
                         "ansible/playbooks/deploy-runner-tools.yml")

    def test_audit_mode_emits_finding_on_failures(self):
        # OPS-3930: mode=audit rows run the producer playbook (no
        # --check) on cadence; failed/unreachable recap counts become
        # audit-finding-* would-card items.
        fetch = FakeFetch(self._routes())
        policy = """
lines:
  infra-actuation:
    ansible_actuation:
      audit-demo:
        playbook: ansible/playbooks/deploy-runner-tools.yml
        mode: audit
        every_ticks: 1
"""
        import subprocess

        def audit_runner():
            return subprocess.CompletedProcess(
                args=[], returncode=0,
                stdout="h1 : ok=5 changed=0 failed=2 unreachable=1\n",
                stderr="")
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo_with_policy(td, policy)
            rec = di.run_once("http://test", repo, fetch=fetch,
                              state_dir=Path(td) / "state",
                              dry_run=True, dry_runner=audit_runner)
        ids = [r["id"] for r in rec["actuation"]["results"]]
        self.assertIn("audit:audit-demo", ids)
        plan = {p["id"]: p for p in rec["decision"]["plan"]}
        p = plan.get("audit-finding-audit-demo")
        self.assertIsNotNone(p)
        self.assertEqual(p["verdict"], "would-card")
        self.assertIn("findings=3", p["reason"])
        self.assertEqual(p.get("playbook_rel"),
                         "ansible/playbooks/deploy-runner-tools.yml")

    def test_dry_run_rotates_assess_window(self):
        # OPS-3956: >DRYRUN_MAX findings must all get assessed across
        # consecutive ticks — fixed plan order used to starve the tail.
        # DRYRUN_MAX patched to 3 to mirror the production unit env
        # (DISPATCH_ITERATION_DRYRUN_MAX=3); 5 findings > cap.
        drifts = [card(f"runner-auto-h{i}", column="review",
                       action={"status": "idle"}) for i in range(5)]
        fetch = FakeFetch(self._routes(*drifts))
        seen = set()
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo(td)
            sd = Path(td) / "state"
            with unittest.mock.patch.object(di, "DRYRUN_MAX", 3):
                for _ in range(3):
                    rec = di.run_once("http://test", repo, fetch=fetch,
                                      state_dir=sd, dry_run=True,
                                      dry_runner=self._runner())
                    for p in rec["decision"]["plan"]:
                        wa = p.get("would_apply") or {}
                        if wa.get("playbook"):
                            seen.add(p["id"])
        self.assertEqual(seen, {f"runner-auto-h{i}" for i in range(5)})

    def test_assess_clean_streak_escalates_to_would_card(self):
        # OPS-3957: check stays clean while the finding remains open —
        # the drift class is outside the playbook's coverage; escalate
        # after ASSESS_CLEAN_MAX instead of refiring forever.
        drift = card("runner-auto-idc03", column="review",
                     action={"status": "idle"})
        fetch = FakeFetch(self._routes(drift))
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo(td)
            sd = Path(td) / "state"
            rec = None
            for _ in range(di.ASSESS_CLEAN_MAX + 1):
                rec = di.run_once("http://test", repo, fetch=fetch,
                                  state_dir=sd, dry_run=True,
                                  dry_runner=self._runner(changed=0))
        plan = {p["id"]: p for p in rec["decision"]["plan"]}
        p = plan["runner-auto-idc03"]
        self.assertEqual(p["verdict"], "would-card")
        self.assertIn("outside every mapped playbook",
                      p["reason"])

    def test_env_flag_enables_dry_run(self):
        drift = card("runner-auto-idc02", column="review",
                     action={"status": "idle"})
        fetch = FakeFetch(self._routes(drift))
        with tempfile.TemporaryDirectory() as td:
            with unittest.mock.patch.dict(
                    "os.environ", {di.DRYRUN_ENV: "1"}):
                rec = di.run_once("http://test", self._repo(td),
                                  fetch=fetch,
                                  state_dir=Path(td) / "state",
                                  dry_runner=self._runner())
        self.assertEqual(rec["actuation"]["mode"], "dry-run")

    def test_once_flag_required(self):
        with self.assertRaises(SystemExit):
            di.main([])


class Chaos(unittest.TestCase):
    """Failure-mode tests: the loop must degrade honestly, never
    crash a tick or write a corrupt ledger."""

    def _routes(self, **over):
        base = {"/queue": {"ok": True, "queued": [], "human_waiting": [],
                           "claimed": [], "counts": {}, "hosts": {}},
                "/cards": {"cards": []},
                "/devin-lane": {"ok": True, "would_deny": None,
                                "inflight": 0, "cap": 8,
                                "effective_cap": 8},
                "/brake": {"ok": True, "families": {}},
                "/board/needs-you": {"items": []},
                "/fleet-vitals": {"ok": True, "hosts": {}}}
        base.update(over)
        return base

    def test_single_source_failure_degrades(self):
        routes = self._routes(**{"/queue": TimeoutError("board-api wedged")})
        fetch = FakeFetch(routes)
        with tempfile.TemporaryDirectory() as td:
            rec = di.run_once("http://test", Path(td), fetch=fetch,
                              state_dir=Path(td) / "state",
                              dry_run=False)
            # tick still produced a plan + ledger record
            self.assertTrue((Path(td) / "state"
                             / "iterations.jsonl").exists())
        self.assertFalse(rec["sources"]["queue"]["ok"])
        self.assertIn("decision", rec)

    def test_all_sources_down_still_records(self):
        boom = TimeoutError("connection refused")
        routes = {p: boom for p in
                  ("/queue", "/cards", "/devin-lane", "/brake",
                   "/board/needs-you", "/fleet-vitals")}
        fetch = FakeFetch(routes)
        with tempfile.TemporaryDirectory() as td:
            rec = di.run_once("http://test", Path(td), fetch=fetch,
                              state_dir=Path(td) / "state",
                              dry_run=False)
        api_sources = {"queue", "cards", "devin_lane", "brake",
                       "needs_you", "fleet_vitals"}
        self.assertTrue(all(not rec["sources"][k].get("ok")
                            for k in api_sources))
        # empty API catalog -> plan carries pipeline (+ any local
        # job-health findings, which are source-independent)
        kinds = {p["kind"] for p in rec["decision"]["plan"]}
        self.assertIn("pipeline", kinds)
        self.assertLessEqual(kinds, {"pipeline", "job-failure"})

    def test_malformed_payloads_survive(self):
        routes = self._routes(
            **{"/cards": {"cards": "not-a-list"},
               "/queue": {"queued": "garbage", "claimed": 42,
                          "counts": "x"},
               "/board/needs-you": {"items": "nope"},
               "/fleet-vitals": {"hosts": ["bad"]}})
        fetch = FakeFetch(routes)
        with tempfile.TemporaryDirectory() as td:
            rec = di.run_once("http://test", Path(td), fetch=fetch,
                              state_dir=Path(td) / "state",
                              dry_run=False)
        self.assertIn("decision", rec)

    def test_ledger_corruption_skipped(self):
        with tempfile.TemporaryDirectory() as td:
            sd = Path(td) / "state"
            sd.mkdir(parents=True)
            (sd / "iterations.jsonl").write_text(
                '{"at":"2027-01-01T00:00:00+07:00","decision":{"plan":[]}}\n'
                "NOT JSON\n"
                '{"at":"bad-date","decision":{"plan":[{"id":"x","verdict":"observe"}]}}\n')
            recs = di._read_iterations(sd)
            self.assertEqual(len(recs), 2)  # bad JSON line skipped
            verdicts = di._prior_verdicts(sd)
            self.assertEqual(verdicts.get("x", {}).get("verdict"),
                             "observe")


class Feedback(unittest.TestCase):
    """OPS-3931: proposal outcomes resolved against live card state."""

    def _seed(self, state: Path, plans):
        state.mkdir(parents=True, exist_ok=True)
        with (state / "iterations.jsonl").open("a") as f:
            for i, plan in enumerate(plans):
                f.write(json.dumps({
                    "iteration": i + 1,
                    "at": (NOW - timedelta(hours=10 - i)).isoformat(),
                    "decision": {"plan": plan}}) + "\n")

    def _routes(self, cards, queued=None, claimed=None):
        return {"/queue": {"ok": True, "queued": queued or [],
                           "human_waiting": [], "claimed": claimed or [],
                           "counts": {}, "hosts": {}},
                "/cards": {"cards": cards},
                "/devin-lane": {"ok": True, "would_deny": None,
                                "inflight": 0, "cap": 8,
                                "effective_cap": 8},
                "/brake": {"ok": True, "families": {}},
                "/board/needs-you": {"items": []},
                "/fleet-vitals": {"ok": True}}

    def test_would_queue_adopted_when_card_queued(self):
        adopted = card("a", action={"status": "queued",
                                    "executor": "devin"})
        pending = card("b")
        with tempfile.TemporaryDirectory() as td:
            state = Path(td) / "state"
            self._seed(state, [[
                {"id": "a", "kind": "dispatch-candidate",
                 "verdict": "would-queue", "executor": "devin",
                 "urgency": 50},
                {"id": "b", "kind": "dispatch-candidate",
                 "verdict": "would-queue", "executor": "devin",
                 "urgency": 40}]])
            rec = di.run_once("http://test", Path(td),
                              fetch=FakeFetch(self._routes(
                                  [adopted, pending],
                                  queued=[{"id": "a"}])),
                              state_dir=state)
        fb = rec["decision"]["feedback"]
        self.assertEqual(fb["proposals"], 2)
        by_id = {i["id"]: i for i in fb["items"]}
        self.assertEqual(by_id["a"]["outcome"], "adopted")
        self.assertEqual(by_id["b"]["outcome"], "pending")
        self.assertEqual(fb["outcomes"].get("adopted"), 1)

    def test_would_reroute_adopted_on_executor_change(self):
        moved = card("a", action={"status": "queued",
                                  "executor": "opencode"})
        with tempfile.TemporaryDirectory() as td:
            state = Path(td) / "state"
            self._seed(state, [[
                {"id": "a", "kind": "queued", "verdict": "would-reroute",
                 "executor": "devin", "reroute_to": "opencode",
                 "urgency": 50}]])
            rec = di.run_once("http://test", Path(td),
                              fetch=FakeFetch(self._routes(
                                  [moved], queued=[{"id": "a"}])),
                              state_dir=state)
        item = rec["decision"]["feedback"]["items"][0]
        self.assertEqual(item["outcome"], "adopted")
        self.assertEqual(item["executor_now"], "opencode")

    def test_internal_ids_never_become_proposals(self):
        with tempfile.TemporaryDirectory() as td:
            state = Path(td) / "state"
            self._seed(state, [[
                {"id": "__pipeline__", "kind": "pipeline",
                 "verdict": "would-card", "urgency": 0},
                {"id": "canary:x", "kind": "canary-drift",
                 "verdict": "would-card", "urgency": 50},
                {"id": "audit-finding-y", "kind": "audit-finding",
                 "verdict": "would-card", "urgency": 50}]])
            rec = di.run_once("http://test", Path(td),
                              fetch=FakeFetch(self._routes([])),
                              state_dir=state)
        self.assertEqual(rec["decision"]["feedback"]["proposals"], 0)

    def test_feedback_skipped_when_cards_degraded(self):
        routes = self._routes([])
        routes["/cards"] = RuntimeError("board-api down")
        with tempfile.TemporaryDirectory() as td:
            state = Path(td) / "state"
            self._seed(state, [[
                {"id": "a", "kind": "dispatch-candidate",
                 "verdict": "would-queue", "executor": "devin",
                 "urgency": 50}]])
            rec = di.run_once("http://test", Path(td),
                              fetch=FakeFetch(routes), state_dir=state)
        self.assertEqual(rec["decision"]["feedback"]["skipped"],
                         "cards source degraded")

    def test_non_card_ids_not_tracked(self):
        with tempfile.TemporaryDirectory() as td:
            state = Path(td) / "state"
            self._seed(state, [[
                {"id": "job:tony_dell:checkout-writer-audit",
                 "kind": "job-failure", "verdict": "would-card",
                 "urgency": 50}]])
            rec = di.run_once("http://test", Path(td),
                              fetch=FakeFetch(self._routes([])),
                              state_dir=state)
        self.assertEqual(rec["decision"]["feedback"]["proposals"], 0)

    def test_trigger_and_note_stamped(self):
        with tempfile.TemporaryDirectory() as td:
            rec = di.run_once("http://test", Path(td),
                              fetch=FakeFetch(self._routes([])),
                              state_dir=Path(td) / "state",
                              trigger="manual", note="policy edit")
        self.assertEqual(rec["trigger"], "manual")
        self.assertEqual(rec["note"], "policy edit")


class SubLineScheduler(unittest.TestCase):
    """OPS-3936: between-iteration sub-lines get cadence-gated
    would-run-subline proposals; per-tick/string entries stay silent.
    jobs:-mapped sub-lines gate on emit_run last_run; others on
    proposal cadence."""

    def _repo(self, td: str, sub_lines) -> Path:
        repo = Path(td)
        p = (repo / "docs" / "ssot" / "infrastructure"
             / "ssot.production-lines.yml")
        p.parent.mkdir(parents=True, exist_ok=True)
        lines = ["lines:", "  intake-services:", "    sub_lines:"]
        for s in sub_lines:
            if isinstance(s, str):
                lines.append(f"      - {s}")
                continue
            lines.append(f"      - id: {s['id']}")
            for k in ("phase", "cadence", "cost"):
                if s.get(k):
                    lines.append(f"        {k}: {s[k]}")
            for k in ("emits", "jobs"):
                if s.get(k):
                    vals = (s[k] if isinstance(s[k], list)
                            else [s[k]])
                    lines.append(f"        {k}: "
                                 f"[{', '.join(str(v) for v in vals)}]")
        p.write_text("\n".join(lines) + "\n")
        return repo

    def test_cadence_seconds(self):
        self.assertEqual(di._cadence_seconds("daily"), 86400)
        self.assertEqual(di._cadence_seconds("weekly"), 604800)
        self.assertEqual(di._cadence_seconds("2h"), 7200)
        self.assertEqual(di._cadence_seconds("30m"), 1800)
        self.assertEqual(di._cadence_seconds("7d"), 604800)
        self.assertIsNone(di._cadence_seconds("soon"))
        self.assertIsNone(di._cadence_seconds(None))

    def test_sub_lines_filters_phase_and_cadence(self):
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo(td, [
                "sweeps: answer-sweep",
                {"id": "hygiene-audit", "phase": "between-iteration",
                 "cadence": "daily"},
                {"id": "per-tick-thing", "phase": "per-tick",
                 "cadence": "daily"},
                {"id": "no-cadence", "phase": "between-iteration",
                 "cadence": ""},
            ])
            subs = di._sub_lines(repo)
        self.assertEqual([s["key"] for s in subs],
                         ["intake-services/hygiene-audit"])
        self.assertEqual(subs[0]["cadence_s"], 86400)

    def test_due_gates_on_last_proposed(self):
        sl = {"key": "intake-services/hygiene-audit",
              "line": "intake-services/hygiene-audit", "id": "hygiene-audit",
              "phase": "between-iteration", "cadence_s": 86400,
              "cadence": "daily", "cost": "zero", "emits": []}
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo(td, [
                {"id": "hygiene-audit", "phase": "between-iteration",
                 "cadence": "daily"}])
            state = Path(td) / "state"
            state.mkdir()
            # never proposed -> due
            self.assertEqual(len(di._due_sublines(repo, {}, NOW)), 1)
            # proposed 1h ago -> not due (cadence 24h)
            recent = {"intake-services/hygiene-audit":
                      {"last_proposed": (NOW - timedelta(hours=1))
                       .isoformat()}}
            self.assertEqual(di._due_sublines(repo, recent, NOW), [])
            # proposed 25h ago -> due again
            old = {"intake-services/hygiene-audit":
                   {"last_proposed": (NOW - timedelta(hours=25))
                    .isoformat()}}
            self.assertEqual(len(di._due_sublines(repo, old, NOW)), 1)

    def test_decide_emits_would_run_subline(self):
        sl = {"key": "intake-services/hygiene-audit",
              "line": "intake-services/hygiene-audit", "id": "hygiene-audit",
              "phase": "between-iteration", "cadence_s": 86400,
              "cadence": "daily", "cost": "zero",
              "emits": ["focus-inbox"]}
        p = payloads()
        plan = di.decide([], p, {}, sublines_due=[sl])["plan"]
        subs = [x for x in plan if x["kind"] == "subline"]
        self.assertEqual(len(subs), 1)
        self.assertEqual(subs[0]["verdict"], "would-run-subline")
        self.assertEqual(subs[0]["line"], "intake-services/hygiene-audit")
        # and nothing when not due
        plan2 = di.decide([], p, {}, sublines_due=[])["plan"]
        self.assertFalse(any(x["kind"] == "subline" for x in plan2))

    def test_state_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            state = Path(td)
            di._save_sublines_state(state, {"a/b": {"last_proposed": "x"}})
            self.assertEqual(di._load_sublines_state(state),
                             {"a/b": {"last_proposed": "x"}})
            self.assertEqual(di._load_sublines_state(Path(td) / "nope"), {})

    def test_sub_lines_parses_jobs(self):
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo(td, [
                {"id": "hygiene-audit", "phase": "between-iteration",
                 "cadence": "daily", "jobs": ["session-hygiene-audit"]},
                {"id": "agg", "phase": "between-iteration",
                 "cadence": "weekly", "jobs": ["job-a", "job-b"]},
                {"id": "str-job", "phase": "between-iteration",
                 "cadence": "hourly", "jobs": "job-single"},
            ])
            subs = {s["id"]: s for s in di._sub_lines(repo)}
        self.assertEqual(subs["hygiene-audit"]["jobs"],
                         ["session-hygiene-audit"])
        self.assertEqual(subs["agg"]["jobs"], ["job-a", "job-b"])
        self.assertEqual(subs["str-job"]["jobs"], ["job-single"])

    def test_status_emit_run_gating(self):
        # jobs: declared + ledger evidence -> due iff cadence elapsed
        # since the newest actual producer run.
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo(td, [
                {"id": "hygiene-audit", "phase": "between-iteration",
                 "cadence": "daily", "jobs": ["job-x"]}])
            key = "intake-services/hygiene-audit"
            ev = {"job-x": {"job_id": "job-x",
                            "last_ts": NOW - timedelta(hours=1),
                            "last_rc": 0, "last_host": "idc03",
                            "runs": 30, "failures": 0,
                            "hosts": ["idc03"]}}
            st = di._subline_status(repo, {}, NOW, run_evidence=ev)
            self.assertFalse(st[0]["due"])
            self.assertEqual(st[0]["basis"], "emit_run")
            self.assertEqual(st[0]["last_rc"], 0)
            self.assertEqual(st[0]["run_hosts"], ["idc03"])
            # stale run beyond daily cadence -> due
            ev["job-x"]["last_ts"] = NOW - timedelta(hours=25)
            st = di._subline_status(repo, {}, NOW, run_evidence=ev)
            self.assertTrue(st[0]["due"])
            # ledger answered but job unseen -> never ran -> due
            st = di._subline_status(repo, {}, NOW, run_evidence={})
            self.assertTrue(st[0]["due"])
            self.assertEqual(st[0]["basis"], "emit_run")
            self.assertIsNone(st[0]["last_run"])
            # ledger unreachable (None) -> proposal-cadence fallback
            st = di._subline_status(repo, {}, NOW, run_evidence=None)
            self.assertTrue(st[0]["due"])
            self.assertEqual(st[0]["basis"], "proposal")
            st = di._subline_status(
                repo, {key: {"last_proposed":
                             (NOW - timedelta(hours=1)).isoformat()}},
                NOW, run_evidence=None)
            self.assertFalse(st[0]["due"])

    def test_decide_subline_carried_and_inbox(self):
        sl = {"key": "intake-services/hygiene-audit",
              "line": "intake-services/hygiene-audit",
              "id": "session-hygiene-audit",
              "phase": "between-iteration", "cadence_s": 86400,
              "cadence": "daily", "cost": "zero", "emits": [],
              "jobs": ["session-hygiene-audit"], "basis": "emit_run",
              "last_run": "2027-01-01T05:10:00+07:00", "last_rc": 0,
              "run_hosts": ["idc03"], "jobs_seen": 1,
              "last_proposed": None, "due": True}
        p = payloads(focus_inbox={"entries": [
            {"file": "2027-01-02-0510-hygiene.yml",
             "head": "title: litter\nsource:\n"
                     "  session: session-hygiene-audit\n"}]})
        prior = {"__sublime__:intake-services/hygiene-audit":
                 {"verdict": "would-run-subline", "streak": 4}}
        plan = di.decide([], p, {}, prior=prior,
                         sublines_due=[sl])["plan"]
        subs = [x for x in plan if x["kind"] == "subline"]
        self.assertEqual(len(subs), 1)
        self.assertEqual(subs[0]["carried"], 4)
        self.assertIn("emit_run", subs[0]["reason"])
        self.assertIn("last producer run", subs[0]["reason"])
        self.assertEqual(len(subs[0]["subline"]["inbox"]), 1)
        # a different verdict in prior resets the streak
        prior["__sublime__:intake-services/hygiene-audit"]["verdict"] = \
            "observe"
        plan = di.decide([], p, {}, prior=prior,
                         sublines_due=[sl])["plan"]
        subs = [x for x in plan if x["kind"] == "subline"]
        self.assertEqual(subs[0]["carried"], 0)

    def test_run_once_subline_runs_summary(self):
        import unittest.mock
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo(td, [
                {"id": "hygiene-audit", "phase": "between-iteration",
                 "cadence": "daily", "jobs": ["job-x"]},
                {"id": "heartbeat", "phase": "between-iteration",
                 "cadence": "weekly"}])
            sd = Path(td) / "state"
            routes = {"/queue": {"ok": True, "queued": [],
                                 "human_waiting": [], "claimed": []},
                      "/cards": {"cards": []},
                      "/devin-lane": {"ok": True, "would_deny": None,
                                      "inflight": 0, "cap": 8,
                                      "effective_cap": 8},
                      "/brake": {"ok": True, "families": {}},
                      "/board/needs-you": {"items": []},
                      "/fleet-vitals": {"ok": True, "hosts": {}}}
            ev = {"job-x": {"job_id": "job-x",
                            "last_ts": datetime.now(tz=timezone.utc)
                            - timedelta(hours=30),
                            "last_rc": 0, "last_host": "idc03",
                            "runs": 30, "failures": 0,
                            "hosts": ["idc03"]}}
            with unittest.mock.patch.object(
                    di, "_subline_run_evidence",
                    return_value=ev) as m_ev:
                rec = di.run_once("http://test", repo,
                                  fetch=FakeFetch(routes), state_dir=sd)
            self.assertTrue(m_ev.called)
            runs = {s["key"]: s
                    for s in rec["decision"]["summary"]["subline_runs"]}
            self.assertEqual(set(runs),
                             {"intake-services/hygiene-audit",
                              "intake-services/heartbeat"})
            hyg = runs["intake-services/hygiene-audit"]
            self.assertTrue(hyg["due"])          # 30h > daily cadence
            self.assertEqual(hyg["basis"], "emit_run")
            self.assertIsNotNone(hyg["last_run"])
            self.assertEqual(hyg["last_rc"], 0)
            hb = runs["intake-services/heartbeat"]
            self.assertTrue(hb["due"])           # never proposed -> due
            self.assertEqual(hb["basis"], "proposal")
            # both emitted would-run-subline plan items
            plan_subs = [p for p in rec["decision"]["plan"]
                         if p.get("kind") == "subline"]
            self.assertEqual(len(plan_subs), 2)
            # state persisted last_proposed for cadence gating
            state = json.loads((sd / "sublines-state.json").read_text())
            self.assertIn("intake-services/hygiene-audit", state)
            # second tick: hygiene not due (last_run still 30h? no —
            # emit_run evidence is mocked fresh each call; proposal
            # fallback sub-line gates on last_proposed)
            with unittest.mock.patch.object(
                    di, "_subline_run_evidence", return_value=ev):
                rec2 = di.run_once("http://test", repo,
                                   fetch=FakeFetch(routes), state_dir=sd)
            runs2 = {s["key"]: s for s in
                     rec2["decision"]["summary"]["subline_runs"]}
            self.assertFalse(runs2["intake-services/heartbeat"]["due"])
            # hygiene still due — emit_run basis ignores last_proposed
            self.assertTrue(runs2["intake-services/hygiene-audit"]["due"])

    def test_ssot_subline_objects_schema(self):
        # The real production-lines file: every object sub_line carries
        # a valid phase; between-iteration entries parse a cadence and
        # declare their emit_run producer jobs.
        import yaml
        doc = yaml.safe_load((REPO / "docs" / "ssot" / "infrastructure"
                              / "ssot.production-lines.yml").read_text())
        seen = {}
        for line_name, line in (doc.get("lines") or {}).items():
            if not isinstance(line, dict):
                continue
            for entry in line.get("sub_lines") or []:
                if isinstance(entry, str):
                    continue
                self.assertIsInstance(entry, dict)
                sid = entry.get("id")
                self.assertTrue(sid, f"{line_name}: sub_line missing id")
                phase = entry.get("phase") or "per-tick"
                self.assertIn(phase, ("per-tick", "between-iteration"),
                              f"{line_name}/{sid}: bad phase {phase}")
                if phase == "between-iteration":
                    self.assertIsNotNone(
                        di._cadence_seconds(entry.get("cadence")),
                        f"{line_name}/{sid}: unparseable cadence")
                    jobs = entry.get("jobs")
                    self.assertIsInstance(jobs, list,
                                          f"{line_name}/{sid}: jobs")
                    self.assertTrue(
                        all(isinstance(j, str) and j for j in jobs),
                        f"{line_name}/{sid}: jobs must be job-id strs")
                    seen[f"{line_name}/{sid}"] = entry
        for key in ("agent-work/opencode-feedstock",
                    "agent-work/trading-research-producers",
                    "intake-services/session-hygiene-audit"):
            self.assertIn(key, seen)
        self.assertEqual(
            seen["intake-services/session-hygiene-audit"]["jobs"],
            ["session-hygiene-audit"])
        self.assertEqual(
            seen["agent-work/opencode-feedstock"]["jobs"],
            ["opencode-feedstock"])


class CensusFeed(unittest.TestCase):
    """converge-census -> iteration feed: per-pair verdicts from
    converge-check.json become census-drift / census-check-error work
    items; census-drift rides the dry-run lane with the exact
    playbook+host pair (no card-id prefix guessing)."""

    CENSUS = {
        "playbooks/tmp-janitor.yml@tony-dell":
            {"tier": "digest", "last_status": "drift",
             "clean_streak": 2, "last_check": 1798763900.0,
             "apply_var": "tmp_janitor_apply"},
        "playbooks/ada-ocb-audit.yml@localhost":
            {"tier": "digest", "last_status": "error",
             "fail_streak": 3, "last_error": "playbook rc=1"},
        "playbooks/foo.yml@mn01":
            {"tier": "digest", "last_status": "error",
             "fail_streak": 2, "last_error": "rc=2"},
        "playbooks/bar.yml@idc02":
            {"tier": "digest", "last_status": "clean",
             "clean_streak": 5},
    }

    def _payload(self):
        return payloads(converge_census={"pairs": dict(self.CENSUS)})

    def test_catalog_emits_drift_and_persistent_error_only(self):
        items = di.catalog(self._payload(), NOW)
        by_id = {i["id"]: i for i in items}
        drift = by_id["playbooks/tmp-janitor.yml@tony-dell"]
        self.assertEqual(drift["kind"], "census-drift")
        self.assertEqual(drift["playbook"],
                         "ansible/playbooks/tmp-janitor.yml")
        self.assertEqual(drift["host"], "tony-dell")
        self.assertEqual(drift["tier"], "digest")
        self.assertEqual(drift["apply_var"], "tmp_janitor_apply")
        err = by_id["playbooks/ada-ocb-audit.yml@localhost"]
        self.assertEqual(err["kind"], "census-check-error")
        self.assertEqual(err["fail_streak"], 3)
        # fail_streak 2 stays in converge-check's own backoff; clean
        # pairs never surface.
        self.assertNotIn("playbooks/foo.yml@mn01", by_id)
        self.assertNotIn("playbooks/bar.yml@idc02", by_id)

    def test_decide_census_verdicts_and_pair_passthrough(self):
        items = di.catalog(self._payload(), NOW)
        plan = {p["id"]: p for p in
                di.decide(items, self._payload(), {}, [])["plan"]}
        d = plan["playbooks/tmp-janitor.yml@tony-dell"]
        self.assertEqual(d["verdict"], "would-assess-drift")
        self.assertEqual(d["executor"], "ansible")
        self.assertEqual(d["line"], "infra-actuation/drift-remediation")
        self.assertEqual(d["playbook_rel"],
                         "ansible/playbooks/tmp-janitor.yml")
        self.assertEqual(d["host_limit"], "tony-dell")
        self.assertEqual(d["apply_var"], "tmp_janitor_apply")
        e = plan["playbooks/ada-ocb-audit.yml@localhost"]
        self.assertEqual(e["verdict"], "would-card")
        # pair fields are carried for census kinds but would-card never
        # reaches the dry-run lane (only would-assess-drift does).
        self.assertEqual(e["playbook_rel"],
                         "ansible/playbooks/ada-ocb-audit.yml")

    def test_dryrun_checks_exact_census_pair(self):
        import os
        import subprocess
        import unittest.mock
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "repo"
            pb = repo / "ansible" / "playbooks" / "tmp-janitor.yml"
            pb.parent.mkdir(parents=True)
            pb.write_text("- hosts: all\n  tasks: []\n")
            cc = Path(td) / "converge-check.json"
            cc.write_text(json.dumps({"census": dict(self.CENSUS)}))
            fetch = FakeFetch({
                "/queue": {"ok": True, "queued": [], "human_waiting": [],
                           "claimed": [], "counts": {}, "hosts": {}},
                "/cards": {"cards": []},
                "/devin-lane": {"ok": True, "would_deny": None,
                                "inflight": 0, "cap": 8,
                                "effective_cap": 8},
                "/brake": {"ok": True, "families": {}},
                "/board/needs-you": {"items": []},
                "/fleet-vitals": {"ok": True}})

            def runner():
                return subprocess.CompletedProcess(
                    args=[], returncode=0,
                    stdout="tony-dell : ok=4 changed=2 unreachable=0 "
                           "failed=0\nPLAY RECAP\n", stderr="")

            with unittest.mock.patch.dict(
                    os.environ, {"CONVERGE_STATE": str(cc)}):
                rec = di.run_once("http://test", repo, fetch=fetch,
                                  state_dir=Path(td) / "state",
                                  dry_run=True, dry_runner=runner)
        results = rec.get("actuation", {}).get("results") or []
        hit = [r for r in results
               if r.get("id") == "playbooks/tmp-janitor.yml@tony-dell"]
        self.assertEqual(len(hit), 1)
        self.assertEqual(hit[0]["playbook"],
                         "ansible/playbooks/tmp-janitor.yml")
        self.assertEqual(hit[0]["limit"], "tony-dell")
        self.assertEqual(hit[0]["changed"], 2)
        plan = {p["id"]: p for p in rec["decision"]["plan"]}
        self.assertEqual(
            plan["playbooks/tmp-janitor.yml@tony-dell"]["would_apply"]
            ["changed"], 2)

    def test_apply_var_reaches_check_argv(self):
        """Gated playbooks must be checked WITH -e <var>=true — the
        census lane runs them that way; without the var every gated
        task skips and changed=0 hides real drift."""
        import subprocess
        import unittest.mock
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "repo"
            pb = repo / "ansible" / "playbooks" / "gated.yml"
            pb.parent.mkdir(parents=True)
            pb.write_text("- hosts: all\n  tasks: []\n")
            wrap = repo / "scripts" / "ansible-run.sh"
            wrap.parent.mkdir(parents=True)
            wrap.write_text("#!/bin/sh\n")
            seen = {}

            def fake_run(argv, **kw):
                seen["argv"] = argv
                return subprocess.CompletedProcess(
                    args=argv, returncode=0,
                    stdout="ok=1 changed=0\n", stderr="")

            with unittest.mock.patch.object(
                    di.subprocess, "run", side_effect=fake_run):
                di.run_playbook_check(
                    repo, "ansible/playbooks/gated.yml",
                    limit="tony-dell", apply_var="gated_apply")
        argv = seen["argv"]
        self.assertIn("--check", argv)
        self.assertIn("--diff", argv)
        self.assertIn("--limit", argv)
        self.assertEqual(argv[argv.index("--limit") + 1], "tony-dell")
        self.assertIn("-e", argv)
        self.assertEqual(argv[argv.index("-e") + 1],
                         "gated_apply=true")


class LaneStage(unittest.TestCase):
    """opencode_stage source -> lane-stage item (graduation visibility)."""

    def test_catalog_emits_lane_stage_item(self):
        p = payloads(opencode_stage={
            "stage": "S3",
            "jobs_completed": {"S3": 9, "S5": 3},
            "review_due": "2027-01-07",
            "path": "/x/stage.json"})
        items = di.catalog(p, NOW)
        ls = [i for i in items if i["kind"] == "lane-stage"]
        self.assertEqual(len(ls), 1)
        self.assertEqual(ls[0]["stage"], "S3")
        self.assertEqual(ls[0]["jobs_completed"], {"S3": 9, "S5": 3})
        self.assertTrue(ls[0]["id"].startswith("lane-stage:"))

    def test_catalog_skips_missing_stage(self):
        items = di.catalog(payloads(opencode_stage=None), NOW)
        self.assertFalse(any(i["kind"] == "lane-stage" for i in items))

    def test_decide_lane_stage_observes(self):
        items = [{"kind": "lane-stage", "id": "lane-stage:h",
                  "ref": "", "title": "", "column": "",
                  "stage": "S5", "jobs_completed": {"S5": 3},
                  "review_due": ""}]
        plan = {p["id"]: p for p in
                di.decide(items, payloads(), {}, [])["plan"]}
        self.assertEqual(plan["lane-stage:h"]["verdict"], "observe")

    def test_collect_stage_missing_file_is_skipped_ok(self):
        # No stage.json under a scratch XDG_STATE_HOME -> skipped-ok,
        # never a degradation (hosts without the lane are normal).
        import os
        import unittest.mock
        fetch = FakeFetch({"/queue": {"ok": True},
                           "/cards": {"cards": []}})
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            (repo / "docs/ssot/focus-inbox").mkdir(parents=True)
            with unittest.mock.patch.dict(
                    os.environ,
                    {"XDG_STATE_HOME": str(Path(td) / "xdg"),
                     # empty string is falsy -> falls through to the
                     # XDG_STATE_HOME/opencode-lane path under test
                     "OPENCODE_LANE_STATE": ""}):
                p, health = di.collect(fetch, "http://x", repo)
        self.assertTrue(health["opencode_stage"]["ok"])
        self.assertIn("skipped", health["opencode_stage"])
        self.assertIsNone(p["opencode_stage"])


class _Proc:
    def __init__(self, stdout="", stderr="", rc=0):
        self.stdout = stdout
        self.stderr = stderr
        self.returncode = rc


def _ci_run(argv, **kw):
    """Fake subprocess.run for _collect_ci_failures: answers the git
    remote probe then gh run list."""
    if "remote" in argv:
        return _Proc(stdout="git@github.com:tonezzz/chaba.git\n")
    if "run" in argv and "list" in argv:
        return _Proc(stdout=json.dumps([
            {"databaseId": 111, "workflowName": "ci-gate",
             "headSha": "abc123def456", "headBranch": "master",
             "status": "completed", "conclusion": "failure",
             "url": "https://github.com/tonezzz/chaba/actions/runs/111",
             "createdAt": "2026-12-31T10:00:00Z",
             "displayTitle": "ci-gate"},
            {"databaseId": 222, "workflowName": "ci-gate",
             "headSha": "def456", "headBranch": "master",
             "status": "completed", "conclusion": "success",
             "url": "https://github.com/tonezzz/chaba/actions/runs/222",
             "createdAt": "2026-12-31T10:00:00Z", "displayTitle": "ok"},
            {"databaseId": 333, "workflowName": "ci-gate",
             "headSha": "old1", "headBranch": "master",
             "status": "completed", "conclusion": "failure",
             "url": "https://github.com/tonezzz/chaba/actions/runs/333",
             "createdAt": "2026-12-20T10:00:00Z", "displayTitle": "old"},
            {"databaseId": 444, "workflowName": "ci-gate",
             "headSha": "run1", "headBranch": "master",
             "status": "in_progress", "conclusion": "",
             "url": "https://github.com/tonezzz/chaba/actions/runs/444",
             "createdAt": "2026-12-31T11:00:00Z", "displayTitle": "wip"},
        ]))
    raise AssertionError(f"unexpected argv {argv}")


class CiFindings(unittest.TestCase):
    """ci_failures source -> ci-finding items (OPS-3930-A)."""

    def _payload(self, **kw):
        runs = [{
            "databaseId": 111, "workflowName": "ci-gate",
            "headSha": "abc123def456", "conclusion": "failure",
            "url": "https://github.com/tonezzz/chaba/actions/runs/111",
            "createdAt": "2026-12-31T10:00:00Z", "displayTitle": "t"}]
        return payloads(ci_failures={
            "ok": True, "repo": "tonezzz/chaba", "runs": runs, **kw})

    def test_collect_filters_conclusions_and_age(self):
        import unittest.mock
        with unittest.mock.patch.dict(
                os.environ, {"ITERATION_CI_REPO": "tonezzz/chaba"}):
            out = di._collect_ci_failures(Path("/x"), run=_ci_run)
        self.assertTrue(out["ok"])
        # only the fresh completed failure survives (222=success,
        # 333=older than CI_MAX_AGE_H, 444=in_progress)
        self.assertEqual([r["databaseId"] for r in out["runs"]], [111])

    def test_collect_per_status_calls_merge_and_dedupe(self):
        # One gh run list per bad conclusion; runs merge by
        # databaseId and sort newest-first.
        import unittest.mock
        payloads_by_status = {
            "failure": [{"databaseId": 111, "workflowName": "ci-gate",
                         "headSha": "a", "headBranch": "master",
                         "status": "completed", "conclusion": "failure",
                         "url": "u1", "createdAt": "2026-12-31T10:00:00Z",
                         "displayTitle": "f"}],
            "timed_out": [{"databaseId": 222, "workflowName": "ssot",
                           "headSha": "b", "headBranch": "master",
                           "status": "completed", "conclusion": "timed_out",
                           "url": "u2", "createdAt": "2026-12-31T12:00:00Z",
                           "displayTitle": "t"},
                          {"databaseId": 111, "workflowName": "ci-gate",
                           "headSha": "a", "headBranch": "master",
                           "status": "completed", "conclusion": "failure",
                           "url": "u1", "createdAt": "2026-12-31T10:00:00Z",
                           "displayTitle": "f"}],
            "startup_failure": [],
        }
        seen = []

        def fake(argv, **kw):
            if "remote" in argv:
                return _Proc(stdout="git@github.com:t/c.git\n")
            if "run" in argv and "list" in argv:
                seen.append(argv)
                status = argv[argv.index("--status") + 1]
                return _Proc(stdout=json.dumps(
                    payloads_by_status.get(status, [])))
            raise AssertionError(f"unexpected argv {argv}")

        with unittest.mock.patch.dict(
                os.environ, {"ITERATION_CI_REPO": "t/c"}):
            out = di._collect_ci_failures(Path("/x"), run=fake)
        self.assertTrue(out["ok"])
        self.assertEqual(
            sorted(a[a.index("--status") + 1] for a in seen),
            ["failure", "startup_failure", "timed_out"])
        self.assertTrue(all("--created" in a for a in seen))
        ids = [r["databaseId"] for r in out["runs"]]
        self.assertEqual(ids, [222, 111])  # deduped, newest first

    def test_collect_gh_error_is_ok_false(self):
        import unittest.mock
        def bad(argv, **kw):
            if "remote" in argv:
                return _Proc(stdout="git@github.com:t/c.git\n")
            return _Proc(stderr="HTTP 403", rc=1)
        with unittest.mock.patch.dict(
                os.environ, {"ITERATION_CI_REPO": "t/c"}):
            out = di._collect_ci_failures(Path("/x"), run=bad)
        self.assertFalse(out["ok"])
        self.assertIn("403", out["error"])

    def test_catalog_emits_ci_finding_uncarded(self):
        items = di.catalog(self._payload(), NOW)
        ci = [i for i in items if i["kind"] == "ci-finding"]
        self.assertEqual(len(ci), 1)
        self.assertEqual(ci[0]["id"], "ci:111")
        self.assertEqual(ci[0]["workflow"], "ci-gate")
        self.assertFalse(ci[0]["carded"])

    def test_catalog_marks_carded_when_run_url_in_card(self):
        c = card("7", spec="investigate https://github.com/tonezzz/chaba/"
                               "actions/runs/111 ci-gate failure")
        p = self._payload()
        p["cards"]["cards"] = [c]
        items = di.catalog(p, NOW)
        ci = [i for i in items if i["kind"] == "ci-finding"]
        self.assertTrue(ci[0]["carded"])
        self.assertEqual(ci[0]["carded_ref"], "OPS-7")

    def test_decide_would_card_uncarded(self):
        items = [{"kind": "ci-finding", "id": "ci:111", "ref": "",
                  "title": "", "column": "", "carded": False,
                  "workflow": "ci-gate", "conclusion": "failure",
                  "head_sha": "abc123", "url": "u", "age_days": 0.1}]
        plan = {p["id"]: p for p in
                di.decide(items, payloads(), {}, [])["plan"]}
        self.assertEqual(plan["ci:111"]["verdict"], "would-card")

    def test_decide_observes_when_carded(self):
        items = [{"kind": "ci-finding", "id": "ci:111", "ref": "",
                  "title": "", "column": "", "carded": True,
                  "carded_ref": "OPS-7", "workflow": "ci-gate",
                  "conclusion": "failure", "head_sha": "abc123",
                  "url": "u", "age_days": 0.1}]
        plan = {p["id"]: p for p in
                di.decide(items, payloads(), {}, [])["plan"]}
        self.assertEqual(plan["ci:111"]["verdict"], "observe")

    def test_collect_ssh_alias_remote_resolves_via_gh_repo_view(self):
        # idc03 remotes use the gh-chaba ssh alias — the github.com regex
        # misses, gh repo view resolves the slug instead.
        import unittest.mock
        calls = []

        def fake(argv, **kw):
            calls.append(argv)
            if "remote" in argv:
                return _Proc(stdout="gh-chaba:tonezzz/chaba.git\n")
            if "repo" in argv and "view" in argv:
                return _Proc(stdout=json.dumps(
                    {"nameWithOwner": "tonezzz/chaba"}))
            if "run" in argv and "list" in argv:
                return _Proc(stdout="[]")
            raise AssertionError(f"unexpected argv {argv}")

        with unittest.mock.patch.dict(
                os.environ, {"ITERATION_CI_REPO": ""}):
            out = di._collect_ci_failures(Path("/x"), run=fake)
        self.assertTrue(out["ok"])
        self.assertEqual(out["repo"], "tonezzz/chaba")
        self.assertTrue(any("repo" in a and "view" in a for a in calls))
        self.assertTrue(any("run" in a and "list" in a for a in calls))

    def test_collect_ci_failures_failure_is_degraded_not_fatal(self):
        fetch = FakeFetch({"/queue": {"ok": True},
                           "/cards": {"cards": []}})
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            (repo / "docs/ssot/focus-inbox").mkdir(parents=True)
            p, health = di.collect(fetch, "http://x", repo)
        # scratch dir has no git origin -> skipped-ok, never fatal
        self.assertTrue(health["ci_failures"]["ok"])
        self.assertIsNotNone(p["ci_failures"])


class AuditFindingSubline(unittest.TestCase):
    """Audit -> assess -> apply -> verify loop (OPS-3866 child):
    remediation:/suggested_card:/standing_card: policy fields on
    mode:audit rows, audit-state.json finding persistence, signature
    dedupe, and the cadence split in the real SSOT."""

    POLICY = """
lines:
  infra-actuation:
    ansible_actuation:
      audit-demo:
        playbook: ansible/playbooks/audit-demo.yml
        mode: audit
        every_ticks: 1
        remediation: ansible/playbooks/fix-demo.yml
      fix-demo-apply:
        playbook: ansible/playbooks/fix-demo.yml
        mode: apply
        card_classes: ['^audit-remediate-audit-demo']
        apply_var: fix_demo_apply
        max_changes: 10
        apply_env: DISPATCH_ITERATION_APPLY_FIX_DEMO
"""

    POLICY_SUGGEST = """
lines:
  infra-actuation:
    ansible_actuation:
      audit-jobs:
        playbook: ansible/playbooks/audit-jobs.yml
        mode: audit
        every_ticks: 1
        standing_card: stand-jobs-alert
        suggested_card:
          title: "jobs drift fix — <date>"
          spec: |
            audit-jobs findings on <date>: playbook=<playbook>
            hosts=<host> failed=<failed> unreachable=<unreachable>
"""

    def _routes(self, *cards_):
        return {"/queue": {"ok": True, "queued": [], "human_waiting": [],
                           "claimed": [], "counts": {}, "hosts": {}},
                "/cards": {"cards": list(cards_)},
                "/devin-lane": {"ok": True, "would_deny": None,
                                "inflight": 0, "cap": 8,
                                "effective_cap": 8},
                "/brake": {"ok": True, "families": {}},
                "/board/needs-you": {"items": []},
                "/fleet-vitals": {"ok": True}}

    def _repo(self, td, policy):
        repo = Path(td) / "repo"
        ssot = (repo / "docs" / "ssot" / "infrastructure"
                / "ssot.production-lines.yml")
        ssot.parent.mkdir(parents=True, exist_ok=True)
        ssot.write_text(policy)
        for rel in ("ansible/playbooks/audit-demo.yml",
                    "ansible/playbooks/fix-demo.yml",
                    "ansible/playbooks/audit-jobs.yml"):
            pb = repo / rel
            pb.parent.mkdir(parents=True, exist_ok=True)
            pb.write_text("- hosts: all\n  tasks: []\n")
        return repo

    @staticmethod
    def _audit_res(findings, hosts=(), changed=0, rc=0):
        return {"playbook": "ansible/playbooks/audit-demo.yml", "rc": rc,
                "changed": changed, "failed": findings,
                "unreachable": 0, "findings": findings,
                "finding_hosts": list(hosts), "changed_hosts": []}

    def _run_loop(self, td, audit_script, check_changes, apply_rc=0):
        """Drive run_once ticks with mocked actuation playbooks.
        Returns (records, check_calls, apply_calls)."""
        import unittest.mock
        repo = self._repo(td, self.POLICY)
        sd = Path(td) / "state"
        fetch = FakeFetch(self._routes())
        check_calls, apply_calls = [], []
        audit_iter = iter(audit_script)

        def fake_audit(repo_, rel, **kw):
            return next(audit_iter)

        def fake_check(repo_, rel, **kw):
            check_calls.append({"rel": rel, **kw})
            return {"playbook": rel, "rc": 0,
                    "changed": check_changes[len(check_calls) - 1],
                    "failed": 0, "unreachable": 0}

        def fake_apply(repo_, rel, **kw):
            apply_calls.append({"rel": rel, **kw})
            return {"playbook": rel, "rc": apply_rc, "changed": 1,
                    "card_id": kw.get("card_id"),
                    "limit": kw.get("limit")}

        records = []
        ticks = []
        with unittest.mock.patch.dict(
                "os.environ", {"DISPATCH_ITERATION_APPLY_FIX_DEMO": "1"}):
            with unittest.mock.patch.object(
                    di, "run_playbook_audit", side_effect=fake_audit), \
                 unittest.mock.patch.object(
                    di, "run_playbook_check", side_effect=fake_check), \
                 unittest.mock.patch.object(
                    di, "run_playbook_apply", side_effect=fake_apply):
                for _ in range(4):
                    records.append(di.run_once(
                        "http://test", repo, fetch=fetch, state_dir=sd,
                        dry_run=True, apply=True))
                    ticks.append((len(check_calls), len(apply_calls)))
        return records, check_calls, apply_calls, ticks

    def test_remediation_loop_audit_assess_check_apply_verify(self):
        # Done-when: seeded drift -> audit-finding -> would-assess ->
        # --check -> gated apply -> next-tick verify-clean, all in
        # iterations.jsonl.
        dirty = self._audit_res(2, hosts=["testhost"], changed=1)
        clean = self._audit_res(0)
        with tempfile.TemporaryDirectory() as td:
            records, checks, applies, ticks = self._run_loop(
                td, [dirty, dirty, clean, clean], [2, 0])
            sd = Path(td) / "state"
            audit_state = json.loads(
                (sd / "audit-state.json").read_text())
            apply_state = json.loads(
                (sd / "apply-state.json").read_text())
            iter_lines = (sd / "iterations.jsonl").read_text().splitlines()

        def plan_of(rec, pid):
            return {p["id"]: p for p in rec["decision"]["plan"]}.get(pid)

        # tick1: audit finding opens state; would-assess item emitted
        # post-actuation (not yet checked — checks/applies still 0).
        self.assertEqual(plan_of(records[0], "audit-remediate-audit-demo")
                         ["verdict"], "would-assess-drift")
        self.assertEqual(ticks[0], (0, 0))
        audit_res = [r for r in records[0]["actuation"]["results"]
                     if r["id"] == "audit:audit-demo"][0]
        self.assertTrue(audit_res["drift_detected"])

        # tick2: injected item runs --check scoped to finding hosts,
        # changed>0 routes into the gated apply with card_id +
        # apply_var. tick3: check clean, no apply; audit resolves.
        # tick4: resolved — no further check/apply.
        self.assertEqual(ticks, [(0, 0), (1, 1), (2, 1), (2, 1)])
        self.assertEqual(len(checks), 2)
        self.assertEqual(checks[0]["rel"],
                         "ansible/playbooks/fix-demo.yml")
        self.assertEqual(checks[0]["limit"], "testhost")
        self.assertEqual(checks[0]["apply_var"], "fix_demo_apply")
        self.assertEqual(len(applies), 1)
        self.assertEqual(applies[0]["card_id"],
                         "audit-remediate-audit-demo")
        self.assertEqual(applies[0]["limit"], "testhost")
        self.assertEqual(applies[0]["apply_var"], "fix_demo_apply")
        applied = [r for r in records[1]["actuation"]["results"]
                   if r["id"] == "audit-remediate-audit-demo"][0]
        self.assertEqual(applied["applied"]["rc"], 0)

        # tick3: check clean; audit resolves the finding —
        # resolved_finding visible in the ledger.
        audit_res3 = [r for r in records[2]["actuation"]["results"]
                      if r["id"] == "audit:audit-demo"][0]
        self.assertTrue(audit_res3["resolved_finding"])
        self.assertFalse(audit_state["audit-demo"]["open"])
        self.assertIn("resolved_at", audit_state["audit-demo"])

        # tick4: resolved finding no longer emits the assess item.
        self.assertIsNone(plan_of(records[3],
                                  "audit-remediate-audit-demo"))

        # apply-state streak ledger recorded the apply.
        self.assertEqual(
            apply_state["audit-remediate-audit-demo"]["applies"], 1)

        # every stage visible in iterations.jsonl.
        self.assertEqual(len(iter_lines), 4)
        recs = [json.loads(l) for l in iter_lines]
        self.assertTrue(any(
            r["id"] == "audit:audit-demo" and r.get("drift_detected")
            for r in recs[0]["actuation"]["results"]))
        self.assertTrue(any(
            r["id"] == "audit:audit-demo" and r.get("resolved_finding")
            for r in recs[2]["actuation"]["results"]))

    def test_remediation_needs_apply_row_and_env(self):
        # No matching mode:apply row -> check runs but apply never
        # fires even with drift (gate is policy, not hope).
        dirty = self._audit_res(1, hosts=["h1"])
        clean = self._audit_res(0)
        policy = """
lines:
  infra-actuation:
    ansible_actuation:
      audit-demo:
        playbook: ansible/playbooks/audit-demo.yml
        mode: audit
        every_ticks: 1
        remediation: ansible/playbooks/fix-demo.yml
"""
        import unittest.mock
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo(td, policy)
            sd = Path(td) / "state"
            fetch = FakeFetch(self._routes())
            audit_iter = iter([dirty, dirty])
            applies = []

            def fake_apply(*a, **kw):
                applies.append(kw)
                return {"rc": 0}
            with unittest.mock.patch.object(
                    di, "run_playbook_audit",
                    side_effect=lambda *a, **k: next(audit_iter)), \
                 unittest.mock.patch.object(
                    di, "run_playbook_check",
                    return_value={"rc": 0, "changed": 3}), \
                 unittest.mock.patch.object(
                    di, "run_playbook_apply", side_effect=fake_apply):
                for _ in range(2):
                    di.run_once("http://test", repo, fetch=fetch,
                                state_dir=sd, dry_run=True, apply=True)
        self.assertEqual(applies, [])

    def _suggested_run(self, td, extra_cards):
        import unittest.mock
        repo = self._repo(td, self.POLICY_SUGGEST)
        sd = Path(td) / "state"
        fetch = FakeFetch(self._routes(*extra_cards))
        dirty = {"playbook": "ansible/playbooks/audit-jobs.yml", "rc": 0,
                 "changed": 0, "failed": 1, "unreachable": 1,
                 "findings": 2, "finding_hosts": ["tony-dell"],
                 "changed_hosts": []}
        with unittest.mock.patch.object(
                di, "run_playbook_audit", return_value=dirty):
            rec = di.run_once("http://test", repo, fetch=fetch,
                              state_dir=sd, dry_run=True)
        return rec, sd

    def test_suggested_card_emits_rendered_would_card(self):
        with tempfile.TemporaryDirectory() as td:
            rec, _ = self._suggested_run(td, [])
        plan = {p["id"]: p for p in rec["decision"]["plan"]}
        p = plan.get("audit-card-audit-jobs")
        self.assertIsNotNone(p)
        self.assertEqual(p["verdict"], "would-card")
        self.assertEqual(p["kind"], "audit-suggested-card")
        self.assertEqual(p["signature"], "audit-fix:audit-jobs")
        spec = p["card_spec"]
        self.assertIn("audit-jobs findings on", spec)
        self.assertIn("ansible/playbooks/audit-jobs.yml", spec)
        self.assertIn("tony-dell", spec)
        self.assertIn("failed=1", spec)
        self.assertIn("signature: audit-fix:audit-jobs", spec)
        self.assertTrue(p["card_title"].startswith("jobs drift fix — "))
        self.assertNotIn("<date>", p["card_title"])

    def test_suggested_card_dedupes_on_open_signature(self):
        # A fix card already carrying the audit-fix signature suppresses
        # re-filing — exactly one card per signature.
        existing = card("fix-card-1", column="backlog",
                        spec="reconcile jobs drift\n"
                             "signature: audit-fix:audit-jobs")
        with tempfile.TemporaryDirectory() as td:
            rec, _ = self._suggested_run(td, [existing])
        plan = {p["id"]: p for p in rec["decision"]["plan"]}
        p = plan.get("audit-card-audit-jobs")
        self.assertEqual(p["verdict"], "observe")
        self.assertIn("already open", p["reason"])

    def test_standing_card_suppresses_to_observe(self):
        # Legacy ansible-*-alert card still open -> observe, not
        # would-card (superseded-by transition window).
        standing = card("stand-jobs-alert", column="backlog",
                        action={"status": "idle", "type": "manual"})
        with tempfile.TemporaryDirectory() as td:
            rec, _ = self._suggested_run(td, [standing])
        plan = {p["id"]: p for p in rec["decision"]["plan"]}
        p = plan.get("audit-card-audit-jobs")
        self.assertEqual(p["verdict"], "observe")
        self.assertIn("stand-jobs-alert", p["reason"])

    def test_done_standing_card_does_not_suppress(self):
        standing = card("stand-jobs-alert", column="done")
        with tempfile.TemporaryDirectory() as td:
            rec, _ = self._suggested_run(td, [standing])
        plan = {p["id"]: p for p in rec["decision"]["plan"]}
        self.assertEqual(plan["audit-card-audit-jobs"]["verdict"],
                         "would-card")

    def test_legacy_audit_finding_suppressed_by_standing(self):
        # Rows with neither remediation nor suggested_card keep the
        # legacy audit-finding-* item — now standing-card aware.
        policy = """
lines:
  infra-actuation:
    ansible_actuation:
      audit-legacy:
        playbook: ansible/playbooks/audit-jobs.yml
        mode: audit
        every_ticks: 1
        standing_card: stand-legacy
"""
        import unittest.mock
        standing = card("stand-legacy", column="backlog",
                        action={"status": "idle", "type": "manual"})
        dirty = {"playbook": "ansible/playbooks/audit-jobs.yml", "rc": 0,
                 "changed": 0, "failed": 1, "unreachable": 0,
                 "findings": 1, "finding_hosts": ["h1"],
                 "changed_hosts": []}
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo(td, policy)
            fetch = FakeFetch(self._routes(standing))
            with unittest.mock.patch.object(
                    di, "run_playbook_audit", return_value=dirty):
                rec = di.run_once("http://test", repo, fetch=fetch,
                                  state_dir=Path(td) / "state",
                                  dry_run=True)
        plan = {p["id"]: p for p in rec["decision"]["plan"]}
        p = plan.get("audit-finding-audit-legacy")
        self.assertEqual(p["verdict"], "observe")
        self.assertIn("stand-legacy", p["reason"])

    def test_run_playbook_audit_parses_finding_hosts(self):
        # Per-host recap lines -> finding_hosts (failed/unreachable)
        # and changed_hosts; | UNREACHABLE! markers count as findings.
        import subprocess
        out = (
            "h1 : ok=5 changed=0 unreachable=0 failed=2 skipped=0\n"
            "h2 : ok=9 changed=1 unreachable=0 failed=0 skipped=0\n"
            "h3 | UNREACHABLE!\n"
            "h3 : ok=0 changed=0 unreachable=1 failed=0 skipped=0\n"
            "PLAY RECAP\n")
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo(td, self.POLICY)
            pb = repo / "ansible/playbooks/audit-demo.yml"
            with unittest.mock.patch.object(
                    di.subprocess, "run",
                    return_value=subprocess.CompletedProcess(
                        args=[], returncode=0, stdout=out, stderr="")):
                res = di.run_playbook_audit(repo, "ansible/playbooks/audit-demo.yml")
        self.assertEqual(res["finding_hosts"], ["h1", "h3"])
        self.assertEqual(res["changed_hosts"], ["h2"])
        self.assertEqual(res["findings"], 3)

    def test_apply_var_reaches_apply_argv(self):
        # Gated converge playbooks need -e <var>=true on the REAL apply
        # too — without it gated tasks skip and the apply false-cleans.
        import subprocess
        argv_seen = []

        def fake_run(argv, **kw):
            argv_seen.append(argv)
            return subprocess.CompletedProcess(
                args=argv, returncode=0, stdout="ok=1\n", stderr="")
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo(td, self.POLICY)
            with unittest.mock.patch.object(
                    di.subprocess, "run", side_effect=fake_run):
                di.run_playbook_apply(
                    repo, "ansible/playbooks/fix-demo.yml",
                    card_id="audit-remediate-audit-demo",
                    limit="testhost", apply_var="fix_demo_apply")
        argv = argv_seen[0]
        self.assertIn("-e", argv)
        self.assertIn("card_id=audit-remediate-audit-demo", argv)
        self.assertIn("fix_demo_apply=true", argv)
        self.assertIn("--limit", argv)
        self.assertIn("testhost", argv)

    def test_ssot_cadence_split_and_policy_fields(self):
        # The real production-lines file carries the 2026-01-01 cadence
        # split + sub-line fields — guards against silent regressions.
        import yaml
        doc = yaml.safe_load((REPO / "docs" / "ssot" / "infrastructure"
                              / "ssot.production-lines.yml").read_text())
        aa = doc["lines"]["infra-actuation"]["ansible_actuation"]
        for key in ("audit-fleet-services", "audit-worktrees",
                    "audit-board-pipeline"):
            self.assertEqual(aa[key]["every_ticks"], 24, key)
        for key in ("audit-vault-slots", "audit-stale-checkouts",
                    "audit-container-env", "audit-log-shipper"):
            self.assertEqual(aa[key]["every_ticks"], 168, key)
        self.assertEqual(aa["audit-board-pipeline"]["remediation"],
                         "ansible/playbooks/board-pipeline-converge.yml")
        self.assertEqual(aa["audit-log-shipper"]["remediation"],
                         "ansible/playbooks/log-shipper.yml")
        self.assertEqual(aa["audit-worktrees"]["standing_card"],
                         "ansible-worktree-audit-alert")
        self.assertTrue(aa["audit-fleet-services"]["suggested_card"])
        apply_rows = {k: v for k, v in aa.items()
                      if v.get("mode") == "apply"
                      and "audit-remediate" in str(v.get("card_classes"))}
        self.assertEqual(len(apply_rows), 2)
        bp = aa["board-pipeline-converge-apply"]
        self.assertEqual(bp["apply_var"], "board_pipeline_apply")
        self.assertTrue(bp["apply_env"])


if __name__ == "__main__":
    unittest.main()
